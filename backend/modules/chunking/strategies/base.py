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


_MODEL_CONTEXT_LIMITS: dict[str, int] = {
    "all-minilm-l6-v2": 256,
    "sentence-transformers/all-minilm-l6-v2": 256,
    "baai/bge-small-en-v1.5": 512,
    "baai/bge-base-en-v1.5": 512,
    "baai/bge-large-en-v1.5": 512,
    "embed-multilingual-v3.0": 512,
    "embed-english-v3.0": 512,
    "embed-multilingual-light-v3.0": 512,
    "text-embedding-3-large": 8191,
    "text-embedding-3-small": 8191,
    "text-embedding-ada-002": 8191,
}


def resolve_model_context_limit(model_name: str | None) -> int:
    """Return conservative token context limit for an embedding model (fail-closed to 256)."""
    if not model_name:
        return 256
    norm = model_name.strip().lower()
    if norm in _MODEL_CONTEXT_LIMITS:
        return _MODEL_CONTEXT_LIMITS[norm]
    if "minilm" in norm:
        return 256
    if "bge-" in norm or "embed-" in norm:
        return 512
    if "text-embedding-3" in norm or "ada-002" in norm:
        return 8191
    return 256


def resolve_safe_token_budget(
    model_name: str | None = None,
    *,
    reranker_max_length: int = 512,
    special_tokens_reserve: int = 2,
    explicit_max_tokens: int | None = None,
) -> int:
    """Compute safe per-chunk token budget honoring both embedding model and reranker limits."""
    model_limit = resolve_model_context_limit(model_name)
    reranker_chunk_cap = max(64, reranker_max_length - 64)
    hard_ceiling = max(32, min(model_limit - max(0, special_tokens_reserve), reranker_chunk_cap))
    if explicit_max_tokens is not None and explicit_max_tokens > 0:
        return min(explicit_max_tokens, hard_ceiling)
    default_target = 220 if model_limit <= 256 else 420
    return min(default_target, hard_ceiling)


def _split_oversized_text_structurally(text: str, effective_budget: int, model_name: str | None) -> list[str]:
    """Split oversized text along paragraph -> newline -> sentence -> word -> char boundaries."""
    separators = ["\n\n", "\n", ". ", " "]

    def _split_rec(segment: str, sep_idx: int) -> list[str]:
        if count_model_tokens(segment, model_name=model_name) <= effective_budget:
            return [segment]
        if sep_idx >= len(separators):
            # Last-resort deterministic character slice for token-dense unbroken strings (URLs/minified JSON)
            toks = max(1, count_model_tokens(segment, model_name=model_name))
            step_chars = max(16, int(len(segment) * (effective_budget / toks) * 0.8))
            pieces: list[str] = []
            pos = 0
            while pos < len(segment):
                end = min(len(segment), pos + step_chars)
                while end > pos + 1 and count_model_tokens(segment[pos:end], model_name=model_name) > effective_budget:
                    end -= max(1, (end - pos) // 4)
                if end <= pos:
                    end = pos + 1
                part = segment[pos:end].strip()
                if part:
                    pieces.append(part)
                pos = end
            return pieces

        sep = separators[sep_idx]
        raw_parts = segment.split(sep)
        if len(raw_parts) <= 1:
            return _split_rec(segment, sep_idx + 1)

        out_parts: list[str] = []
        current = ""
        for idx, raw_part in enumerate(raw_parts):
            piece = f"{raw_part}." if (sep == ". " and idx < len(raw_parts) - 1 and not raw_part.endswith(".")) else raw_part
            if not piece and sep != " ":
                continue
            candidate = piece if not current else f"{current}{sep if sep != '. ' else ' '}{piece}"
            if count_model_tokens(candidate, model_name=model_name) <= effective_budget:
                current = candidate
            else:
                if current:
                    out_parts.append(current)
                    current = ""
                if count_model_tokens(piece, model_name=model_name) <= effective_budget:
                    current = piece
                else:
                    out_parts.extend(_split_rec(piece, sep_idx + 1))
        if current:
            out_parts.append(current)
        return out_parts

    return [p.strip() for p in _split_rec(text, 0) if p.strip()]


def enforce_token_budget(
    chunks: list[ChunkDTO],
    max_tokens: int,
    *,
    overlap_tokens: int = 0,
    model_name: str | None = None,
    special_tokens_reserve: int = 2,
) -> list[ChunkDTO]:
    """Sub-split any chunk exceeding (max_tokens - special_tokens_reserve) while preserving metadata."""
    effective_budget = max(1, max_tokens - max(0, special_tokens_reserve))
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

        meta = dict(chunk.metadata_json or {})
        header_row = meta.get("header_row") if meta.get("has_table_headers") else None
        divider_row = meta.get("divider_row") if meta.get("has_table_headers") else None
        header_prefix = ""
        body_text = chunk.content
        if header_row:
            if divider_row and chunk.content.startswith(f"{header_row}\n{divider_row}\n"):
                header_prefix = f"{header_row}\n{divider_row}\n"
                body_text = chunk.content[len(header_prefix) :]
            elif chunk.content.startswith(f"{header_row}\n"):
                header_prefix = f"{header_row}\n"
                body_text = chunk.content[len(header_prefix) :]
            else:
                header_prefix = f"{header_row}\n{divider_row}\n" if divider_row else f"{header_row}\n"

        header_tokens = count_model_tokens(header_prefix, model_name=model_name) if header_prefix else 0
        min_body_reserve = min(32, max(1, effective_budget // 4))
        oversized_header_fallback = False
        if header_prefix and header_tokens > effective_budget - min_body_reserve:
            # Wide table header cannot fit with body headroom; split full table safely without discarding columns
            oversized_header_fallback = True
            header_prefix = ""
            sub_bodies = _split_oversized_text_structurally(chunk.content, effective_budget, model_name)
        else:
            body_budget = max(1, effective_budget - header_tokens)
            sub_bodies = _split_oversized_text_structurally(body_text, body_budget, model_name)

        # Optionally prepend tail overlap from previous sub-body when overlap_tokens > 0 and no table header
        for sub_idx, body in enumerate(sub_bodies):
            if header_prefix:
                candidate = f"{header_prefix}{body}".strip()
                if count_model_tokens(candidate, model_name=model_name) > effective_budget:
                    # Boundary token merge pushed candidate slightly over budget; drop header on overflow or re-split
                    if count_model_tokens(body, model_name=model_name) <= effective_budget:
                        candidate = body.strip()
                        oversized_header_fallback = True
                    else:
                        for piece in _split_oversized_text_structurally(candidate, effective_budget, model_name):
                            if piece and piece != prev_content:
                                piece_meta = {
                                    **meta,
                                    "token_budget_enforced": True,
                                    "max_tokens_budget": max_tokens,
                                    "has_table_headers": False,
                                    "table_header_fallback": True,
                                    "table_header_oversized": True,
                                    "original_header_row": header_row,
                                }
                                if model_name:
                                    piece_meta["tokenizer_model"] = model_name
                                out.append(
                                    chunk.model_copy(
                                        update={
                                            "chunk_index": len(out),
                                            "content": piece,
                                            "character_count": len(piece),
                                            "token_count": count_model_tokens(piece, model_name=model_name),
                                            "metadata_json": piece_meta,
                                        }
                                    )
                                )
                                prev_content = piece
                        continue
            elif overlap_tokens > 0 and sub_idx > 0:
                prev_words = sub_bodies[sub_idx - 1].split()
                tail_words = prev_words[-max(1, min(len(prev_words), overlap_tokens // 2)) :] if prev_words else []
                with_ov = (" ".join(tail_words) + " " + body).strip() if tail_words else body
                candidate = with_ov if count_model_tokens(with_ov, model_name=model_name) <= effective_budget else body
            else:
                candidate = body.strip()

            if candidate and candidate != prev_content:
                sub_meta = {**meta, "token_budget_enforced": True, "max_tokens_budget": max_tokens}
                if oversized_header_fallback:
                    sub_meta["has_table_headers"] = False
                    sub_meta["table_header_fallback"] = True
                    sub_meta["table_header_oversized"] = True
                    if header_row:
                        sub_meta["original_header_row"] = header_row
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

    return out


def build_hierarchical_chunks(
    parent_dtos: list[ChunkDTO],
    child_max_tokens: int,
    child_overlap_tokens: int = 0,
    model_name: str | None = None,
    parent_max_tokens: int = 750,
    special_tokens_reserve: int = 2,
) -> list[ChunkDTO]:
    """Convert flat/structural chunks into a 2-tier parent-child hierarchy.

    Parent chunks (`chunk_role="parent"`, `is_indexable=False`) group adjacent blocks up to
    `parent_max_tokens` for rich LLM context. Child chunks (`chunk_role="child"`,
    `is_indexable=True`) enforce `child_max_tokens` for precise vector retrieval and
    reference their parent via `parent_temp_id`.
    """
    if not parent_dtos:
        return []

    effective_parent_cap = max(child_max_tokens * 2, parent_max_tokens)
    grouped_parents: list[ChunkDTO] = []
    for dto in parent_dtos:
        cleaned = dto.content.strip()
        if not cleaned:
            continue
        dto_toks = count_model_tokens(cleaned, model_name=model_name)
        if (
            grouped_parents
            and grouped_parents[-1].section_path == dto.section_path
            and not (dto.metadata_json or {}).get("has_table_headers")
            and not (grouped_parents[-1].metadata_json or {}).get("has_table_headers")
            and count_model_tokens(grouped_parents[-1].content, model_name=model_name) + dto_toks + 2
            <= effective_parent_cap
        ):
            prev = grouped_parents[-1]
            combined = f"{prev.content}\n\n{cleaned}"
            merged_pages = sorted(set((prev.page_numbers or []) + (dto.page_numbers or [])))
            grouped_parents[-1] = prev.model_copy(
                update={
                    "content": combined,
                    "character_count": len(combined),
                    "token_count": count_model_tokens(combined, model_name=model_name),
                    "page_numbers": merged_pages,
                }
            )
        else:
            grouped_parents.append(
                dto.model_copy(
                    update={
                        "content": cleaned,
                        "character_count": len(cleaned),
                        "token_count": dto_toks,
                    }
                )
            )

    hierarchical_out: list[ChunkDTO] = []
    for p_idx, p_dto in enumerate(grouped_parents):
        parent_temp_id = f"parent_{p_idx}"
        p_meta = dict(p_dto.metadata_json or {})
        p_meta["chunk_role"] = "parent"
        p_meta["is_indexable"] = False
        parent_entry = p_dto.model_copy(
            update={
                "chunk_index": len(hierarchical_out),
                "chunk_role": "parent",
                "is_indexable": False,
                "temp_id": parent_temp_id,
                "parent_temp_id": None,
                "metadata_json": p_meta,
            }
        )
        hierarchical_out.append(parent_entry)

        child_dtos = enforce_token_budget(
            [p_dto],
            max_tokens=child_max_tokens,
            overlap_tokens=child_overlap_tokens,
            model_name=model_name,
            special_tokens_reserve=special_tokens_reserve,
        )
        for c_dto in child_dtos:
            c_meta = dict(c_dto.metadata_json or {})
            c_meta["chunk_role"] = "child"
            c_meta["is_indexable"] = True
            hierarchical_out.append(
                c_dto.model_copy(
                    update={
                        "chunk_index": len(hierarchical_out),
                        "chunk_role": "child",
                        "is_indexable": True,
                        "temp_id": None,
                        "parent_temp_id": parent_temp_id,
                        "metadata_json": c_meta,
                    }
                )
            )

    return hierarchical_out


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
