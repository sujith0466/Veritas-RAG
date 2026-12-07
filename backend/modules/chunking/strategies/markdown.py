"""Markdown Header-Aware Chunk Splitter.

Parses ATX headers (`#`, `##`, `###`) to preserve exact section breadcrumb hierarchies
(`section_path`) across every child chunk and respects Markdown code blocks and tables.
"""

import re
from typing import Any

from backend.modules.chunking.schemas.chunk import ChunkDTO, StrategyInfoDTO

from .base import BaseChunkSplitter, estimate_token_count
from .recursive import RecursiveChunkSplitter
from .table import TableChunkSplitter


def _is_markdown_table_divider(line: str) -> bool:
    stripped = line.strip()
    if "|" not in stripped or "-" not in stripped:
        return False
    cells = [c.strip() for c in stripped.strip("|").split("|")]
    return bool(cells) and all(bool(c) and set(c) <= {"-", ":"} for c in cells)


def _split_section_tables_and_prose(section_text: str) -> list[tuple[bool, str]]:
    """Partition a Markdown section into (is_table, block_text) segments, ignoring fenced code."""
    lines = section_text.split("\n")
    segments: list[tuple[bool, str]] = []
    prose_buf: list[str] = []
    in_fence = False
    fence_marker = ""
    i = 0
    while i < len(lines):
        line = lines[i]
        ls = line.lstrip()
        if ls.startswith("```") or ls.startswith("~~~"):
            marker = ls[:3]
            if not in_fence:
                in_fence = True
                fence_marker = marker
            elif marker == fence_marker:
                in_fence = False
                fence_marker = ""
            prose_buf.append(line)
            i += 1
            continue
        if (
            not in_fence
            and line.lstrip().startswith("|")
            and i + 1 < len(lines)
            and _is_markdown_table_divider(lines[i + 1])
        ):
            if prose_buf:
                prose_text = "\n".join(prose_buf).strip()
                if prose_text:
                    segments.append((False, prose_text))
                prose_buf = []
            tbl_lines = [line, lines[i + 1]]
            i += 2
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                tbl_lines.append(lines[i])
                i += 1
            segments.append((True, "\n".join(tbl_lines).strip()))
            continue
        prose_buf.append(line)
        i += 1
    if prose_buf:
        prose_text = "\n".join(prose_buf).strip()
        if prose_text:
            segments.append((False, prose_text))
    return segments


class MarkdownChunkSplitter(BaseChunkSplitter):
    """Header-aware Markdown splitter (`markdown`)."""

    HEADER_PATTERN = re.compile(r"^(#{1,6})\s+(.+)$", re.MULTILINE)

    @property
    def strategy_info(self) -> StrategyInfoDTO:
        return StrategyInfoDTO(
            id="markdown",
            display_name="Markdown Structure",
            description="Splits markdown text semantically by heading boundaries (H1, H2, etc.) while falling back to recursive character splitting for large sections.",
            status="supported",
            supported_mime_types=["text/markdown", "text/x-markdown"],
            default_max_characters=1000,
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
        lines = text.split("\n")
        sections: list[tuple[list[str], str]] = []  # (breadcrumb_path, content_block)
        current_path: list[str] = []
        current_lines: list[str] = []

        in_code_block = False
        fence_marker = ""

        for line in lines:
            stripped_line = line.lstrip()
            if stripped_line.startswith("```") or stripped_line.startswith("~~~"):
                marker = stripped_line[:3]
                if not in_code_block:
                    in_code_block = True
                    fence_marker = marker
                elif marker == fence_marker:
                    in_code_block = False
                    fence_marker = ""
                current_lines.append(line)
                continue

            header_match = None if in_code_block else self.HEADER_PATTERN.match(line)
            if header_match:
                # Flush previous lines as a section block
                if current_lines:
                    sections.append((list(current_path), "\n".join(current_lines)))
                    current_lines = []

                level = len(header_match.group(1))
                title = header_match.group(2).strip()
                header_text = f"{header_match.group(1)} {title}"

                # Trim breadcrumb hierarchy down to current level - 1
                while len(current_path) >= level:
                    current_path.pop()
                current_path.append(header_text)
                current_lines.append(line)
            else:
                current_lines.append(line)

        if current_lines:
            sections.append((list(current_path), "\n".join(current_lines)))

        # Sub-split large section blocks using TableChunkSplitter for tables and recursive splitting for prose
        recursive_sub = RecursiveChunkSplitter()
        table_sub = TableChunkSplitter()
        dtos: list[ChunkDTO] = []

        for breadcrumb, section_content in sections:
            if not section_content.strip():
                continue
            for is_table, block in _split_section_tables_and_prose(section_content):
                if is_table:
                    sub_chunks = table_sub.split_text(
                        block, max_characters, 0, base_meta
                    )
                    for sc in sub_chunks:
                        sc.chunk_index = len(dtos)
                        sc.section_path = breadcrumb
                        dtos.append(sc)
                elif len(block) <= max_characters:
                    dtos.append(
                        ChunkDTO(
                            chunk_index=len(dtos),
                            content=block,
                            character_count=len(block),
                            token_count=estimate_token_count(block),
                            section_path=breadcrumb,
                            metadata_json=dict(base_meta),
                        )
                    )
                else:
                    sub_chunks = recursive_sub.split_text(
                        block, max_characters, overlap_characters, base_meta
                    )
                    for sc in sub_chunks:
                        sc.chunk_index = len(dtos)
                        sc.section_path = breadcrumb
                        dtos.append(sc)

        return dtos
