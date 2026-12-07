"""Table & Code Chunk Splitters.

TableChunkSplitter parses Markdown/CSV tables and ensures every chunked row or row group
retains the header row (`<th>` prefix) so vector retrieval preserves exact schema columns.
CodeChunkSplitter detects language structure (`def`, `class`, `function`, braces) to split
code files without breaking syntax structures.
"""

import csv
import io
from typing import Any

from backend.modules.chunking.schemas.chunk import ChunkDTO, StrategyInfoDTO

from .base import BaseChunkSplitter, estimate_token_count
from .recursive import RecursiveChunkSplitter


class TableChunkSplitter(BaseChunkSplitter):
    """Table schema preserving splitter (`table`)."""

    @property
    def strategy_info(self) -> StrategyInfoDTO:
        return StrategyInfoDTO(
            id="table",
            display_name="Table / CSV Structure",
            description="Preserves row headers and column integrity when splitting CSV or tabular data.",
            status="supported",
            supported_mime_types=[
                "text/csv",
                "application/csv",
                "text/tab-separated-values",
            ],
            default_max_characters=1500,
            default_overlap_characters=0,
        )

    def split_text(
        self,
        text: str,
        max_characters: int = 1000,
        overlap_characters: int = 100,
        base_metadata: dict[str, Any] | None = None,
    ) -> list[ChunkDTO]:
        if not text or not text.strip():
            return []

        base_meta = base_metadata or {}
        stripped = text.strip()
        raw_lines = [line.strip() for line in stripped.split("\n") if line.strip()]
        if not raw_lines:
            return []

        divider_row: str | None = None
        # Check if Markdown table format (| col1 | col2 |)
        if raw_lines[0].startswith("|") and len(raw_lines) >= 2 and "|" in raw_lines[1]:
            header_row = raw_lines[0]
            divider_row = raw_lines[1]
            data_rows = raw_lines[2:]
            header_prefix = f"{header_row}\n{divider_row}\n"
        else:
            # Parse CSV/TSV safely (handles quoted fields & multiline cells)
            delimiter = "\t" if ("\t" in raw_lines[0] and "," not in raw_lines[0]) else ","
            parsed_rows: list[str] = []
            try:
                reader = csv.reader(io.StringIO(stripped), delimiter=delimiter)
                for row_cells in reader:
                    if not any(cell.strip() for cell in row_cells):
                        continue
                    buf = io.StringIO()
                    writer = csv.writer(buf, delimiter=delimiter, lineterminator="")
                    writer.writerow([c.replace("\n", " ").strip() for c in row_cells])
                    parsed_rows.append(buf.getvalue())
            except csv.Error:
                parsed_rows = raw_lines
            if not parsed_rows:
                parsed_rows = raw_lines
            header_row = parsed_rows[0]
            data_rows = parsed_rows[1:]
            header_prefix = f"{header_row}\n"

        table_meta: dict[str, Any] = {
            **base_meta,
            "has_table_headers": True,
            "header_row": header_row,
        }
        if divider_row is not None:
            table_meta["divider_row"] = divider_row

        dtos: list[ChunkDTO] = []
        if not data_rows:
            chunk_content = header_prefix.strip()
            return [
                ChunkDTO(
                    chunk_index=0,
                    content=chunk_content,
                    character_count=len(chunk_content),
                    token_count=estimate_token_count(chunk_content),
                    metadata_json=dict(table_meta),
                )
            ]

        if len(header_prefix) >= max(16, max_characters - 32):
            fallback_meta = {
                **base_meta,
                "has_table_headers": False,
                "table_header_fallback": True,
                "table_header_oversized": True,
                "original_header_row": header_row,
            }
            return RecursiveChunkSplitter().split_text(
                stripped,
                max_characters=max_characters,
                overlap_characters=0,
                base_metadata=fallback_meta,
            )

        current_rows: list[str] = []
        current_len = len(header_prefix)
        row_budget = max(1, max_characters - len(header_prefix))

        for row in data_rows:
            if len(row) > row_budget:
                if current_rows:
                    chunk_content = header_prefix + "\n".join(current_rows)
                    dtos.append(
                        ChunkDTO(
                            chunk_index=len(dtos),
                            content=chunk_content.strip(),
                            character_count=len(chunk_content.strip()),
                            token_count=estimate_token_count(chunk_content.strip()),
                            metadata_json=dict(table_meta),
                        )
                    )
                    current_rows = []
                    current_len = len(header_prefix)
                for start in range(0, len(row), row_budget):
                    segment = row[start : start + row_budget]
                    chunk_content = header_prefix + segment
                    dtos.append(
                        ChunkDTO(
                            chunk_index=len(dtos),
                            content=chunk_content.strip(),
                            character_count=len(chunk_content.strip()),
                            token_count=estimate_token_count(chunk_content.strip()),
                            metadata_json=dict(table_meta),
                        )
                    )
                continue

            if current_rows and (current_len + len(row) + 1 > max_characters):
                chunk_content = header_prefix + "\n".join(current_rows)
                dtos.append(
                    ChunkDTO(
                        chunk_index=len(dtos),
                        content=chunk_content.strip(),
                        character_count=len(chunk_content.strip()),
                        token_count=estimate_token_count(chunk_content.strip()),
                        metadata_json=dict(table_meta),
                    )
                )
                current_rows = []
                current_len = len(header_prefix)
            current_rows.append(row)
            current_len += len(row) + 1

        if current_rows:
            chunk_content = header_prefix + "\n".join(current_rows)
            dtos.append(
                ChunkDTO(
                    chunk_index=len(dtos),
                    content=chunk_content.strip(),
                    character_count=len(chunk_content.strip()),
                    token_count=estimate_token_count(chunk_content.strip()),
                    metadata_json=dict(table_meta),
                )
            )

        return dtos


class CodeChunkSplitter(BaseChunkSplitter):
    """AST/Syntax definition boundary respecting splitter (`code`)."""

    BLOCK_SEPARATORS = [
        "\nclass ",
        "\ndef ",
        "\nasync def ",
        "\nfunction ",
        "\nexport class ",
        "\nexport function ",
        "\n// ",
        "\n# ",
        "\n\n",
        "\n",
    ]

    @property
    def strategy_info(self) -> StrategyInfoDTO:
        return StrategyInfoDTO(
            id="code",
            display_name="Source Code Structure",
            description="Splits source code along function, class, and block boundaries.",
            status="supported",
            supported_mime_types=[
                "application/x-python",
                "text/x-python",
                "application/javascript",
                "application/json",
                "text/x-go",
                "text/x-sql",
            ],
            default_max_characters=1500,
            default_overlap_characters=200,
        )

    def split_text(
        self,
        text: str,
        max_characters: int = 1500,
        overlap_characters: int = 200,
        base_metadata: dict[str, Any] | None = None,
    ) -> list[ChunkDTO]:
        if not text or not text.strip():
            return []

        base_meta = base_metadata or {}
        # Delegate to recursive splitter tuned with code block separators
        recursive_code = RecursiveChunkSplitter(separators=self.BLOCK_SEPARATORS)
        raw_dtos = recursive_code.split_text(
            text, max_characters, overlap_characters, base_meta
        )

        # Annotate metadata
        for dto in raw_dtos:
            dto.metadata_json["is_code_block"] = True
            head = dto.content[:80]
            if any(kw in head for kw in ("class ", "def ", "async def ", "function ", "export ")):
                dto.metadata_json["has_definition"] = True
        return raw_dtos
