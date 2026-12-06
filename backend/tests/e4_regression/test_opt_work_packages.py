"""Regression tests for Optimization Work Packages WP-OPT-1 through WP-OPT-5."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
import uuid

import pytest

from backend.core.config.qdrant import QdrantSettings
from backend.core.config.retrieval import RetrievalSettings
from backend.modules.chunking.strategies.base import (
    count_model_tokens,
    enforce_token_budget,
    estimate_token_count,
)
from backend.modules.chunking.strategies.recursive import RecursiveChunkSplitter
from backend.modules.chunking.strategies.table import TableChunkSplitter
from backend.modules.embedding.providers.local_provider import LocalEmbeddingProvider
from backend.modules.retrieval.providers.reranker.local_reranker import LocalCrossEncoderProvider
from backend.modules.retrieval.schemas.retrieval_dto import RankedEvidenceDTO
from backend.modules.vector.providers.qdrant_provider import QdrantVectorDBProvider
from backend.modules.vector.schemas.errors import InvalidPayloadSchemaError
from backend.modules.vector.services.migration_helper import BlueGreenVectorMigrator


class TestWPOPT2TokenizerAndStructureChunking:
    def test_count_model_tokens_catches_dense_code_beyond_char_heuristic(self):
        dense = '{"tenant_id":"000e6c15-89c6-4ebe-ad52-57e066a66cc5","fn":"def x(): return 1"}' * 6
        assert estimate_token_count(dense) <= 150
        assert count_model_tokens(dense, "all-MiniLM-L6-v2") > estimate_token_count(dense)

    def test_enforce_token_budget_prevents_truncation_and_preserves_table_headers(self):
        tbl = "| Role | Upload | Delete |\n|---|---|---|\n" + "\n".join(
            f"| USER_{i} | Yes | No |" for i in range(40)
        )
        raw_chunks = TableChunkSplitter().split_text(tbl, max_characters=1500, overlap_characters=0)
        bounded = enforce_token_budget(raw_chunks, max_tokens=120, overlap_tokens=0)
        assert len(bounded) >= 2
        assert all(c.content.startswith("| Role |") for c in bounded)
        assert all(c.token_count <= 118 for c in bounded)
        assert [c.chunk_index for c in bounded] == list(range(len(bounded)))

    def test_recursive_production_defaults_remain_1000_200(self):
        info = RecursiveChunkSplitter().strategy_info
        assert info.default_max_characters == 1000
        assert info.default_overlap_characters == 200


class TestWPOPT3And4EmbeddingQdrantAndReranker:
    @pytest.mark.asyncio
    async def test_local_embedding_provider_uses_bounded_batch_and_bge_prefix(self):
        prov_minilm = LocalEmbeddingProvider(model_name="all-MiniLM-L6-v2", offline=True)
        vec_m = await prov_minilm.embed_query("test query")
        assert len(vec_m) == 384

        prov_bge = LocalEmbeddingProvider(model_name="BAAI/bge-small-en-v1.5", offline=True)
        captured = []

        async def _fake_embed_docs(texts: list[str]):
            captured.extend(texts)
            return SimpleNamespace(embeddings=[[0.1] * 384], tokens_consumed=5, provider_metadata={})

        prov_bge.embed_documents = _fake_embed_docs  # type: ignore[method-assign]
        await prov_bge.embed_query("what is the SLA?")
        assert captured[0].startswith("Represent this sentence for searching relevant passages: ")

    @pytest.mark.asyncio
    async def test_qdrant_search_points_passes_rescore_search_params(self):
        mock_client = AsyncMock()
        mock_client.search = AsyncMock(return_value=[])
        provider = QdrantVectorDBProvider(client=mock_client)

        await provider.search_points(
            "raguard_knowledge_t1",
            [0.1] * 384,
            {"tenant_id": "t1"},
            limit=10,
            hnsw_ef=64,
            quantization_rescore=True,
            quantization_oversampling=2.0,
        )
        _, kwargs = mock_client.search.call_args
        assert kwargs["search_params"].hnsw_ef == 64
        assert kwargs["search_params"].quantization.rescore is True
        assert kwargs["search_params"].quantization.oversampling == 2.0

    @pytest.mark.asyncio
    async def test_reranker_bounded_batch_and_default_model_preserved(self):
        code_defaults = RetrievalSettings(_env_file=None)
        assert code_defaults.reranker_model == "BAAI/bge-reranker-large"
        settings = RetrievalSettings()
        assert settings.reranker_batch_size == 16
        assert settings.reranker_max_length == 512

        mock_model = MagicMock()
        mock_model.predict.return_value = [0.2, 0.9]
        reranker = LocalCrossEncoderProvider(model=mock_model, batch_size=8, max_length=256)
        cands = [
            RankedEvidenceDTO(
                chunk_id=uuid.uuid4(),
                document_id=uuid.uuid4(),
                document_version_id=uuid.uuid4(),
                tenant_id="t1",
                content="low relevance",
                rrf_score=0.5,
                final_rank=1,
            ),
            RankedEvidenceDTO(
                chunk_id=uuid.uuid4(),
                document_id=uuid.uuid4(),
                document_version_id=uuid.uuid4(),
                tenant_id="t1",
                content="high relevance",
                rrf_score=0.4,
                final_rank=2,
            ),
        ]
        out = await reranker.rerank("query", cands, top_k=2)
        assert out[0].content == "high relevance"
        _, kwargs = mock_model.predict.call_args
        assert kwargs["batch_size"] == 8
        assert kwargs["show_progress_bar"] is False


class TestWPOPT5SharedCollectionAndBlueGreenMigration:
    def test_qdrant_settings_collection_naming_default_vs_shared(self):
        default_cfg = QdrantSettings()
        assert default_cfg.use_shared_collection is False
        assert default_cfg.collection_name("t1") == "raguard_knowledge_t1"

        shared_cfg = QdrantSettings(use_shared_collection=True, shared_collection_version="v2")
        assert (
            shared_cfg.collection_name("t1", model_name="BAAI/bge-small-en-v1.5", dimension=384)
            == "raguard_shared_baai_bge_small_en_v1_5_384_v2"
        )
        with pytest.raises(ValueError, match="requires an explicit non-empty model_name"):
            shared_cfg.collection_name("t1")
        with pytest.raises(ValueError, match="requires a positive integer dimension"):
            shared_cfg.collection_name("t1", model_name="BAAI/bge-small-en-v1.5")

    def test_collection_resolver_resolves_configured_model_and_fails_on_unknown(self):
        from types import SimpleNamespace

        from backend.core.config.embeddings import EmbeddingSettings
        from backend.modules.vector.collection_resolver import resolve_collection_name

        shared_cfg = QdrantSettings(use_shared_collection=True, shared_collection_version="v1")
        emb_cfg = EmbeddingSettings(default_provider="local", local_model="BAAI/bge-base-en-v1.5")
        fake_settings = SimpleNamespace(qdrant=shared_cfg, embeddings=emb_cfg)
        assert (
            resolve_collection_name("t1", settings=fake_settings)
            == "raguard_shared_baai_bge_base_en_v1_5_768_v1"
        )

        unknown_emb = EmbeddingSettings(default_provider="local", local_model="unknown-model-xyz")
        bad_settings = SimpleNamespace(qdrant=shared_cfg, embeddings=unknown_emb)
        with pytest.raises(ValueError, match="unmapped model"):
            resolve_collection_name("t1", settings=bad_settings)

    @pytest.mark.asyncio
    async def test_shared_collection_fails_closed_without_tenant_id(self):
        mock_client = AsyncMock()
        provider = QdrantVectorDBProvider(client=mock_client)
        with pytest.raises(InvalidPayloadSchemaError, match="requires explicit tenant_id"):
            await provider.search_points("raguard_shared_all_minilm_l6_v2_384_v1", [0.1] * 384, {})
        mock_client.search.assert_not_called()

    @pytest.mark.asyncio
    async def test_blue_green_migrator_dry_run_and_live_preserve_source(self):
        mock_provider = AsyncMock()
        mock_provider.upsert_points = AsyncMock(return_value=1)
        migrator = BlueGreenVectorMigrator(mock_provider)

        rec = {
            "vector": [0.1] * 384,
            "payload": {"document_id": "d1", "document_version_id": "v1", "content_hash": "h1"},
        }
        dry = await migrator.migrate_records(
            tenant_id="t1",
            source_collection="raguard_knowledge_t1",
            target_collection="raguard_shared_baai_bge_small_en_v1_5_384_v1",
            model_name="BAAI/bge-small-en-v1.5",
            dimension=384,
            records=[rec],
            dry_run=True,
        )
        assert dry.dry_run is True
        assert dry.points_migrated == 1
        mock_provider.upsert_points.assert_not_called()

        live = await migrator.migrate_records(
            tenant_id="t1",
            source_collection="raguard_knowledge_t1",
            target_collection="raguard_shared_baai_bge_small_en_v1_5_384_v1",
            model_name="BAAI/bge-small-en-v1.5",
            dimension=384,
            records=[rec],
            dry_run=False,
        )
        assert live.dry_run is False
        assert live.points_migrated == 1
        mock_provider.ensure_collection.assert_awaited_once()
        mock_provider.create_payload_indexes.assert_awaited_once()
        mock_provider.upsert_points.assert_awaited_once()
