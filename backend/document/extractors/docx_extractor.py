"""OpenXML DOCX Document Extractor (`DOCXExtractor`).

Extracts paragraphs and tables from `.docx` documents using `python-docx` or native XML parsing.
"""

import asyncio
import io
from typing import Any, BinaryIO
try:
    import defusedxml.ElementTree as ET
except ImportError:
    import xml.etree.ElementTree as ET  # type: ignore[no-redef]
import zipfile

from backend.document.schemas.errors import DocumentDomainException, DocumentErrorCode

from .base import BaseExtractor, ExtractedContent, ExtractorCapability


class DOCXExtractor(BaseExtractor):
    """Word document (`.docx`) extractor."""

    @property
    def capability(self) -> ExtractorCapability:
        return ExtractorCapability(
            name="DOCXExtractor",
            supported_mimes={
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            },
            supported_extensions={".docx"},
            priority=20,
            enabled=True,
        )

    async def extract(
        self, stream: BinaryIO, filename: str, mime_type: str
    ) -> ExtractedContent:
        try:
            current_pos = stream.tell()
            stream.seek(0)
            docx_bytes = stream.read()
            stream.seek(current_pos)

            text_paragraphs: list[str] = []
            metadata: dict[str, Any] = {}

            def _extract_docx_sync() -> list[str]:
                # ZIP-bomb guard: cap both declared and actual decompressed size at 100 MB
                max_uncompressed = 100 * 1024 * 1024
                with zipfile.ZipFile(io.BytesIO(docx_bytes)) as z_check:
                    total_uncompressed = sum(info.file_size for info in z_check.infolist())
                    if total_uncompressed > max_uncompressed:
                        raise DocumentDomainException(
                            code=DocumentErrorCode.EXTRACT_001,
                            message="DOCX archive exceeds maximum uncompressed size limit (100 MB).",
                            detail={"filename": filename, "uncompressed_bytes": total_uncompressed},
                        )
                    actual_uncompressed = 0
                    for info in z_check.infolist():
                        remaining = max_uncompressed - actual_uncompressed
                        with z_check.open(info, "r") as member_stream:
                            chunk = member_stream.read(remaining + 1)
                        actual_uncompressed += len(chunk)
                        if actual_uncompressed > max_uncompressed:
                            raise DocumentDomainException(
                                code=DocumentErrorCode.EXTRACT_001,
                                message="DOCX archive exceeds maximum decompressed size limit (100 MB).",
                                detail={"filename": filename, "uncompressed_bytes": actual_uncompressed},
                            )

                paragraphs_out: list[str] = []
                # Attempt python-docx first, otherwise native ZIP/XML extraction
                try:
                    import docx
                    from docx.oxml.ns import qn
                    from docx.table import Table
                    from docx.text.paragraph import Paragraph

                    doc = docx.Document(io.BytesIO(docx_bytes))
                    body = doc.element.body
                    for child in body.iterchildren():
                        if child.tag == qn("w:p"):
                            p = Paragraph(child, doc)
                            txt = p.text.strip() if p.text else ""
                            if not txt:
                                continue
                            style_name = getattr(getattr(p, "style", None), "name", "") or ""
                            style_lower = style_name.lower()
                            if style_lower.startswith("heading "):
                                suffix = style_name.split(" ", 1)[1].strip()
                                if suffix.isdigit():
                                    level = max(1, min(6, int(suffix)))
                                    paragraphs_out.append(f"{'#' * level} {txt}")
                                    continue
                            if style_lower.startswith("list bullet") or style_lower.startswith("list number"):
                                depth = 0
                                parts = style_lower.split()
                                if parts and parts[-1].isdigit():
                                    depth = max(0, int(parts[-1]) - 1)
                                marker = "1." if "number" in style_lower else "-"
                                paragraphs_out.append(f"{'  ' * depth}{marker} {txt}")
                                continue
                            # Check OpenXML numbering level (<w:numPr><w:ilvl w:val="..."/></w:numPr>)
                            p_pr = child.find(qn("w:pPr"))
                            num_pr = p_pr.find(qn("w:numPr")) if p_pr is not None else None
                            if num_pr is not None:
                                ilvl_el = num_pr.find(qn("w:ilvl"))
                                ilvl = int(ilvl_el.get(qn("w:val"), 0)) if ilvl_el is not None else 0
                                paragraphs_out.append(f"{'  ' * max(0, ilvl)}- {txt}")
                                continue
                            paragraphs_out.append(txt)
                        elif child.tag == qn("w:tbl"):
                            table = Table(child, doc)
                            tbl_rows: list[str] = []
                            max_cols = 0
                            for row in table.rows:
                                cells = [
                                    cell.text.replace("\n", " ").strip()
                                    for cell in row.cells
                                ]
                                if any(cells):
                                    max_cols = max(max_cols, len(cells))
                                    tbl_rows.append("| " + " | ".join(cells) + " |")
                            if tbl_rows:
                                if len(tbl_rows) >= 1 and max_cols > 0:
                                    divider = "| " + " | ".join(["---"] * max_cols) + " |"
                                    tbl_lines = [tbl_rows[0], divider, *tbl_rows[1:]]
                                else:
                                    tbl_lines = tbl_rows
                                paragraphs_out.append("\n".join(tbl_lines))
                except ImportError:
                    # Native OpenXML ZIP parsing
                    try:
                        with zipfile.ZipFile(io.BytesIO(docx_bytes)) as z:
                            with z.open("word/document.xml") as xml_file:
                                tree = ET.parse(xml_file)  # nosec B314
                                root = tree.getroot()
                                ns = {
                                    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
                                }
                                for node in root.findall(".//w:t", namespaces=ns):
                                    if node.text and node.text.strip():
                                        paragraphs_out.append(node.text.strip())
                    except Exception as zip_err:
                        raise DocumentDomainException(
                            code=DocumentErrorCode.EXTRACT_001,
                            message=f"Failed to parse DOCX OpenXML structure: {zip_err}",
                            detail={"filename": filename, "error": str(zip_err)},
                        ) from zip_err
                return paragraphs_out

            text_paragraphs = await asyncio.to_thread(_extract_docx_sync)

            full_text = "\n\n".join(text_paragraphs).strip()
            words = full_text.split()
            word_count = len(words)
            if word_count == 0:
                raise DocumentDomainException(
                    code=DocumentErrorCode.EXTRACT_001,
                    message=f"DOCX extraction yielded no readable text for '{filename}'.",
                    detail={"filename": filename},
                )
            page_count = max(1, (len(full_text) + 2999) // 3000)

            return ExtractedContent(
                text=full_text,
                word_count=word_count,
                page_count=page_count,
                metadata=metadata,
                language="en",
                needs_ocr=False,
            )
        except Exception as e:
            if isinstance(e, DocumentDomainException):
                raise
            raise DocumentDomainException(
                code=DocumentErrorCode.EXTRACT_001,
                message=f"DOCX extraction failed: {e}",
                detail={"filename": filename, "error": str(e)},
            ) from e
