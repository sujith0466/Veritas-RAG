"""Blue-Green Qdrant Vector Migration Helper (WP-OPT-5).

Supports migrating staged embeddings/chunks into a new model-versioned Qdrant collection
without mutating or deleting the source collection, enabling safe rollback.
"""

from dataclasses import dataclass
import uuid

from backend.modules.vector.providers.base import BaseVectorDBProvider
from backend.modules.vector.schemas.payload import CollectionConfigDTO, VectorPointDTO


@dataclass(frozen=True)
class MigrationReport:
    source_collection: str
    target_collection: str
    model_name: str
    dimension: int
    points_migrated: int
    dry_run: bool


class BlueGreenVectorMigrator:
    """Migrates tenant vectors into a model-versioned target collection."""

    def __init__(self, provider: BaseVectorDBProvider) -> None:
        self.provider = provider

    async def migrate_records(
        self,
        *,
        tenant_id: str,
        source_collection: str,
        target_collection: str,
        model_name: str,
        dimension: int,
        records: list[dict],
        dry_run: bool = True,
        batch_size: int = 100,
    ) -> MigrationReport:
        """Upsert tenant-scoped records into `target_collection` without touching `source_collection`."""
        if not tenant_id or not str(tenant_id).strip():
            raise ValueError("tenant_id is required for blue-green vector migration.")
        if source_collection == target_collection:
            raise ValueError("source_collection and target_collection must differ.")

        if dry_run:
            return MigrationReport(
                source_collection=source_collection,
                target_collection=target_collection,
                model_name=model_name,
                dimension=dimension,
                points_migrated=len(records),
                dry_run=True,
            )

        from backend.core.config import get_settings as _get_settings

        await self.provider.ensure_collection(
            CollectionConfigDTO(
                collection_name=target_collection,
                dimension=dimension,
                distance_metric="Cosine",
                on_disk_payload=True,
                vectors_on_disk=bool(getattr(_get_settings().qdrant, "vectors_on_disk", False)),
                scalar_quantization=True,
            )
        )
        await self.provider.create_payload_indexes(
            collection_name=target_collection,
            indexed_fields=[
                "tenant_id",
                "document_id",
                "document_version_id",
                "content_hash",
            ],
        )

        migrated = 0
        for i in range(0, len(records), max(1, batch_size)):
            batch = records[i : i + max(1, batch_size)]
            points = [
                VectorPointDTO(
                    point_id=str(rec.get("point_id") or uuid.uuid4()),
                    vector=list(rec["vector"]),
                    payload={
                        **dict(rec.get("payload") or {}),
                        "tenant_id": str(tenant_id),
                        "model_name": model_name,
                    },
                )
                for rec in batch
            ]
            migrated += await self.provider.upsert_points(target_collection, points)

        return MigrationReport(
            source_collection=source_collection,
            target_collection=target_collection,
            model_name=model_name,
            dimension=dimension,
            points_migrated=migrated,
            dry_run=False,
        )
