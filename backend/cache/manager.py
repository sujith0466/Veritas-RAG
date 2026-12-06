"""Cache Abstraction Manager.

Provides generic infrastructure-level methods for caching operations.
Automatically enforces serialization, key namespaces, and TTL profiles.
Degrades fail-open on transient Redis errors so cache outages do not crash callers.
"""

from typing import Any

import structlog

from backend.cache.client import get_redis_client
from backend.cache.keys import CacheKeyBuilder, TTLProfile
from backend.cache.metrics import RedisMetrics
from backend.cache.serializers import CacheSerializer

logger = structlog.get_logger(__name__)


class CacheManager:
    """Infrastructure-level manager for generic caching operations."""

    @classmethod
    async def get(
        cls, tenant: str, domain: str, entity: str, entity_id: str | Any
    ) -> Any | None:
        """Retrieve and deserialize a value from the cache (fail-open on Redis error)."""
        key = CacheKeyBuilder.build(tenant, domain, entity, entity_id)
        client = get_redis_client()

        try:
            value = await client.get(key)
            if value is None:
                RedisMetrics.record_miss()
                return None

            RedisMetrics.record_hit()
            return CacheSerializer.deserialize(value)
        except Exception as e:
            RedisMetrics.record_retry()
            logger.warning("CacheManager.get failed open on Redis error", key=key, error=str(e))
            return None

    @classmethod
    async def set(
        cls,
        tenant: str,
        domain: str,
        entity: str,
        entity_id: str | Any,
        value: Any,
        ttl: TTLProfile = TTLProfile.SHORT,
    ) -> None:
        """Serialize and store a value in the cache with a predefined TTL profile."""
        key = CacheKeyBuilder.build(tenant, domain, entity, entity_id)
        serialized_value = CacheSerializer.serialize(value)
        client = get_redis_client()

        try:
            await client.set(key, serialized_value, ex=int(ttl.value))
        except Exception as e:
            RedisMetrics.record_retry()
            logger.warning("CacheManager.set failed open on Redis error", key=key, error=str(e))

    @classmethod
    async def delete(
        cls, tenant: str, domain: str, entity: str, entity_id: str | Any
    ) -> None:
        """Delete a key from the cache."""
        key = CacheKeyBuilder.build(tenant, domain, entity, entity_id)
        client = get_redis_client()

        try:
            await client.delete(key)
        except Exception as e:
            RedisMetrics.record_retry()
            logger.warning("CacheManager.delete failed open on Redis error", key=key, error=str(e))
