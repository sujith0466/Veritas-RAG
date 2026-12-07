"""High-Assurance HTML Knowledge Extractor.

Extracts structured, human-readable text and rich provenance metadata from raw HTML:
1. Strips non-content markup (scripts, styles, stylesheets, noscript, headers, footers, nav).
2. Extracts main body content, titles, headings, paragraphs, and lists.
3. Extracts canonical URL metadata from <link rel="canonical"> and OpenGraph tags.
4. Performs Unicode NFC normalization, entity unescaping, and whitespace cleanup.
5. Employs trafilatura as primary extraction engine with robust lxml DOM fallback.
6. Enforces minimum content threshold to prevent ingestion of empty/blank web pages.
"""

from __future__ import annotations

import html
import re
from typing import Any, BinaryIO

import lxml.html
import structlog

from backend.document.extractors.base import (
    BaseExtractor,
    ExtractedContent,
    ExtractorCapability,
)
from backend.document.extractors.normalizer import detect_language, normalize_text
from backend.document.schemas.errors import DocumentDomainException, DocumentErrorCode

logger = structlog.get_logger(__name__)


class HtmlExtractor(BaseExtractor):
    """Pluggable HTML extractor implementing BaseExtractor with priority 25."""

    MIN_TEXT_LENGTH: int = 20

    @property
    def capability(self) -> ExtractorCapability:
        return ExtractorCapability(
            name="HtmlExtractor",
            supported_mimes={"text/html", "application/xhtml+xml"},
            supported_extensions={".html", ".htm", ".xhtml"},
            priority=25,
            enabled=True,
        )

    @classmethod
    def _extract_lxml_metadata(cls, doc: Any) -> dict[str, Any]:
        """Extract metadata (title, canonical_url, description) from lxml document."""
        metadata: dict[str, Any] = {}

        # 1. Page Title
        title_nodes = doc.xpath("//title/text()")
        if title_nodes and isinstance(title_nodes, list) and str(title_nodes[0]).strip():
            metadata["title"] = html.unescape(str(title_nodes[0]).strip())
        else:
            og_title = doc.xpath("//meta[@property='og:title']/@content")
            if og_title and isinstance(og_title, list) and str(og_title[0]).strip():
                metadata["title"] = html.unescape(str(og_title[0]).strip())

        # 2. Canonical URL
        canonical_nodes = doc.xpath("//link[@rel='canonical']/@href")
        if canonical_nodes and isinstance(canonical_nodes, list) and str(canonical_nodes[0]).strip():
            metadata["canonical_url"] = str(canonical_nodes[0]).strip()
        else:
            og_url = doc.xpath("//meta[@property='og:url']/@content")
            if og_url and isinstance(og_url, list) and str(og_url[0]).strip():
                metadata["canonical_url"] = str(og_url[0]).strip()

        # 3. Meta Description
        desc_nodes = doc.xpath("//meta[@name='description']/@content")
        if desc_nodes and isinstance(desc_nodes, list) and str(desc_nodes[0]).strip():
            metadata["description"] = html.unescape(str(desc_nodes[0]).strip())

        return metadata

    @classmethod
    def _format_list(cls, list_el: Any, depth: int = 0) -> list[str]:
        """Recursively format HTML <ul>/<ol> elements into indented Markdown lists."""
        is_ordered = isinstance(list_el.tag, str) and list_el.tag.lower() == "ol"
        lines: list[str] = []
        counter = 1
        for child in list_el:
            ctag = child.tag.lower() if isinstance(child.tag, str) else ""
            if ctag != "li":
                continue
            # Collect text of this <li> excluding nested <ul>/<ol>/<dl>
            parts: list[str] = []
            if child.text and child.text.strip():
                parts.append(child.text.strip())
            nested_blocks: list[Any] = []
            for sub in child:
                stag = sub.tag.lower() if isinstance(sub.tag, str) else ""
                if stag in {"ul", "ol", "dl"}:
                    nested_blocks.append(sub)
                else:
                    sub_txt = " ".join((sub.text_content() or "").split())
                    if sub_txt:
                        parts.append(sub_txt)
                if sub.tail and sub.tail.strip():
                    parts.append(sub.tail.strip())
            item_text = " ".join(parts).strip()
            indent = "  " * depth
            marker = f"{counter}." if is_ordered else "-"
            if item_text:
                lines.append(f"{indent}{marker} {item_text}")
                if is_ordered:
                    counter += 1
            for nb in nested_blocks:
                nb_tag = nb.tag.lower() if isinstance(nb.tag, str) else ""
                if nb_tag == "dl":
                    lines.extend(cls._format_dl(nb, depth=depth + 1))
                else:
                    lines.extend(cls._format_list(nb, depth=depth + 1))
        return lines

    @classmethod
    def _format_dl(cls, dl_el: Any, depth: int = 0) -> list[str]:
        """Format HTML <dl>/<dt>/<dd> definition lists into structured Markdown."""
        lines: list[str] = []
        indent = "  " * depth
        current_term: str | None = None
        for child in dl_el:
            ctag = child.tag.lower() if isinstance(child.tag, str) else ""
            txt = " ".join((child.text_content() or "").split())
            if not txt:
                continue
            if ctag == "dt":
                current_term = txt
                lines.append(f"{indent}- **{current_term}**:")
            elif ctag == "dd":
                if current_term and lines and lines[-1].endswith(":"):
                    lines[-1] = f"{indent}- **{current_term}**: {txt}"
                else:
                    lines.append(f"{indent}  - {txt}")
        return lines

    @classmethod
    def _format_table(cls, table_el: Any) -> list[str]:
        """Format HTML <table> including <caption>, <thead>/<tbody>, and colspan/rowspan."""
        out: list[str] = []
        captions = table_el.xpath("./caption")
        if captions:
            cap_txt = " ".join((captions[0].text_content() or "").split())
            if cap_txt:
                out.append(f"**Table: {cap_txt}**")

        rows = table_el.xpath(".//tr")
        grid: list[list[str]] = []
        active_rowspans: dict[int, tuple[int, str]] = {}

        for tr in rows:
            row_cells: list[str] = []
            col_idx = 0

            def _fill_rowspans() -> None:
                nonlocal col_idx
                while col_idx in active_rowspans:
                    rem, val = active_rowspans[col_idx]
                    row_cells.append(val)
                    if rem <= 1:
                        del active_rowspans[col_idx]
                    else:
                        active_rowspans[col_idx] = (rem - 1, val)
                    col_idx += 1

            for cell in tr.xpath("./th|./td"):
                _fill_rowspans()
                txt = " ".join((cell.text_content() or "").split())
                try:
                    colspan = max(1, int(cell.get("colspan") or 1))
                except ValueError:
                    colspan = 1
                try:
                    rowspan = max(1, int(cell.get("rowspan") or 1))
                except ValueError:
                    rowspan = 1
                for offset in range(colspan):
                    cell_val = txt if offset == 0 else ""
                    row_cells.append(cell_val)
                    if rowspan > 1:
                        active_rowspans[col_idx] = (rowspan - 1, cell_val)
                    col_idx += 1
            _fill_rowspans()
            if any(row_cells):
                grid.append(row_cells)

        if not grid:
            return out
        max_cols = max(len(r) for r in grid)
        tbl_rows = [
            "| " + " | ".join(r + [""] * (max_cols - len(r))) + " |"
            for r in grid
        ]
        divider = "| " + " | ".join(["---"] * max_cols) + " |"
        out.extend([tbl_rows[0], divider, *tbl_rows[1:]])
        return out

    @classmethod
    def _extract_lxml_text(cls, doc: Any) -> str:
        """Strip noise tags and extract structured text from lxml document."""
        for element in doc.xpath(
            "//script | //style | //noscript | //header | //footer | //nav | //aside | //svg | //iframe | //form"
        ):
            element.drop_tree()

        text_blocks: list[str] = []
        body = doc.body if doc.body is not None else doc

        target_tags = {
            "h1",
            "h2",
            "h3",
            "h4",
            "h5",
            "h6",
            "p",
            "ul",
            "ol",
            "dl",
            "blockquote",
            "pre",
            "table",
        }
        for el in body.iter():
            tag = el.tag.lower() if isinstance(el.tag, str) else ""
            if tag in target_tags and not any(
                (isinstance(p.tag, str) and p.tag.lower() in target_tags)
                for p in el.iterancestors()
            ):
                if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
                    text = " ".join((el.text_content() or "").split())
                    if text:
                        level = int(tag[1])
                        text_blocks.append(f"{'#' * level} {text}")
                elif tag == "pre":
                    code_text = (el.text_content() or "").strip("\n")
                    if code_text.strip():
                        text_blocks.append(f"```\n{code_text}\n```")
                elif tag in {"ul", "ol"}:
                    list_lines = cls._format_list(el, depth=0)
                    if list_lines:
                        text_blocks.append("\n".join(list_lines))
                elif tag == "dl":
                    dl_lines = cls._format_dl(el, depth=0)
                    if dl_lines:
                        text_blocks.append("\n".join(dl_lines))
                elif tag == "table":
                    tbl_lines = cls._format_table(el)
                    if tbl_lines:
                        text_blocks.append("\n".join(tbl_lines))
                else:
                    text = (el.text_content() or "").strip()
                    if text:
                        text_blocks.append(text)

        if not text_blocks:
            full_text = body.text_content()
            if full_text and full_text.strip():
                text_blocks.append(full_text.strip())

        return "\n\n".join(text_blocks)

    @classmethod
    def _extract_with_lxml(cls, raw_html: str) -> tuple[str, dict[str, Any]]:
        """Fallback DOM-based HTML extraction using lxml."""
        try:
            doc = lxml.html.fromstring(raw_html)
        except Exception as exc:
            raise DocumentDomainException(
                DocumentErrorCode.EXTRACT_001,
                f"Failed to parse HTML document structure: {exc}",
                detail={"error": str(exc)},
            ) from exc

        metadata = cls._extract_lxml_metadata(doc)
        extracted_text = cls._extract_lxml_text(doc)
        return extracted_text, metadata

    @classmethod
    def _extract_with_trafilatura(cls, raw_html: str) -> tuple[str, dict[str, Any]]:
        """Attempt extraction using trafilatura."""
        try:
            import trafilatura  # type: ignore[import-not-found]
        except ImportError:
            logger.debug("trafilatura package not present, using lxml DOM extractor")
            return "", {}

        metadata: dict[str, Any] = {}
        try:
            meta = trafilatura.extract_metadata(raw_html)
            if meta:
                for field in ("title", "url", "description", "author", "sitename"):
                    val = getattr(meta, field, None)
                    if val:
                        key = "canonical_url" if field == "url" else field
                        metadata[key] = val

            traf_text = trafilatura.extract(
                raw_html,
                include_links=True,
                include_tables=True,
                output_format="markdown",
            )
            return (traf_text.strip() if traf_text else ""), metadata
        except Exception as traf_err:
            logger.warning("trafilatura extraction failed, falling back to lxml", error=str(traf_err))
            return "", {}

    async def extract(
        self, stream: BinaryIO, filename: str, mime_type: str
    ) -> ExtractedContent:
        """Extract plain text, structural metadata, and metrics from binary HTML stream."""
        try:
            raw_bytes = stream.read()
        except Exception as exc:
            raise DocumentDomainException(
                DocumentErrorCode.EXTRACT_001,
                f"Failed to read HTML binary stream for '{filename}': {exc}",
                detail={"filename": filename, "error": str(exc)},
            ) from exc

        if not raw_bytes:
            raise DocumentDomainException(
                DocumentErrorCode.EXTRACT_001,
                f"HTML document '{filename}' is completely empty (0 bytes).",
                detail={"filename": filename},
            )

        try:
            raw_html = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            raw_html = raw_bytes.decode("latin-1", errors="replace")

        metadata: dict[str, Any] = {"extractor": "HtmlExtractor", "mime_type": mime_type}

        traf_text, traf_meta = self._extract_with_trafilatura(raw_html)
        metadata.update(traf_meta)
        extracted_text = traf_text

        raw_lower = raw_html.lower()
        needs_structural_lxml = (
            not extracted_text
            or ("<dl" in raw_lower and "**:" not in extracted_text)
            or ("<caption" in raw_lower and "**Table:" not in extracted_text)
            or ("colspan" in raw_lower or "rowspan" in raw_lower)
            or (
                ("<ul" in raw_lower or "<ol" in raw_lower)
                and "<li" in raw_lower
                and not any(line.startswith("  ") for line in extracted_text.splitlines())
                and ("<ul" in raw_lower.split("<li", 1)[1] or "<ol" in raw_lower.split("<li", 1)[1])
            )
        )

        if needs_structural_lxml:
            lxml_text, lxml_meta = self._extract_with_lxml(raw_html)
            if lxml_text:
                extracted_text = lxml_text
            for k, v in lxml_meta.items():
                if k not in metadata or not metadata[k]:
                    metadata[k] = v

        # Unescape entities and normalize text
        unescaped_text = html.unescape(extracted_text)
        clean_text = normalize_text(unescaped_text)

        # Enforce minimum content threshold
        if len(clean_text.strip()) < self.MIN_TEXT_LENGTH:
            raise DocumentDomainException(
                DocumentErrorCode.EXTRACT_001,
                f"HTML document '{filename}' contains insufficient textual knowledge content (< {self.MIN_TEXT_LENGTH} characters).",
                detail={
                    "filename": filename,
                    "extracted_length": len(clean_text.strip()),
                    "min_length": self.MIN_TEXT_LENGTH,
                },
            )

        words = re.findall(r"\b\w+\b", clean_text)
        word_count = len(words)
        language = detect_language(clean_text)

        return ExtractedContent(
            text=clean_text,
            word_count=word_count,
            page_count=1,
            metadata=metadata,
            language=language,
            needs_ocr=False,
        )
