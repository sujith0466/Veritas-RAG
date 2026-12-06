"""Shared collection naming and embedding specification resolver."""

from __future__ import annotations

from typing import Any

from backend.core.config import get_settings

_KNOWN_MODEL_DIMENSIONS: dict[str, int] = {
    # Local SentenceTransformers
    "all-MiniLM-L6-v2": 384,
    "all-mpnet-base-v2": 768,
    "BAAI/bge-small-en-v1.5": 384,
    "BAAI/bge-base-en-v1.5": 768,
    "BAAI/bge-large-en-v1.5": 1024,
    # OpenAI
    "text-embedding-3-small": 1536,
    "text-embedding-3-large": 3072,
    "text-embedding-ada-002": 1536,
    # Cohere
    "embed-english-v3.0": 1024,
    "embed-multilingual-v3.0": 1024,
    "embed-english-light-v3.0": 384,
    "embed-multilingual-light-v3.0": 384,
}


def resolve_dimension_for_model(model_name: str) -> int:
    """Return known embedding dimension for a model or fail explicitly."""
    if model_name in _KNOWN_MODEL_DIMENSIONS:
        return _KNOWN_MODEL_DIMENSIONS[model_name]
    raise ValueError(
        f"Cannot safely resolve embedding dimension for unmapped model '{model_name}'."
    )


def resolve_configured_embedding_spec(settings: Any | None = None) -> tuple[str, int]:
    """Resolve (model_name, dimension) from active EmbeddingSettings or fail explicitly."""
    cfg = settings or get_settings()
    emb = getattr(cfg, "embeddings", None)
    if emb is None:
        raise ValueError("Cannot resolve embedding specification: settings.embeddings is missing.")

    provider = str(getattr(emb, "default_provider", "") or "").lower().strip()
    if provider == "local":
        model_name = str(getattr(emb, "local_model", "") or "").strip()
    elif provider == "openai":
        model_name = str(getattr(emb, "openai_model", "") or "").strip()
    elif provider == "cohere":
        model_name = str(getattr(emb, "cohere_model", "") or "").strip()
    else:
        raise ValueError(
            f"Cannot resolve embedding specification for unsupported provider '{provider}'."
        )

    if not model_name:
        raise ValueError(
            f"Cannot resolve embedding model_name for provider '{provider}'."
        )

    return model_name, resolve_dimension_for_model(model_name)


def resolve_collection_name(
    tenant_id: str | int,
    *,
    model_name: str | None = None,
    dimension: int | None = None,
    settings: Any | None = None,
) -> str:
    """Resolve Qdrant collection name consistently across per-tenant and shared modes."""
    cfg = settings or get_settings()
    qdrant_cfg = cfg.qdrant
    if not qdrant_cfg.use_shared_collection:
        return qdrant_cfg.collection_name(tenant_id)

    resolved_model = model_name
    resolved_dim = dimension

    if resolved_model is None or resolved_dim is None:
        if resolved_model is not None and resolved_dim is None:
            resolved_dim = resolve_dimension_for_model(resolved_model)
        else:
            cfg_model, cfg_dim = resolve_configured_embedding_spec(cfg)
            resolved_model = resolved_model or cfg_model
            resolved_dim = resolved_dim or cfg_dim

    return qdrant_cfg.collection_name(
        tenant_id,
        model_name=resolved_model,
        dimension=resolved_dim,
    )


def validate_collection_access(
    collection_name: str,
    tenant_id: str | int,
    *,
    known_tenant_collections: set[str] | list[str] | tuple[str, ...] | None = None,
    model_name: str | None = None,
    dimension: int | None = None,
    settings: Any | None = None,
) -> str:
    """Validate that collection_name belongs to tenant_id (active or blue-green previous version)."""
    cfg = settings or get_settings()
    prefix = cfg.qdrant.collection_prefix
    expected = resolve_collection_name(
        tenant_id,
        model_name=model_name,
        dimension=dimension,
        settings=cfg,
    )
    if collection_name == expected:
        return collection_name

    per_tenant_name = f"{prefix}_knowledge_{tenant_id}"
    is_shared = collection_name.startswith(f"{prefix}_shared_")
    if known_tenant_collections and collection_name in known_tenant_collections:
        if collection_name == per_tenant_name or is_shared:
            return collection_name

    raise ValueError(
        f"Cross-tenant collection access denied: '{collection_name}' does not belong to tenant '{tenant_id}'"
    )
