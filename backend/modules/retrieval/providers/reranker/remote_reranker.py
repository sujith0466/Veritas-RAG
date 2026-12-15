"""Remote HTTP Reranker Provider (`RemoteHTTPRerankerProvider`).

Offloads heavy Cross-Encoder inference (`BAAI/bge-reranker-large`) from API
worker processes to a dedicated inference service (`SCALE-001`).
"""

from __future__ import annotations

import httpx
from structlog import get_logger

from backend.modules.retrieval.providers.reranker.base import BaseRerankerProvider
from backend.modules.retrieval.schemas.errors import RerankerTimeoutError
from backend.modules.retrieval.schemas.retrieval_dto import RankedEvidenceDTO

logger = get_logger(__name__)


class RemoteHTTPRerankerProvider(BaseRerankerProvider):
    """HTTP client wrapper for a dedicated external/sidecar reranker service."""

    def __init__(
        self,
        service_url: str,
        model_name: str = "BAAI/bge-reranker-large",
        timeout_seconds: float = 10.0,
    ) -> None:
        self.service_url = service_url.rstrip("/")
        self.model_name = model_name
        self.timeout_seconds = float(timeout_seconds)

    async def rerank(
        self,
        query: str,
        candidates: list[RankedEvidenceDTO],
        top_k: int = 10,
    ) -> list[RankedEvidenceDTO]:
        if not candidates:
            return []

        payload = {
            "model": self.model_name,
            "query": query,
            "documents": [c.content or "" for c in candidates],
            "top_n": min(top_k, len(candidates)),
        }
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                resp = await client.post(self.service_url, json=payload)
                resp.raise_for_status()
                data = resp.json()
        except httpx.TimeoutException as exc:
            raise RerankerTimeoutError(
                f"Remote reranker timed out after {self.timeout_seconds}s"
            ) from exc
        except Exception as exc:
            raise RerankerTimeoutError(f"Remote reranker request failed: {exc}") from exc

        results = data.get("results") or data.get("scores") or []
        scored: list[RankedEvidenceDTO] = []

        if results and isinstance(results[0], dict):
            for rank_idx, item in enumerate(results, start=1):
                idx = int(item["index"])
                if 0 <= idx < len(candidates):
                    cand = candidates[idx].model_copy(
                        update={
                            "raw_rerank_score": float(item["relevance_score"]),
                            "final_rank": rank_idx,
                        }
                    )
                    scored.append(cand)
        elif len(results) == len(candidates):
            for cand, score in zip(candidates, results):
                scored.append(
                    cand.model_copy(update={"raw_rerank_score": float(score)})
                )
            scored.sort(key=lambda c: c.raw_rerank_score or 0.0, reverse=True)
            scored = [
                cand.model_copy(update={"final_rank": rank_idx})
                for rank_idx, cand in enumerate(scored[:top_k], start=1)
            ]
        else:
            raise RerankerTimeoutError("Unexpected remote reranker response schema")

        return scored[:top_k]
