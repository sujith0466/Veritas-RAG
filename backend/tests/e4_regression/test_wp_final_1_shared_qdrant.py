"""WP-FINAL-1 targeted tests for shared-mode tenant counts, blue-green compatibility, and script safety."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

import pytest

from backend.modules.knowledge_health.audits.integrity import IntegrityAuditor
from backend.modules.vector.collection_resolver import (
    resolve_collection_name,
    validate_collection_access,
)
from backend.modules.vector.providers.qdrant_provider import (
    InvalidPayloadSchemaError,
    QdrantVectorDBProvider,
)
from backend.modules.vector.services.migration_helper import BlueGreenVectorMigrator
from backend.modules.vector.services.vector_service import VectorStorageService


class TestPhase1SharedModeTenantAwareCounts:
    @pytest.mark.asyncio
    async def test_qdrant_count_points_fails_closed_without_tenant_id_on_shared(self):
        mock_client = AsyncMock()
        provider = QdrantVectorDBProvider(client=mock_client)
        with pytest.raises(InvalidPayloadSchemaError, match="requires explicit tenant_id"):
            await provider.count_points("raguard_shared_all_minilm_l6_v2_384_v1", {})
        with pytest.raises(InvalidPayloadSchemaError, match="requires explicit tenant_id"):
            await provider.count_points(
                "raguard_shared_all_minilm_l6_v2_384_v1", {"tenant_id": "   "}
            )
        mock_client.count.assert_not_called()

    @pytest.mark.asyncio
    async def test_qdrant_count_points_filters_by_tenant_id(self):
        mock_client = AsyncMock()
        mock_client.count = AsyncMock(return_value=SimpleNamespace(count=7))
        provider = QdrantVectorDBProvider(client=mock_client)

        count = await provider.count_points(
            "raguard_shared_all_minilm_l6_v2_384_v1",
            {"tenant_id": "tenant-a"},
        )
        assert count == 7
        mock_client.count.assert_awaited_once()
        _, kwargs = mock_client.count.call_args
        assert kwargs["exact"] is True
        assert kwargs["count_filter"].must[0].key == "tenant_id"
        assert kwargs["count_filter"].must[0].match.value == "tenant-a"

    @pytest.mark.asyncio
    async def test_integrity_auditor_isolates_tenant_counts_in_shared_collection(self):
        shared_col = "raguard_shared_all_minilm_l6_v2_384_v1"
        tenant_counts = {"tenant-a": 3, "tenant-b": 9}

        async def fake_count_points(col: str, filters: dict[str, str] | None = None) -> int:
            assert col == shared_col
            assert filters and "tenant_id" in filters
            return tenant_counts[filters["tenant_id"]]

        provider = MagicMock()
        provider.count_points = AsyncMock(side_effect=fake_count_points)
        provider.get_collection_info = AsyncMock(
            return_value=SimpleNamespace(points_count=12, vector_dimension=384, status="green")
        )
        dispatcher = MagicMock()
        dispatcher.publish = AsyncMock()

        def make_session(pg_count: int) -> AsyncMock:
            session = AsyncMock()
            pg_res = MagicMock()
            pg_res.scalar_one_or_none.return_value = pg_count
            meta_res = MagicMock()
            meta_res.scalars.return_value.all.return_value = [shared_col]
            session.execute = AsyncMock(side_effect=[pg_res, meta_res])
            return session

        auditor_a = IntegrityAuditor(make_session(3), provider=provider, dispatcher=dispatcher)
        audit_a = await auditor_a.verify_tenant_parity("tenant-a")
        assert audit_a.qdrant_point_count == 3
        assert audit_a.pg_chunk_count == 3
        assert audit_a.is_synced is True

        auditor_b = IntegrityAuditor(make_session(9), provider=provider, dispatcher=dispatcher)
        audit_b = await auditor_b.verify_tenant_parity("tenant-b")
        assert audit_b.qdrant_point_count == 9
        assert audit_b.pg_chunk_count == 9
        assert audit_b.is_synced is True
        provider.get_collection_info.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_integrity_auditor_missing_tenant_fails_closed(self):
        auditor = IntegrityAuditor(AsyncMock(), provider=MagicMock(), dispatcher=MagicMock())
        with pytest.raises(ValueError, match="non-empty tenant_id"):
            await auditor.verify_tenant_parity("")

    @pytest.mark.asyncio
    async def test_dashboard_service_uses_tenant_filtered_count_in_shared_mode(self):
        from backend.modules.dashboard.services.dashboard_service import DashboardService

        shared_col = "raguard_shared_all_minilm_l6_v2_384_v1"
        session = AsyncMock()

        r_chunks = MagicMock()
        r_chunks.first.return_value = (4, 120.0)
        r_strat = MagicMock()
        r_strat.all.return_value = [("recursive", 4)]
        r_embs = MagicMock()
        r_embs.all.return_value = [("local", "all-MiniLM-L6-v2", 384, 4)]
        r_tokens = MagicMock()
        r_tokens.scalar_one_or_none.return_value = 480
        r_scans = MagicMock()
        r_scans.scalars.return_value.all.return_value = []
        r_docs = MagicMock()
        r_docs.first.return_value = (2, 2, 0, 0)
        r_meta = MagicMock()
        r_meta.scalars.return_value.all.return_value = [shared_col]
        r_jobs = MagicMock()
        r_jobs.scalar_one_or_none.return_value = 50.0

        session.execute = AsyncMock(
            side_effect=[r_chunks, r_strat, r_embs, r_tokens, r_scans, r_docs, r_meta, r_jobs]
        )

        fake_provider = MagicMock()
        fake_provider.get_collection_info = AsyncMock(
            return_value=SimpleNamespace(points_count=999, vector_dimension=384, status="green")
        )
        fake_provider.count_points = AsyncMock(return_value=4)

        with patch(
            "backend.modules.dashboard.services.dashboard_service.VectorProviderFactory.get_provider",
            return_value=fake_provider,
        ):
            svc = DashboardService(session)
            summary = await svc.get_knowledge_intelligence_summary("tenant-a")

        assert summary.parity_audit_status == "PARITY_CONFIRMED (4 == 4)"
        assert summary.total_vector_points == 4
        fake_provider.count_points.assert_awaited_once_with(shared_col, {"tenant_id": "tenant-a"})


class TestPhase2BlueGreenModelVersionCompatibility:
    def test_validate_collection_access_supports_active_and_previous_shared_versions(self):
        from backend.core.config.embeddings import EmbeddingSettings
        from backend.core.config.qdrant import QdrantSettings

        cfg = SimpleNamespace(
            qdrant=QdrantSettings(use_shared_collection=True, shared_collection_version="v2"),
            embeddings=EmbeddingSettings(default_provider="local", local_model="BAAI/bge-small-en-v1.5"),
        )
        current_col = resolve_collection_name("tenant-a", settings=cfg)
        prev_col = "raguard_shared_all_minilm_l6_v2_384_v1"

        assert validate_collection_access(current_col, "tenant-a", settings=cfg) == current_col
        assert (
            validate_collection_access(
                prev_col,
                "tenant-a",
                known_tenant_collections=[prev_col],
                settings=cfg,
            )
            == prev_col
        )

        with pytest.raises(ValueError, match="Cross-tenant collection access denied"):
            validate_collection_access(
                "raguard_knowledge_tenant-b",
                "tenant-a",
                known_tenant_collections=["raguard_knowledge_tenant-b"],
                settings=cfg,
            )
        with pytest.raises(ValueError, match="Cross-tenant collection access denied"):
            validate_collection_access(
                "raguard_shared_other_model_768_v9",
                "tenant-a",
                known_tenant_collections=[prev_col],
                settings=cfg,
            )

    @pytest.mark.asyncio
    async def test_vector_service_delete_and_status_honor_previous_version_metadata(self):
        prev_col = "raguard_shared_all_minilm_l6_v2_384_v1"
        session = AsyncMock()
        meta_cols_res = MagicMock()
        meta_cols_res.scalars.return_value.all.return_value = [prev_col]
        meta_rows_res = MagicMock()
        meta_rows_res.scalars.return_value.all.return_value = [SimpleNamespace(id=uuid.uuid4())]
        meta_status_res = MagicMock()
        meta_status_res.scalars.return_value.all.return_value = [prev_col]
        session.execute = AsyncMock(side_effect=[meta_cols_res, meta_rows_res, meta_status_res, meta_status_res])

        provider = MagicMock()
        provider.delete_points_by_filter = AsyncMock(return_value=2)
        provider.count_points = AsyncMock(return_value=2)
        provider.get_collection_info = AsyncMock(
            return_value=SimpleNamespace(
                collection_name=prev_col,
                points_count=99,
                indexed_vectors_count=99,
                status="green",
                vector_dimension=384,
            )
        )

        svc = VectorStorageService(session=session, provider=provider)
        svc.repo = MagicMock()
        svc.repo.update_sync_status = AsyncMock()
        svc.repo.soft_delete_by_document = AsyncMock()

        deleted = await svc.delete_document_points(uuid.uuid4(), "tenant-a", collection_name=prev_col)
        assert deleted == 2

        status = await svc.get_collection_status(prev_col, "tenant-a")
        assert status.collection_name == prev_col
        assert status.points_count == 2

        with pytest.raises(ValueError, match="Cross-tenant collection access denied"):
            await svc.get_collection_status("raguard_knowledge_tenant-b", "tenant-a")

    @pytest.mark.asyncio
    async def test_blue_green_migrator_supports_rollback_by_preserving_source(self):
        provider = AsyncMock()
        provider.upsert_points = AsyncMock(return_value=1)
        migrator = BlueGreenVectorMigrator(provider)

        res = await migrator.migrate_records(
            tenant_id="tenant-a",
            source_collection="raguard_shared_all_minilm_l6_v2_384_v1",
            target_collection="raguard_shared_baai_bge_small_en_v1_5_384_v2",
            model_name="BAAI/bge-small-en-v1.5",
            dimension=384,
            records=[
                {
                    "vector": [0.1] * 384,
                    "payload": {
                        "document_id": "d1",
                        "document_version_id": "v1",
                        "content_hash": "h1",
                    },
                }
            ],
            dry_run=False,
        )
        assert res.source_collection == "raguard_shared_all_minilm_l6_v2_384_v1"
        assert res.points_migrated == 1
        provider.delete_points_by_filter.assert_not_called()


class TestPhase3QdrantScriptsSafety:
    def test_scripts_use_resolve_collection_name_and_avoid_destructive_recreate(self):
        root = Path(__file__).resolve().parents[3]
        audit_src = (root / "backend/scripts/audit_qdrant_migration.py").read_text(encoding="utf-8")
        demo_src = (root / "backend/scripts/utilities/demo_bootstrap.py").read_text(encoding="utf-8")
        archive_src = (root / "backend/scripts/verify_archive_sync.py").read_text(encoding="utf-8")

        assert "resolve_collection_name" in audit_src
        assert "resolve_collection_name" in demo_src
        assert "resolve_collection_name" in archive_src
        assert "recreate_collection" not in archive_src
        assert '"tenant_id"' in archive_src
