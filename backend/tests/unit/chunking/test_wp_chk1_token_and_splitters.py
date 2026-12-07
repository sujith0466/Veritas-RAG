"""WP-CHK-1 targeted tests: model-aware token safety, splitter correctness, and page-span preservation."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch
import uuid

import pytest

from backend.modules.chunking.services.chunk_service import ChunkingService
from backend.modules.chunking.strategies.base import (
    count_model_tokens,
    enforce_token_budget,
    resolve_model_context_limit,
    resolve_safe_token_budget,
)
from backend.modules.chunking.strategies.markdown import MarkdownChunkSplitter
from backend.modules.chunking.strategies.sentence import (
    ParagraphChunkSplitter,
    SentenceChunkSplitter,
)
from backend.modules.chunking.strategies.table import TableChunkSplitter
from backend.modules.chunking.validators.validator import ChunkValidator


class TestModelAwareTokenBudget:
    def test_resolve_model_context_limits_and_fail_closed(self):
        assert resolve_model_context_limit("all-MiniLM-L6-v2") == 256
        assert resolve_model_context_limit("BAAI/bge-small-en-v1.5") == 512
        assert resolve_model_context_limit("embed-multilingual-v3.0") == 512
        assert resolve_model_context_limit("text-embedding-3-large") == 8191
        assert resolve_model_context_limit("unknown-custom-model") == 256
        assert resolve_model_context_limit(None) == 256

    def test_resolve_safe_token_budget_respects_embedder_and_reranker(self):
        assert resolve_safe_token_budget("all-MiniLM-L6-v2", reranker_max_length=512) == 220
        assert resolve_safe_token_budget("BAAI/bge-small-en-v1.5", reranker_max_length=512) == 420
        # OpenAI 8191 embedder still capped by reranker chunk budget (512 - 64 = 448)
        assert resolve_safe_token_budget("text-embedding-3-large", reranker_max_length=512) == 420
        assert (
            resolve_safe_token_budget(
                "text-embedding-3-large", reranker_max_length=512, explicit_max_tokens=1000
            )
            == 448
        )
        # Explicit max above MiniLM limit is clamped to 256 - 2 = 254
        assert (
            resolve_safe_token_budget(
                "all-MiniLM-L6-v2", reranker_max_length=512, explicit_max_tokens=400
            )
            == 254
        )

    def test_enforce_token_budget_handles_dense_json_and_preserves_md_table_headers(self):
        dense = '{"tenant_id":"000e6c15-89c6-4ebe-ad52-57e066a66cc5","fn":"def x(): return 1"}' * 12
        raw_chunks = SentenceChunkSplitter().split_text(dense, max_characters=2000, overlap_characters=0)
        bounded = enforce_token_budget(raw_chunks, max_tokens=220, overlap_tokens=20, model_name="all-MiniLM-L6-v2")
        assert len(bounded) >= 2
        assert all(count_model_tokens(c.content, model_name="all-MiniLM-L6-v2") <= 218 for c in bounded)

        md_tbl = (
            "| Service | Status | Notes |\n"
            "| --- | --- | --- |\n"
            + "\n".join(f"| svc_{i} | active | detailed operational status note number {i} |" for i in range(45))
        )
        tbl_chunks = TableChunkSplitter().split_text(md_tbl, max_characters=2000, overlap_characters=0)
        tbl_bounded = enforce_token_budget(tbl_chunks, max_tokens=140, overlap_tokens=0, model_name="all-MiniLM-L6-v2")
        assert len(tbl_bounded) >= 2
        assert all(c.content.startswith("| Service | Status | Notes |\n| --- | --- | --- |") for c in tbl_bounded)
        assert all(c.token_count <= 138 for c in tbl_bounded)


class TestSplitterCorrectness:
    def test_sentence_and_paragraph_splitters_subsplit_oversized_single_blocks(self):
        huge_sentence = ("word " * 400).strip() + "."
        s_chunks = SentenceChunkSplitter().split_text(huge_sentence, max_characters=300, overlap_characters=50)
        assert len(s_chunks) >= 5
        assert all(len(c.content) <= 300 for c in s_chunks)
        ChunkValidator(max_characters=300).validate_chunks(s_chunks)

        huge_para = ("alpha beta gamma delta " * 120).strip()
        p_chunks = ParagraphChunkSplitter().split_text(huge_para, max_characters=300, overlap_characters=50)
        assert len(p_chunks) >= 5
        assert all(len(c.content) <= 300 for c in p_chunks)
        ChunkValidator(max_characters=300).validate_chunks(p_chunks)

    def test_markdown_delegates_embedded_tables_with_section_path_and_headers(self):
        doc = (
            "# Platform Guide\n\n"
            "## Quota Matrix\n\n"
            "Introductory prose before table.\n\n"
            "| Tier | Max Docs | Max Tokens |\n"
            "| --- | --- | --- |\n"
            + "\n".join(f"| TIER_{i} | {100 + i} | {1000 + i} |" for i in range(30))
        )
        chunks = MarkdownChunkSplitter().split_text(doc, max_characters=400, overlap_characters=50)
        table_chunks = [c for c in chunks if (c.metadata_json or {}).get("has_table_headers")]
        assert len(table_chunks) >= 2
        assert all(c.content.startswith("| Tier | Max Docs | Max Tokens |") for c in table_chunks)
        assert all(c.section_path == ["# Platform Guide", "## Quota Matrix"] for c in table_chunks)

    def test_table_splitter_handles_quoted_multiline_csv(self):
        csv_text = (
            'id,name,description\n'
            '1,Alpha,"First line\nSecond line inside quotes"\n'
            '2,Beta,"Another\nmultiline cell"\n'
            '3,Gamma,"Third row"\n'
        )
        chunks = TableChunkSplitter().split_text(csv_text, max_characters=95, overlap_characters=0)
        assert len(chunks) >= 2
        assert all(c.content.startswith("id,name,description\n") for c in chunks)
        # Ensure quoted multiline record #1 stayed intact on a single logical row
        assert any("First line Second line inside quotes" in c.content for c in chunks)


class TestChunkServiceTokenAndPageSpanIntegration:
    @pytest.mark.asyncio
    async def test_chunk_service_enforces_token_budget_and_preserves_page_spans_on_table_doc(self):
        doc_id = uuid.uuid4()
        ver_id = uuid.uuid4()
        p1 = "| Key | Value |\n| --- | --- |\n" + "\n".join(f"| k{i} | value_entry_{i} |" for i in range(25))
        p2 = "| Key | Value |\n| --- | --- |\n" + "\n".join(f"| p2_k{i} | page_two_entry_{i} |" for i in range(25))
        full_text = f"{p1}\n\n{p2}"

        mock_doc = MagicMock(
            id=doc_id,
            tenant_id="t1",
            filename="metrics.md",
            relative_path="metrics.md",
            status="INGESTED",
        )
        mock_ver = MagicMock(
            id=ver_id,
            document_id=doc_id,
            extracted_text_path="t1/metrics/text.txt",
            metadata_json={
                "mime_type": "text/markdown",
                "page_spans": [
                    {"page": 1, "start_char": 0, "end_char": len(p1)},
                    {"page": 2, "start_char": len(p1) + 2, "end_char": len(full_text)},
                ],
            },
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
                max_characters=800,
                overlap_characters=0,
            )

        assert len(chunks) >= 2
        assert all(c.token_count <= 220 for c in chunks)
        assert any(1 in (c.page_numbers or []) for c in chunks)
        assert any(2 in (c.page_numbers or []) for c in chunks)
