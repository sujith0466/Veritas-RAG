"""WP-CHK-2 targeted tests: structure-preserving extractors, adaptive selection, code & micro-chunk merging."""

from __future__ import annotations

import io

import docx
import pytest

from backend.document.extractors.docx_extractor import DOCXExtractor
from backend.document.extractors.html_extractor import HtmlExtractor
from backend.modules.chunking.schemas.chunk import ChunkDTO
from backend.modules.chunking.strategies.factory import (
    SplitterStrategyFactory,
    detect_adaptive_strategy,
)
from backend.modules.chunking.strategies.table import CodeChunkSplitter
from backend.modules.chunking.validators.validator import ChunkValidator


class TestStructurePreservingExtractors:
    @pytest.mark.asyncio
    async def test_docx_extractor_preserves_headings_tables_and_document_order(self):
        doc = docx.Document()
        doc.add_heading("System Overview", level=1)
        doc.add_paragraph("First section body before table.")
        tbl = doc.add_table(rows=2, cols=2)
        tbl.cell(0, 0).text = "Service"
        tbl.cell(0, 1).text = "Port"
        tbl.cell(1, 0).text = "Qdrant"
        tbl.cell(1, 1).text = "6333"
        doc.add_heading("Second Section", level=2)
        doc.add_paragraph("Closing section body after table.")

        buf = io.BytesIO()
        doc.save(buf)
        buf.seek(0)

        extracted = await DOCXExtractor().extract(
            buf,
            "arch.docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )
        text = extracted.text
        assert "# System Overview" in text
        assert "## Second Section" in text
        assert "| Service | Port |" in text
        assert "| --- | --- |" in text
        assert "| Qdrant | 6333 |" in text
        # Verify interleaving order: First section -> Table -> Second Section
        assert text.index("First section body") < text.index("| Qdrant | 6333 |") < text.index("## Second Section")

    @pytest.mark.asyncio
    async def test_html_extractor_preserves_headings_tables_and_code_blocks(self):
        raw_html = """<!DOCTYPE html><html><body><main>
            <h1>Architecture</h1>
            <p>Overview paragraph with enough readable words for extraction.</p>
            <h2>Ports Table</h2>
            <table><tr><th>Name</th><th>Port</th></tr><tr><td>API</td><td>8000</td></tr></table>
            <pre>def hello():\n    return "world"</pre>
        </main></body></html>"""
        extracted = await HtmlExtractor().extract(
            io.BytesIO(raw_html.encode("utf-8")), "arch.html", "text/html"
        )
        assert "# Architecture" in extracted.text or "Architecture" in extracted.text
        assert "API" in extracted.text and "8000" in extracted.text
        assert "hello()" in extracted.text


class TestAdaptiveStrategySelectionAndCode:
    def test_detect_adaptive_strategy_routes_deterministically(self):
        factory = SplitterStrategyFactory()

        md_doc = "# Title\n\nBody text.\n\n## Details\n\nMore text."
        assert detect_adaptive_strategy(md_doc) == "markdown"
        assert factory.get_splitter(mime_type="text/plain", text=md_doc).strategy_info.id == "markdown"

        tbl_doc = "| A | B |\n| --- | --- |\n| 1 | 2 |\n| 3 | 4 |"
        assert detect_adaptive_strategy(tbl_doc) == "table"

        csv_doc = "id,name,role\n1,Alice,OWNER\n2,Bob,MEMBER\n3,Carol,ADMIN"
        assert detect_adaptive_strategy(csv_doc) == "table"

        py_doc = "def alpha():\n    return 1\n\nclass Beta:\n    pass\n"
        assert detect_adaptive_strategy(py_doc) == "code"

        prose_doc = "This is a standard prose paragraph without markdown headings or code definitions."
        assert detect_adaptive_strategy(prose_doc) == "recursive"
        assert factory.get_splitter(mime_type="text/plain", text=prose_doc).strategy_info.id == "recursive"

        # Explicit override still takes precedence
        assert factory.get_splitter(strategy_name="sentence", mime_type="text/markdown", text=md_doc).strategy_info.id == "sentence"

    def test_code_splitter_metadata_and_micro_chunk_merge(self):
        js_code = "export function greet(name) {\n  return `Hi ${name}`;\n}\n\nfunction helper() {\n  return 42;\n}"
        code_chunks = CodeChunkSplitter().split_text(js_code, max_characters=500, overlap_characters=0)
        assert code_chunks
        assert all((c.metadata_json or {}).get("is_code_block") is True for c in code_chunks)
        assert any((c.metadata_json or {}).get("has_definition") is True for c in code_chunks)

        c0 = ChunkDTO(chunk_index=0, content="First substantial chunk content.", character_count=32, token_count=6)
        c1 = ChunkDTO(chunk_index=1, content="End.", character_count=4, token_count=1)
        merged = ChunkValidator.merge_small_chunks([c0, c1], min_characters=10, max_characters=1000)
        assert len(merged) == 1
        assert "End." in merged[0].content
        assert merged[0].chunk_index == 0
