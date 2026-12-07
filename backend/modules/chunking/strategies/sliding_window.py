"""Boundary-Aware Sliding Window Chunk Splitter (`sliding_window`).

Chunks text using sentence/paragraph-aligned sliding windows with controlled overlap,
duplicate-tail suppression, and token-budget compatibility.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any

from backend.modules.chunking.schemas.chunk import ChunkDTO, StrategyInfoDTO

from .base import BaseChunkSplitter, estimate_token_count
from .recursive import RecursiveChunkSplitter

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n{2,}")


class SlidingWindowChunkSplitter(BaseChunkSplitter):
    """Boundary-aware sliding window with controlled overlap and duplicate suppression."""

    @property
    def strategy_info(self) -> StrategyInfoDTO:
        return StrategyInfoDTO(
            id="sliding_window",
            display_name="Sliding Window",
            description="Sentence and paragraph boundary-aware sliding window with controlled overlap.",
            status="supported",
            requires=[],
            supported_mime_types=["*"],
            default_max_characters=1000,
            default_overlap_characters=150,
        )

    @staticmethod
    def _segment_units(text: str, max_characters: int) -> list[str]:
        """Split text into sentence/paragraph units, sub-splitting oversized units safely."""
        raw_units = [u.strip() for u in _SENTENCE_SPLIT_RE.split(text.strip()) if u.strip()]
        units: list[str] = []
        sub_splitter: RecursiveChunkSplitter | None = None
        for u in raw_units:
            if len(u) <= max_characters:
                units.append(u)
            else:
                if sub_splitter is None:
                    sub_splitter = RecursiveChunkSplitter()
                for sub in sub_splitter.split_text(u, max_characters=max_characters, overlap_characters=0):
                    if sub.content.strip():
                        units.append(sub.content.strip())
        return units

    def split_text(
        self,
        text: str,
        max_characters: int = 1000,
        overlap_characters: int = 150,
        base_metadata: dict[str, Any] | None = None,
    ) -> list[ChunkDTO]:
        if not text or not text.strip():
            return []

        base_meta = dict(base_metadata or {})
        effective_max = max(32, max_characters)
        # Cap overlap to <= 35% of window to avoid redundant Qdrant indexing overhead
        max_allowed_overlap = max(0, min(overlap_characters, int(effective_max * 0.35)))
        units = self._segment_units(text, effective_max)
        if not units:
            return []

        chunks: list[ChunkDTO] = []
        seen_hashes: set[str] = set()
        start_idx = 0
        n_units = len(units)

        while start_idx < n_units:
            window_units: list[str] = []
            cur_len = 0
            end_idx = start_idx

            while end_idx < n_units:
                unit = units[end_idx]
                sep_len = 1 if window_units else 0
                if cur_len + sep_len + len(unit) <= effective_max or not window_units:
                    window_units.append(unit)
                    cur_len += sep_len + len(unit)
                    end_idx += 1
                else:
                    break

            chunk_text = " ".join(window_units).strip()
            if chunk_text:
                chash = hashlib.sha256(chunk_text.encode("utf-8")).hexdigest()
                if chash not in seen_hashes:
                    seen_hashes.add(chash)
                    metadata = {
                        **base_meta,
                        "chunk_index": len(chunks),
                        "sliding_window_boundary_aware": True,
                        "window_unit_count": len(window_units),
                    }
                    chunks.append(
                        ChunkDTO(
                            chunk_index=len(chunks),
                            content=chunk_text,
                            character_count=len(chunk_text),
                            token_count=estimate_token_count(chunk_text),
                            metadata_json=metadata,
                        )
                    )

            # Duplicate-tail prevention: stop immediately once the final unit is included
            if end_idx >= n_units:
                break

            # Advance start_idx while retaining up to max_allowed_overlap characters of trailing units
            if max_allowed_overlap <= 0:
                start_idx = end_idx
            else:
                ov_len = 0
                ov_start = end_idx
                while ov_start > start_idx + 1:
                    candidate_unit = units[ov_start - 1]
                    if ov_len + len(candidate_unit) + 1 <= max_allowed_overlap:
                        ov_len += len(candidate_unit) + 1
                        ov_start -= 1
                    else:
                        break
                # Always advance at least 1 unit to guarantee termination
                start_idx = max(start_idx + 1, ov_start)

        return chunks
