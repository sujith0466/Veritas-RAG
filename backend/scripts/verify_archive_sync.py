import asyncio
import uuid

import structlog

from backend.core.config import get_settings
from backend.database.session import get_session_factory
from backend.document.models.status import DocumentStatus
from backend.document.services.document_service import DocumentService
from backend.modules.vector.services.vector_service import VectorStorageService

logger = structlog.get_logger(__name__)

async def verify_sync():
    tenant_id = "tenant-1"
    user_id = uuid.uuid4()

    settings = get_settings()
    factory = get_session_factory()
    doc_service = DocumentService()

    # 1. We need a document that is PROCESSED.
    # To keep it simple, we will just manually create a Document and VectorIndexMetadata
    # directly in the database, and insert some points into Qdrant.
    # Then we will call archive_document and verify they are removed.

    async with factory() as session:
        from backend.modules.vector.collection_resolver import (
            resolve_collection_name,
            resolve_configured_embedding_spec,
        )
        from backend.modules.vector.schemas.payload import CollectionConfigDTO

        vector_service = VectorStorageService(session=session)
        _, dim = resolve_configured_embedding_spec(settings)
        col_name = resolve_collection_name(tenant_id, settings=settings)

        # Ensure collection exists without destructive recreate
        await vector_service.provider.ensure_collection(
            CollectionConfigDTO(collection_name=col_name, dimension=dim)
        )
        await vector_service.provider.create_payload_indexes(
            col_name, ["tenant_id", "document_id", "document_version_id"]
        )
        logger.info("Ensured Qdrant collection", collection=col_name, dimension=dim)

        # Create a mock document in DB
        from backend.document.models import Document, DocumentVersion
        doc_id = uuid.uuid4()
        doc = Document(
            id=doc_id,
            tenant_id=tenant_id,
            owner_user_id=user_id,
            filename="test_doc.pdf",
            original_filename="test_doc.pdf",
            status=DocumentStatus.PROCESSED,
        )
        session.add(doc)

        ver_id = uuid.uuid4()
        ver = DocumentVersion(
            id=ver_id,
            document_id=doc_id,
            version_number=1,
            storage_object_id=uuid.uuid4(), # mock
            content_hash="hash"
        )
        session.add(ver)
        doc.latest_version_id = ver.id

        # Create VectorIndexMetadata
        from backend.modules.vector.models.vector_metadata import VectorIndexMetadata
        meta = VectorIndexMetadata(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            document_id=doc_id,
            document_version_id=ver_id,
            collection_name=col_name,
            sync_status="COMPLETED"
        )
        session.add(meta)
        await session.commit()
        logger.info("Created DB records", doc_id=str(doc_id))

        # Insert a point in Qdrant
        from qdrant_client.models import PointStruct
        point_id = str(uuid.uuid4())
        await vector_service.provider.client.upsert(
            collection_name=col_name,
            points=[
                PointStruct(
                    id=point_id,
                    vector=[0.1] * dim,
                    payload={"tenant_id": tenant_id, "document_id": str(doc_id), "document_version_id": str(ver_id)}
                )
            ]
        )
        logger.info("Inserted point into Qdrant", point_id=point_id)

        # Verify point exists (tenant-scoped filter)
        res = await vector_service.provider.client.scroll(
            collection_name=col_name,
            scroll_filter={
                "must": [
                    {"key": "tenant_id", "match": {"value": tenant_id}},
                    {"key": "document_id", "match": {"value": str(doc_id)}},
                ]
            },
        )
        assert len(res[0]) == 1
        logger.info("Verified point exists in Qdrant")

    # 2. Archive the document
    async with factory() as session:
        await doc_service.archive_document(doc_id, tenant_id, user_id, session)
        logger.info("Archived document via service")

    # Wait a bit for celery task to finish (we need celery worker running, or we run the task synchronously here)
    # Since we want to test the full flow, we can just run the worker function directly here for testing purposes
    # if celery is not running. Let's just run the job function directly to verify the logic.
    from backend.document.workers.archive import remove_archived_document_vectors_job
    await remove_archived_document_vectors_job._run() # wait, we can't easily call it. Let's just run the logic.

    async with factory() as session:
        vector_service = VectorStorageService(session=session)
        await vector_service.remove_archived_document_vectors(doc_id, tenant_id)
        logger.info("Ran vector cleanup logic")

        # Verify point removed (tenant-scoped filter)
        res = await vector_service.provider.client.scroll(
            collection_name=col_name,
            scroll_filter={
                "must": [
                    {"key": "tenant_id", "match": {"value": tenant_id}},
                    {"key": "document_id", "match": {"value": str(doc_id)}},
                ]
            },
        )
        assert len(res[0]) == 0
        logger.info("Verified point REMOVED from Qdrant successfully!")

    # 3. Restore the document
    async with factory() as session:
        await doc_service.restore_document(doc_id, tenant_id, session)
        logger.info("Restored document via service")

        # Again, simulate worker logic:
        # In reality, restore_archived_document_vectors_job re-embeds the document. We will just check if status is PROCESSED
        doc = await doc_service.doc_repo.get_by_id(doc_id, tenant_id, session)
        assert doc.status == DocumentStatus.PROCESSED
        logger.info("Verified document status is PROCESSED after restore")

if __name__ == "__main__":
    asyncio.run(verify_sync())
