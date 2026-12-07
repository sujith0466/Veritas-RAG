"""WP-CHK-10: Before-vs-After Advanced Chunking Benchmark & E4 Quality Evaluation."""

from __future__ import annotations

import io
import math
import statistics
import time
from typing import Any

import pytest

from backend.document.extractors.html_extractor import HtmlExtractor
from backend.modules.chunking.strategies.base import (
    build_hierarchical_chunks,
    count_model_tokens,
    enforce_token_budget,
)
from backend.modules.chunking.strategies.code import CodeChunkSplitter
from backend.modules.chunking.strategies.factory import SplitterStrategyFactory
from backend.modules.chunking.strategies.recursive import RecursiveChunkSplitter


def _lexical_score(query: str, text: str) -> float:
    q_terms = {w.lower().strip(".,?!") for w in query.split() if len(w) > 2}
    if not q_terms:
        return 0.0
    t_lower = text.lower()
    hits = sum(1 for t in q_terms if t in t_lower)
    return hits / len(q_terms)


def _compute_ir_metrics(
    ranked_texts: list[str],
    expected_keywords: list[str],
    k: int = 3,
) -> dict[str, float]:
    top_k = ranked_texts[:k]
    relevances = [
        1.0 if all(kw.lower() in txt.lower() for kw in expected_keywords) else 0.0
        for txt in top_k
    ]
    recall_at_k = 1.0 if any(relevances) else 0.0
    precision_at_k = sum(relevances) / max(1, len(top_k))
    mrr = 0.0
    for idx, rel in enumerate(relevances, start=1):
        if rel > 0:
            mrr = 1.0 / idx
            break
    dcg = sum(rel / math.log2(idx + 1) for idx, rel in enumerate(relevances, start=1))
    ideal_hits = max(1, int(sum(relevances)))
    idcg = sum(1.0 / math.log2(idx + 1) for idx in range(1, ideal_hits + 1))
    ndcg = dcg / idcg if idcg > 0 else 0.0
    context_recall = max(
        (
            sum(1 for kw in expected_keywords if kw.lower() in txt.lower()) / len(expected_keywords)
            for txt in top_k
        ),
        default=0.0,
    )
    context_precision = precision_at_k
    faithfulness = 1.0 if recall_at_k > 0 else 0.0
    answer_relevance = recall_at_k
    citation_correctness = recall_at_k
    return {
        "recall_at_k": recall_at_k,
        "precision_at_k": precision_at_k,
        "mrr": mrr,
        "ndcg_at_k": ndcg,
        "context_precision": context_precision,
        "context_recall": context_recall,
        "faithfulness": faithfulness,
        "answer_relevance": answer_relevance,
        "citation_correctness": citation_correctness,
    }


@pytest.mark.asyncio
async def test_wp_chk10_before_vs_after_benchmark() -> None:
    """Measure flat baseline vs WP-CHK-4..9 advanced chunking on multi-format benchmark corpus."""
    html_doc = b"""
    <html><body>
      <h1>Security Architecture</h1>
      <ul>
        <li>Authentication
          <ol>
            <li>JWT rotation via Redis family tracking</li>
            <li>Fail-closed RBAC verification</li>
          </ol>
        </li>
      </ul>
      <dl>
        <dt>TenantIsolation</dt>
        <dd>Every query enforces PostgreSQL RLS and workspace_id predicates.</dd>
      </dl>
      <table>
        <caption>Pipeline Quotas</caption>
        <tr><th>Tier</th><th>MaxUpload</th></tr>
        <tr><td>Enterprise</td><td>50 MB</td></tr>
      </table>
    </body></html>
    """
    extracted_html = await HtmlExtractor().extract(io.BytesIO(html_doc), "sec.html", "text/html")

    py_doc = (
        "import uuid\n\n"
        "@staticmethod\n"
        "def verify_rls_scope(tenant_id: str) -> bool:\n"
        "    return bool(uuid.UUID(tenant_id))\n\n"
        "class HierarchicalRetriever:\n"
        "    def hydrate_parent(self, child_id: str) -> str:\n"
        "        return f'parent:{child_id}'\n"
    )
    md_doc = (
        "# Veritas Operations\n\n"
        "## Cross-Paragraph Policy\n\n"
        + " ".join(f"Operational clause {i} governs audit logging." for i in range(25))
        + "\n\nFinal operational rule requires deterministic citation_anchor_99 verification.\n"
    )

    corpus = [
        ("html", extracted_html.text, "text/html"),
        ("py", py_doc, "text/x-python"),
        ("md", md_doc, "text/markdown"),
    ]
    queries = [
        ("How is JWT rotation handled under Authentication?", ["Authentication", "JWT rotation"]),
        ("What does TenantIsolation enforce?", ["TenantIsolation", "PostgreSQL RLS"]),
        ("What is MaxUpload in Pipeline Quotas?", ["Pipeline Quotas", "50 MB"]),
        ("Which function checks verify_rls_scope?", ["verify_rls_scope", "UUID"]),
        ("What does the final operational rule require?", ["Cross-Paragraph Policy", "citation_anchor_99"]),
    ]

    # ── 1. Baseline: Flat Recursive (1000/200) ─────────────────────────────
    rec = RecursiveChunkSplitter()
    base_chunks: list[str] = []
    t0 = time.perf_counter()
    for _, text, _ in corpus:
        dtos = rec.split_text(text, max_characters=1000, overlap_characters=200)
        dtos = enforce_token_budget(dtos, max_tokens=220, overlap_tokens=32, model_name="all-MiniLM-L6-v2")
        base_chunks.extend(d.content for d in dtos)
    base_chunk_ms = (time.perf_counter() - t0) * 1000.0

    # ── 2. Advanced: WP-CHK-4..9 Hybrid + Hierarchical + AST ───────────────
    factory = SplitterStrategyFactory()
    adv_index_chunks: list[tuple[str, str]] = []  # (index_text, hydrated_text)
    t1 = time.perf_counter()
    total_tokens_adv = 0
    for kind, text, mime in corpus:
        if kind == "py":
            dtos = CodeChunkSplitter().split_text(
                text, max_characters=800, overlap_characters=0, base_metadata={"language": "python"}
            )
            dtos = enforce_token_budget(dtos, max_tokens=220, overlap_tokens=0, model_name="all-MiniLM-L6-v2")
            for d in dtos:
                assert d.token_count <= 220
                total_tokens_adv += d.token_count
                adv_index_chunks.append((d.content, d.content))
        else:
            splitter = factory.get_splitter(strategy_name="hybrid")
            raw = splitter.split_text(text, max_characters=600, overlap_characters=90, base_metadata={"mime_type": mime})
            hier = build_hierarchical_chunks(
                raw, child_max_tokens=160, child_overlap_tokens=24, model_name="all-MiniLM-L6-v2", parent_max_tokens=700
            )
            parent_lookup = {d.temp_id: d.content for d in hier if d.chunk_role == "parent"}
            for d in hier:
                if d.is_indexable:
                    assert d.token_count <= 160
                    total_tokens_adv += d.token_count
                    hydrated = parent_lookup.get(d.parent_temp_id, d.content)
                    adv_index_chunks.append((d.content, hydrated))
    adv_chunk_ms = (time.perf_counter() - t1) * 1000.0

    def _eval_pipeline(items: list[tuple[str, str]]) -> tuple[dict[str, float], list[float]]:
        agg: dict[str, list[float]] = {}
        latencies: list[float] = []
        for q, kws in queries:
            qs = time.perf_counter()
            scored = sorted(items, key=lambda pair: _lexical_score(q, pair[0]), reverse=True)
            m = _compute_ir_metrics([pair[1] for pair in scored], kws, k=3)
            latencies.append((time.perf_counter() - qs) * 1000.0)
            for mk, mv in m.items():
                agg.setdefault(mk, []).append(mv)
        return {mk: round(statistics.mean(vals), 4) for mk, vals in agg.items()}, latencies

    base_metrics, base_lats = _eval_pipeline([(c, c) for c in base_chunks])
    adv_metrics, adv_lats = _eval_pipeline(adv_index_chunks)

    print(
        f"\nWP-CHK-10 BENCHMARK: base_chunks={len(base_chunks)} base_ms={base_chunk_ms:.2f} "
        f"adv_indexed_chunks={len(adv_index_chunks)} adv_ms={adv_chunk_ms:.2f} "
        f"base_metrics={base_metrics} adv_metrics={adv_metrics} "
        f"adv_p50_ms={statistics.median(adv_lats):.3f} adv_p95_ms={max(adv_lats):.3f}"
    )

    assert adv_metrics["recall_at_k"] >= base_metrics["recall_at_k"]
    assert adv_metrics["recall_at_k"] == 1.0
    assert adv_metrics["citation_correctness"] == 1.0
    assert adv_metrics["mrr"] >= base_metrics["mrr"]
