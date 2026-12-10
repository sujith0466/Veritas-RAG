"""Wave 2 targeted tests for SCALE-004, SCALE-006, and SCALE-007/PR07-008."""

from __future__ import annotations

import asyncio
import io
import os
from pathlib import Path
from types import SimpleNamespace
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.core.config.database import DatabaseSettings
from backend.document.ocr.tesseract import TesseractOCREngine
from backend.document.schemas.errors import DocumentDomainException, DocumentErrorCode
from backend.document.storage.local import LocalStorageProvider
from backend.document.validators.pipeline import ValidationPipeline
from backend.document.validators.virus_scan import CompositeDocumentScanner
from backend.tasks.celery_app import celery_app


@pytest.mark.asyncio
async def test_scale_004_local_storage_and_pipeline_offload_blocking_io(tmp_path: Path):
    storage = LocalStorageProvider(root_path=tmp_path)
    payload = b"Veritas RAG async offloading test payload"
    stream = io.BytesIO(payload)
    stream.seek(4)

    dto = await storage.save_stream(stream, "tenant-1/doc.txt")
    assert stream.tell() == 4
    assert dto.file_size_bytes == len(payload)
    assert len(dto.checksum_sha256) == 64

    read_back = await storage.get_stream("tenant-1/doc.txt")
    assert read_back.read() == payload

    # ValidationPipeline preserves order and hash
    pipeline = ValidationPipeline(virus_scanner=CompositeDocumentScanner())
    res = await pipeline.validate(io.BytesIO(payload), "doc.txt", "text/plain")
    assert res.content_hash == dto.checksum_sha256
    assert res.file_size_bytes == len(payload)


def test_scale_006_celery_worker_recycling_and_redis_cleanup():
    assert celery_app.conf.worker_max_tasks_per_child is not None
    assert int(celery_app.conf.worker_max_tasks_per_child) > 0

    from backend.document.workers.ingestion import _async_process_job

    with (
        patch("backend.document.workers.ingestion._do_process_job", new_callable=AsyncMock, return_value={"status": "ok"}),
        patch("backend.database.engine.get_session_factory", return_value=MagicMock()),
        patch("backend.cache.client.disconnect_redis_pool", new_callable=AsyncMock) as mock_disc,
    ):
        res = asyncio.run(_async_process_job(MagicMock(), str(uuid.uuid4())))
        assert res == {"status": "ok"}
        mock_disc.assert_awaited_once()


@pytest.mark.asyncio
async def test_scale_006_ocr_enforces_max_pdf_pages():
    engine = TesseractOCREngine()
    fake_pdf = MagicMock()
    fake_pdf.__len__.return_value = 150
    fake_pdfium = SimpleNamespace(PdfDocument=MagicMock(return_value=fake_pdf))

    with (
        patch.dict(os.environ, {"OCR_MAX_PDF_PAGES": "100"}, clear=False),
        patch.dict("sys.modules", {"pypdfium2": fake_pdfium}),
    ):
        with pytest.raises(DocumentDomainException) as exc:
            await engine.process(io.BytesIO(b"%PDF-1.7 fake"), "test.pdf", timeout_seconds=5.0)
        assert exc.value.code == DocumentErrorCode.OCR_001
        fake_pdf.close.assert_called_once()


@pytest.mark.asyncio
async def test_scale_007_pgbouncer_prod_default_and_health_avoids_raw_engine():
    with patch.dict(
        os.environ,
        {
            "APP_ENVIRONMENT": "production",
            "DATABASE_URL": "postgresql+asyncpg://u:p@db:5432/raguard",
            "ALEMBIC_DATABASE_URL": "postgresql://u:p@db:5432/raguard",
            "PGBOUNCER_URL": "postgresql+asyncpg://u:p@pgbouncer:6432/raguard",
        },
        clear=False,
    ):
        os.environ.pop("USE_PGBOUNCER", None)
        ds = DatabaseSettings()
        assert ds.use_pgbouncer is True

    from backend.database.engine import check_db_health

    mock_conn = MagicMock()
    mock_conn.execute = AsyncMock()
    mock_ctx = MagicMock()
    mock_ctx.__aenter__ = AsyncMock(return_value=mock_conn)
    mock_ctx.__aexit__ = AsyncMock(return_value=False)
    mock_engine = MagicMock()
    mock_engine.connect = MagicMock(return_value=mock_ctx)

    with (
        patch("backend.database.engine.get_engine", return_value=mock_engine),
        patch("backend.database.engine.get_raw_engine") as mock_raw,
    ):
        ok = await check_db_health()
        assert ok is True
        mock_raw.assert_not_called()
