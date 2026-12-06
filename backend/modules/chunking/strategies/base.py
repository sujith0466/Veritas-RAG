"""Abstract base class for all document chunking splitters."""

from abc import ABC, abstractmethod
import math
import re
import threading
from typing import Any

from backend.modules.chunking.schemas.chunk import ChunkDTO, StrategyInfoDTO

_TOKENIZER_LOCK = threading.Lock()
_TOKENIZERS: dict[str, Any] = {}

_MODEL_TOKENIZER_MAP: dict[str, str] = {
    "all-MiniLM-L6-v2": "sentence-transformers/all-MiniLM-L6-v2",
    "BAAI/bge-small-en-v1.5": "BAAI/bge-small-en-v1.5",
    "BAAI/bge-base-en-v1.5": "BAAI/bge-base-en-v1.5",
    "BAAI/bge-large-en-v1.5": "BAAI/bge-large-en-v1.5",
}


def _get_hf_tokenizer(model_name: str) -> Any | None:
    """Lazily load cached local HuggingFace tokenizer without network calls."""
    resolved = _MODEL_TOKENIZER_MAP.get(model_name, model_name)
    if resolved in _TOKENIZERS:
        return _TOKENIZERS[resolved]
    with _TOKENIZER_LOCK:
        if resolved in _TOKENIZERS:
            return _TOKENIZERS[resolved]
        try:
            from transformers import AutoTokenizer

            tok = AutoTokenizer.from_pretrained(resolved, local_files_only=True)
            _TOKENIZERS[resolved] = tok
            return tok
        except Exception:
            _TOKENIZERS[resolved] = None
            return None


def count_model_tokens(text: str, model_name: str | None = None) -> int:
    """Count tokens using the cached HF tokenizer when available, else conservative subword estimate."""
    if not text:
        return 0
    if model_name:
        tok = _get_hf_tokenizer(model_name)
        if tok is not None:
            return len(tok.encode(text, add_special_tokens=False))
    # Conservative subword estimate (handles code/JSON/URLs better than len/4)
    return max(math.ceil(len(text) / 3.0), len(re.findall(r"\w+|[^\w\s]", text)))


def estimate_token_count(text: str, model_name: str | None = None) -> int:
    """Estimate token count (4-char heuristic by default, or model-specific when model_name given)."""
    if not text:
        return 0
    if model_name is not None:
        return count_model_tokens(text, model_name=model_name)
    return max(1, math.ceil(len(text) / 4.0))


def enforce_token_budget(
    chunks: list[ChunkDTO],
    max_tokens: int,
    *,
    overlap_tokens: int = 0,
    model_name: str | None = None,
    special_tokens_reserve: int = 2,
) -> list[ChunkDTO]:
    """Sub-split any chunk exceeding (max_tokens - special_tokens_reserve) while preserving metadata."""
    effective_budget = max(16, max_tokens - max(0, special_tokens_reserve))
    out: list[ChunkDTO] = []
    prev_content: str | None = None

    for chunk in chunks:
        tok_count = count_model_tokens(chunk.content, model_name=model_name)
        if tok_count <= effective_budget:
            if chunk.content != prev_content:
                out.append(
                    chunk.model_copy(
                        update={
                            "chunk_index": len(out),
                            "token_count": tok_count,
                        }
                    )
                )
                prev_content = chunk.content
            continue

        # Sub-split oversized chunk along line/word boundaries while preserving table header if present
        meta = dict(chunk.metadata_json or {})
        header_row = meta.get("header_row") if meta.get("has_table_headers") else None
        words = chunk.content.split(" ")
        step_words = max(1, int(len(words) * (effective_budget / max(1, tok_count)) * 0.85))
        overlap_words = max(0, min(step_words - 1, int(step_words * (overlap_tokens / max(1, effective_budget)))))
        idx = 0
        sub_idx = 0
        while idx < len(words):
            header_prefix = f"{header_row}\n" if (header_row and sub_idx > 0) else ""
            end = min(len(words), idx + step_words)
            candidate = (header_prefix + " ".join(words[idx:end])).strip()
            # Shrink if still over budget
            while end > idx + 1 and count_model_tokens(candidate, model_name=model_name) > effective_budget:
                end -= max(1, (end - idx) // 4)
                candidate = (header_prefix + " ".join(words[idx:end])).strip()
            if candidate and candidate != prev_content:
                sub_meta = {**meta, "token_budget_enforced": True, "max_tokens_budget": max_tokens}
                if model_name:
                    sub_meta["tokenizer_model"] = model_name
                out.append(
                    chunk.model_copy(
                        update={
                            "chunk_index": len(out),
                            "content": candidate,
                            "character_count": len(candidate),
                            "token_count": count_model_tokens(candidate, model_name=model_name),
                            "metadata_json": sub_meta,
                        }
                    )
                )
                prev_content = candidate
            if end >= len(words):
                break
            sub_idx += 1
            idx = max(idx + 1, end - overlap_words)

    return out


class BaseChunkSplitter(ABC):
    """Abstract interface for content-aware chunk splitters (`ADR-005`)."""

    @property
    @abstractmethod
    def strategy_info(self) -> StrategyInfoDTO:
        """Return canonical strategy metadata including display name and supported MIME types."""
        ...

    @abstractmethod
    def split_text(
        self,
        text: str,
        max_characters: int = 1000,
        overlap_characters: int = 200,
        base_metadata: dict[str, Any] | None = None,
    ) -> list[ChunkDTO]:
        """Split normalized text into structured ChunkDTO instances with sequence order and token gauges."""
        ...

    def supports_mime(self, mime_type: str) -> bool:
        """Check whether this splitter is designed to process the given MIME type."""
        info = self.strategy_info
        if "*" in info.supported_mime_types:
            return True
        return any(
            mime_type.lower().startswith(supported.lower())
            for supported in info.supported_mime_types
        )
