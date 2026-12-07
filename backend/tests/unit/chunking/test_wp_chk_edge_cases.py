"""Adversarial & edge-case tests for wide table headers, tokenizer boundaries, fences, and extractors."""

from __future__ import annotations

import io
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

import pytest

from backend.document.extractors.html_extractor import HtmlExtractor
from backend.modules.chunking.services.chunk_service import ChunkingService
from backend.modules.chunking.strategies.base import (
    count_model_tokens,
    enforce_token_budget,
)
from backend.modules.chunking.strategies.markdown import MarkdownChunkSplitter
from backend.modules.chunking.strategies.recursive import RecursiveChunkSplitter
from backend.modules.chunking.strategies.table import TableChunkSplitter


class TestWideTableHeadersAndTokenEdgeCases:
    def test_wide_markdown_table_header_never_exceeds_token_budget_or_loses_columns(self):
        cols = [f"very_long_operational_column_header_name_{i}" for i in range(28)]
        header = "| " + " | ".join(cols) + " |"
        divider = "| " + " | ".join(["---"] * len(cols)) + " |"
        rows = [
            "| " + " | ".join([f"val_{r}_{c}" for c in range(len(cols))]) + " |"
            for r in range(6)
        ]
        wide_tbl = "\n".join([header, divider, *rows])

        raw_chunks = TableChunkSplitter().split_text(wide_tbl, max_characters=1000, overlap_characters=0)
        assert all(len(c.content) <= 1000 for c in raw_chunks)

        bounded = enforce_token_budget(
            raw_chunks,
            max_tokens=120,
            overlap_tokens=0,
            model_name="all-MiniLM-L6-v2",
            special_tokens_reserve=2,
        )
        assert len(bounded) >= 2
        assert all(count_model_tokens(c.content, model_name="all-MiniLM-L6-v2") <= 118 for c in bounded)
        assert all((c.metadata_json or {}).get("table_header_fallback") is True for c in bounded)
        assert all((c.metadata_json or {}).get("has_table_headers") is False for c in bounded)
        assert all((c.metadata_json or {}).get("original_header_row") == header for c in bounded)
        joined = "\n".join(c.content for c in bounded)
        for col in cols:
            assert col in joined

    def test_unbroken_url_unicode_and_off_by_one_budget(self):
        long_url = "https://example.internal/" + ("segment_alpha_beta_12345/" * 45)
        unicode_text = ("日本語テストデータと検証項目 — Проверка безопасности — Sicherheitsprüfung. " * 25).strip()
        for sample in (long_url, unicode_text):
            raw = RecursiveChunkSplitter().split_text(sample, max_characters=1500, overlap_characters=0)
            bounded = enforce_token_budget(
                raw,
                max_tokens=30,
                overlap_tokens=4,
                model_name="all-MiniLM-L6-v2",
                special_tokens_reserve=2,
            )
            assert bounded
            assert all(count_model_tokens(c.content, model_name="all-MiniLM-L6-v2") <= 28 for c in bounded)

    def test_empty_and_whitespace_inputs_across_splitters(self):
        for splitter in (RecursiveChunkSplitter(), MarkdownChunkSplitter(), TableChunkSplitter()):
            assert splitter.split_text("") == []
            assert splitter.split_text("   \n\t\n  ") == []

    def test_markdown_pipe_table_inside_fenced_code_is_not_treated_as_table(self):
        md = (
            "# Code Example\n\n"
            "```markdown\n"
            "| ColA | ColB |\n"
            "| --- | --- |\n"
            "| 1 | 2 |\n"
            "```\n"
        )
        chunks = MarkdownChunkSplitter().split_text(md, max_characters=1000, overlap_characters=0)
        assert len(chunks) == 1
        assert not (chunks[0].metadata_json or {}).get("has_table_headers")

    @pytest.mark.asyncio
    async def test_html_extractor_malformed_entities_and_empty_elements(self):
        malformed = (
            "<html><body><main>"
            "<h1>Security &amp; Audit &lt;v2&gt;</h1>"
            "<p></p><p>   </p>"
            "<p>Unclosed paragraph with valid operational content for retrieval."
            "<pre>line1\nline2</pre>"
            "</main></body></html>"
        )
        res = await HtmlExtractor().extract(io.BytesIO(malformed.encode("utf-8")), "bad.html", "text/html")
        assert "Security & Audit <v2>" in res.text
        assert "line1\nline2" in res.text

    @pytest.mark.asyncio
    async def test_chunk_service_merges_before_enforcing_tight_token_budget(self):
        doc_id = uuid.uuid4()
        ver_id = uuid.uuid4()
        full_text = ("Token budget compliance verification sentence for chunking pipeline. " * 18) + "End."

        mock_doc = MagicMock(
            id=doc_id, tenant_id="t1", filename="notes.txt", relative_path="notes.txt", status="INGESTED"
        )
        mock_ver = MagicMock(
            id=ver_id,
            document_id=doc_id,
            extracted_text_path="t1/notes/text.txt",
            metadata_json={"mime_type": "text/plain"},
        )
        mock_storage = MagicMock()
        mock_storage.object_exists = AsyncMock(return_value=True)
        mock_storage.get_bytes = AsyncMock(return_value=full_text.encode("utf-8"))

        mock_session = AsyncMock()
        doc_res = MagicMock()
        doc_res.scalar_one_or_none.return_value = mock_doc
        ver_res = MagicMock()
        ver_res.scalar_one_or_none.return_value = mock_ver
        mock_session.execute = AsyncMock(side_effect=[doc_res, ver_res])

        with patch("backend.modules.chunking.services.chunk_service.DocumentChunkRepository") as mock_repo_cls, \
             patch("backend.core.events.dispatcher.get_dispatcher") as mock_disp:
            mock_repo = AsyncMock()
            mock_repo.find_existing_chunks_by_hashes = AsyncMock(return_value={})
            mock_repo_cls.return_value = mock_repo
            mock_disp.return_value.publish = AsyncMock()

            svc = ChunkingService(storage_provider=mock_storage)
            chunks, _ = await svc.chunk_document_version(
                tenant_id="t1",
                document_id=doc_id,
                version_id=ver_id,
                session=mock_session,
                max_characters=1000,
                overlap_characters=0,
                max_tokens_per_chunk=60,
                embedding_model_name="all-MiniLM-L6-v2",
            )

        assert len(chunks) >= 2
        assert all(count_model_tokens(c.content, model_name="all-MiniLM-L6-v2") <= 58 for c in chunks)
