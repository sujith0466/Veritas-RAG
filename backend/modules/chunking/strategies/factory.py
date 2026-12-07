"""Splitter Strategy Factory (`SplitterStrategyFactory`).

Dynamically registers all 7 strategies (`recursive`, `markdown`, `sentence`, `paragraph`,
`table`, `code`, `semantic`), resolves appropriate splitters by name or MIME type, and
exports strategy metadata descriptions (`ADR-005`).
"""

from typing import Any
import os
import re

from backend.modules.chunking.schemas.chunk import StrategyDiscoveryDTO, StrategyInfoDTO
from backend.modules.chunking.schemas.errors import ChunkStrategyNotFound

from .base import BaseChunkSplitter
from .code import CodeChunkSplitter
from .fixed_size import FixedSizeChunkSplitterPlaceholder
from .markdown import MarkdownChunkSplitter
from .paragraph import ParagraphChunkSplitter
from .recursive import RecursiveChunkSplitter
from .semantic import SemanticChunkSplitter, _resolve_cached_local_embed_fn
from .sentence import SentenceChunkSplitter
from .sliding_window import SlidingWindowChunkSplitter
from .table import TableChunkSplitter


_MD_HEADING_RE = re.compile(r"^#{1,6}\s+\S", re.MULTILINE)
_CODE_DEF_RE = re.compile(r"^\s*(?:def |async def |class |function |export (?:class|function)|SELECT .+ FROM )", re.MULTILINE)


def detect_adaptive_strategy(text: str) -> str:
    """Deterministically infer best strategy from structural markers when MIME is generic."""
    if not text or not text.strip():
        return "recursive"
    stripped = text.strip()
    # 1. ATX Markdown headings (outside fenced code blocks)
    non_fence_lines: list[str] = []
    in_fence = False
    for line in stripped.splitlines():
        ls = line.lstrip()
        if ls.startswith("```") or ls.startswith("~~~"):
            in_fence = not in_fence
            continue
        if not in_fence:
            non_fence_lines.append(line)
    non_fence_text = "\n".join(non_fence_lines)
    if len(_MD_HEADING_RE.findall(non_fence_text)) >= 2:
        return "markdown"

    # 2. Pure Markdown table or uniform CSV/TSV block
    lines = [ln.strip() for ln in stripped.splitlines() if ln.strip()]
    if len(lines) >= 3 and lines[0].startswith("|") and "|" in lines[1] and "-" in lines[1]:
        pipe_lines = sum(1 for ln in lines[:10] if ln.startswith("|"))
        if pipe_lines >= min(len(lines), 3) and pipe_lines / min(len(lines), 10) >= 0.7:
            return "table"
    if len(lines) >= 3 and all(len(ln) < 220 for ln in lines[:10]):
        for delim in (",", "\t"):
            counts = [ln.count(delim) for ln in lines[:6]]
            if counts[0] >= 2 and all(c == counts[0] for c in counts):
                return "table"

    # 3. Source code or structured JSON
    if len(_CODE_DEF_RE.findall(stripped)) >= 2:
        return "code"
    if (stripped.startswith("{") or stripped.startswith("[")) and stripped.count('":') >= 3:
        return "code"

    return "recursive"


class HybridAdaptiveChunkSplitter(BaseChunkSplitter):
    """Deterministic hybrid orchestrator combining structure, AST, semantic, and recursive rules."""

    def __init__(self, strategies: dict[str, BaseChunkSplitter]) -> None:
        self._strategies = strategies

    @property
    def strategy_info(self) -> StrategyInfoDTO:
        return StrategyInfoDTO(
            id="hybrid",
            display_name="Adaptive Hybrid",
            description="Deterministically routes documents by MIME, structural markers, AST code boundaries, and local semantic shifts.",
            status="supported",
            requires=[],
            supported_mime_types=["*"],
            default_max_characters=1000,
            default_overlap_characters=150,
        )

    def split_text(
        self,
        text: str,
        max_characters: int = 1000,
        overlap_characters: int = 150,
        base_metadata: dict[str, Any] | None = None,
    ) -> list[Any]:
        if not text or not text.strip():
            return []
        base_meta = dict(base_metadata or {})
        inferred = detect_adaptive_strategy(text)
        if inferred in {"markdown", "table", "code"}:
            chosen_key = inferred
        elif _resolve_cached_local_embed_fn() is not None:
            chosen_key = "semantic"
        elif overlap_characters > 0 and len(text) > max_characters:
            chosen_key = "sliding_window"
        else:
            chosen_key = "recursive"

        base_meta["hybrid_selected_strategy"] = chosen_key
        return self._strategies[chosen_key].split_text(
            text,
            max_characters=max_characters,
            overlap_characters=overlap_characters,
            base_metadata=base_meta,
        )


class SplitterStrategyFactory:
    """Registry and factory resolving optimal chunking strategies."""

    def __init__(self) -> None:
        self._strategies: dict[str, BaseChunkSplitter] = {
            "recursive": RecursiveChunkSplitter(),
            "markdown": MarkdownChunkSplitter(),
            "sentence": SentenceChunkSplitter(),
            "paragraph": ParagraphChunkSplitter(),
            "table": TableChunkSplitter(),
            "code": CodeChunkSplitter(),
            "semantic": SemanticChunkSplitter(),
            "fixed_size": FixedSizeChunkSplitterPlaceholder(),
            "sliding_window": SlidingWindowChunkSplitter(),
        }
        self._strategies["hybrid"] = HybridAdaptiveChunkSplitter(self._strategies)

    def get_splitter(
        self,
        strategy_name: str | None = None,
        mime_type: str | None = None,
        text: str | None = None,
    ) -> BaseChunkSplitter:
        """Resolve splitter by explicit strategy name, MIME type, or deterministic structural markers."""
        if strategy_name:
            normalized = strategy_name.lower().strip()
            if normalized in self._strategies:
                return self._strategies[normalized]

            supported = [s.strategy_info.id for s in self._strategies.values() if s.strategy_info.status == "supported"]
            raise ChunkStrategyNotFound(
                message=f"Chunk strategy '{strategy_name}' is not available in RAGuard AI v1.0.",
                detail={
                    "requested": strategy_name,
                    "supported": supported,
                },
            )

        if mime_type:
            mime_lower = mime_type.lower().strip()
            # 1. Check exact table/csv matches
            if mime_lower in {
                "text/csv",
                "application/csv",
                "text/tab-separated-values",
            }:
                return self._strategies["table"]
            # 2. Check markdown
            if "markdown" in mime_lower:
                return self._strategies["markdown"]
            # 3. Check code (Python, JS, TS, JSON, Go, SQL)
            if any(
                c in mime_lower
                for c in ("python", "javascript", "typescript", "json", "go", "sql")
            ):
                return self._strategies["code"]

        if os.getenv("ENABLE_HYBRID_CHUNKING", "false").lower() == "true":
            return self._strategies["hybrid"]

        if text:
            inferred = detect_adaptive_strategy(text)
            if inferred in self._strategies:
                return self._strategies[inferred]

        # Default fallback is recursive character splitting
        return self._strategies["recursive"]

    def list_strategies(self) -> StrategyDiscoveryDTO:
        """Return canonical metadata grouped by status."""
        supported = []
        experimental = []
        disabled = []

        for splitter in self._strategies.values():
            info = splitter.strategy_info
            if info.status == "supported":
                supported.append(info)
            elif info.status == "experimental":
                experimental.append(info)
            else:
                disabled.append(info)

        return StrategyDiscoveryDTO(
            supported=supported,
            experimental=experimental,
            disabled=disabled,
        )
