"""Semantic Similarity Chunk Splitter (`semantic`).

Detects semantic topic shifts across adjacent sentence windows using:
1. An injected synchronous embedding callable (`embed_fn`), or
2. An already-cached local `SentenceTransformer` from `EmbeddingProviderFactory._PROVIDER_INSTANCES`
   (reusing the cached local model without duplicate loading or paid API calls).

Falls back deterministically to paragraph/recursive structural splitting when fewer than
3 sentences exist, document sentence count exceeds safe CPU batch bounds, or no local
embedding function is available.
"""

from __future__ import annotations

import math
import re
from typing import Any, Callable

from backend.modules.chunking.schemas.chunk import ChunkDTO, StrategyInfoDTO

from .base import BaseChunkSplitter, estimate_token_count
from .recursive import RecursiveChunkSplitter

_PARA_SPLIT_RE = re.compile(r"\n{2,}")
_SENT_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")

EmbedBatchFn = Callable[[list[str]], list[list[float]]]


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na <= 1e-12 or nb <= 1e-12:
        return 0.0
    return dot / (na * nb)


def _resolve_cached_local_embed_fn() -> EmbedBatchFn | None:
    """Return a zero-API, zero-duplicate-load embed_fn if a local provider is cached."""
    try:
        from backend.modules.embedding.providers.factory import _PROVIDER_INSTANCES

        for key, provider in _PROVIDER_INSTANCES.items():
            if not key.startswith("local::"):
                continue
            model = getattr(provider, "_model", None)
            if model is not None and hasattr(model, "encode"):
                def _encode(texts: list[str], _m: Any = model) -> list[list[float]]:
                    vecs = _m.encode(
                        texts,
                        batch_size=32,
                        normalize_embeddings=True,
                        show_progress_bar=False,
                    )
                    return [list(map(float, v)) for v in vecs]

                return _encode
    except Exception:
        return None
    return None


class SemanticChunkSplitter(BaseChunkSplitter):
    """Embedding-similarity semantic boundary splitter with deterministic structural fallback."""

    MAX_SENTENCES_FOR_SEMANTIC = 250

    def __init__(
        self,
        embed_fn: EmbedBatchFn | None = None,
        breakpoint_percentile: float = 20.0,
    ) -> None:
        self._embed_fn = embed_fn
        self._breakpoint_percentile = max(5.0, min(50.0, breakpoint_percentile))

    @property
    def strategy_info(self) -> StrategyInfoDTO:
        return StrategyInfoDTO(
            id="semantic",
            display_name="Semantic Chunking",
            description="Detects topic boundaries via cosine similarity drops across local sentence embeddings with deterministic fallback.",
            status="supported",
            requires=[],
            supported_mime_types=["text/plain", "text/markdown", "text/html"],
            default_max_characters=1000,
            default_overlap_characters=0,
        )

    @staticmethod
    def _extract_sentences_with_para_breaks(text: str) -> list[tuple[str, bool]]:
        """Return list of (sentence_text, starts_new_paragraph)."""
        out: list[tuple[str, bool]] = []
        paragraphs = [p.strip() for p in _PARA_SPLIT_RE.split(text.strip()) if p.strip()]
        for p_idx, para in enumerate(paragraphs):
            sents = [s.strip() for s in _SENT_SPLIT_RE.split(para) if s.strip()]
            for s_idx, sent in enumerate(sents):
                out.append((sent, p_idx > 0 and s_idx == 0))
        return out

    def _fallback_structural(
        self,
        text: str,
        max_characters: int,
        overlap_characters: int,
        base_meta: dict[str, Any],
        reason: str,
    ) -> list[ChunkDTO]:
        sub = RecursiveChunkSplitter()
        dtos = sub.split_text(
            text,
            max_characters=max_characters,
            overlap_characters=overlap_characters,
            base_metadata=base_meta,
        )
        for dto in dtos:
            dto.metadata_json["semantic_fallback"] = True
            dto.metadata_json["semantic_fallback_reason"] = reason
        return dtos

    def split_text(
        self,
        text: str,
        max_characters: int = 1000,
        overlap_characters: int = 0,
        base_metadata: dict[str, Any] | None = None,
    ) -> list[ChunkDTO]:
        if not text or not text.strip():
            return []

        base_meta = dict(base_metadata or {})
        sent_pairs = self._extract_sentences_with_para_breaks(text)
        if len(sent_pairs) < 3:
            return self._fallback_structural(
                text, max_characters, overlap_characters, base_meta, "too_few_sentences"
            )
        if len(sent_pairs) > self.MAX_SENTENCES_FOR_SEMANTIC:
            return self._fallback_structural(
                text, max_characters, overlap_characters, base_meta, "exceeds_sentence_cap"
            )

        embed_fn = self._embed_fn or _resolve_cached_local_embed_fn()
        if embed_fn is None:
            return self._fallback_structural(
                text, max_characters, overlap_characters, base_meta, "no_local_embedder_cached"
            )

        sentences = [s for s, _ in sent_pairs]
        # Contextual 3-sentence sliding window for smoother topic representation
        windows: list[str] = []
        for idx in range(len(sentences)):
            lo = max(0, idx - 1)
            hi = min(len(sentences), idx + 2)
            windows.append(" ".join(sentences[lo:hi]))

        try:
            vectors = embed_fn(windows)
        except Exception:
            return self._fallback_structural(
                text, max_characters, overlap_characters, base_meta, "embedding_call_failed"
            )

        if len(vectors) != len(sentences):
            return self._fallback_structural(
                text, max_characters, overlap_characters, base_meta, "embedding_length_mismatch"
            )

        sims = [
            _cosine_similarity(vectors[i], vectors[i + 1])
            for i in range(len(vectors) - 1)
        ]
        sorted_sims = sorted(sims)
        p_idx = max(0, min(len(sorted_sims) - 1, int((self._breakpoint_percentile / 100.0) * len(sorted_sims))))
        threshold = sorted_sims[p_idx]

        # Group sentences into semantic blocks separated at cosine drops <= threshold
        groups: list[list[tuple[str, bool]]] = [[sent_pairs[0]]]
        for i, sim in enumerate(sims):
            if sim <= threshold:
                groups.append([sent_pairs[i + 1]])
            else:
                groups[-1].append(sent_pairs[i + 1])

        dtos: list[ChunkDTO] = []
        sub_splitter: RecursiveChunkSplitter | None = None

        for grp in groups:
            # Reconstruct paragraph breaks inside the semantic group
            parts: list[str] = []
            cur_para: list[str] = []
            for sent, is_new_para in grp:
                if is_new_para and cur_para:
                    parts.append(" ".join(cur_para))
                    cur_para = [sent]
                else:
                    cur_para.append(sent)
            if cur_para:
                parts.append(" ".join(cur_para))
            block_text = "\n\n".join(parts).strip()
            if not block_text:
                continue

            sem_meta = {
                **base_meta,
                "semantic_chunking": True,
                "semantic_fallback": False,
                "semantic_threshold": round(float(threshold), 4),
            }
            if len(block_text) <= max_characters:
                dtos.append(
                    ChunkDTO(
                        chunk_index=len(dtos),
                        content=block_text,
                        character_count=len(block_text),
                        token_count=estimate_token_count(block_text),
                        metadata_json=sem_meta,
                    )
                )
            else:
                if sub_splitter is None:
                    sub_splitter = RecursiveChunkSplitter()
                for sub in sub_splitter.split_text(
                    block_text,
                    max_characters=max_characters,
                    overlap_characters=overlap_characters,
                    base_metadata=sem_meta,
                ):
                    sub.chunk_index = len(dtos)
                    dtos.append(sub)

        return dtos


SemanticChunkSplitterPlaceholder = SemanticChunkSplitter
