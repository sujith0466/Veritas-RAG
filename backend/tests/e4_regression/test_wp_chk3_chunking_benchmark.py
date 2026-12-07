"""WP-CHK-3: Reproducible Multi-Scale Chunking Benchmark & Evaluation Suite (42 docs, 150 queries)."""

from __future__ import annotations

import json
import math
import time
import tracemalloc
from typing import Any

from backend.modules.chunking.strategies.base import (
    count_model_tokens,
    enforce_token_budget,
    resolve_safe_token_budget,
)
from backend.modules.chunking.strategies.factory import SplitterStrategyFactory
from backend.modules.chunking.strategies.recursive import RecursiveChunkSplitter
from backend.modules.evaluation.schemas.evaluation_dto import GoldenExampleDTO
from backend.modules.evaluation.services.metric_calculator import MetricCalculator
from backend.modules.generation.services.citation_extractor import CitationExtractor


def _build_multiscale_corpus_and_queries() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Build 42 synthetic multi-scale documents across 7 categories and 150 evaluation queries."""
    docs: list[dict[str, Any]] = []
    queries: list[dict[str, Any]] = []

    # 1. Long Markdown with embedded tables (6 docs, 24 queries)
    for d in range(6):
        doc_id = f"ms-md-{d}"
        rows = "\n".join(
            f"| svc_{d}_{r} | tier_{r % 3} | quota_{100 + d * 10 + r} | region_eu_{r} |"
            for r in range(28)
        )
        intro = ("Veritas enterprise architecture enforces strict tenant isolation and auditability. " * 14).strip()
        tail_fact = f"Critical SLA target for cluster_md_{d} is 99.{90 + d}% uptime with failover_{d}_sec."
        text = (
            f"# Service Catalog {d}\n\n{intro}\n\n"
            f"## Quota Matrix {d}\n\n| Service | Tier | Quota | Region |\n| --- | --- | --- | --- |\n{rows}\n\n"
            f"## Reliability Appendix {d}\n\n{intro}\n\n{tail_fact}"
        )
        docs.append({"id": doc_id, "category": "markdown_table", "mime": "text/plain", "text": text})
        queries.append({"id": f"q-md-{d}-0", "query": f"What is quota_{100 + d * 10 + 22} for svc_{d}_22?", "doc_id": doc_id, "needle": f"quota_{100 + d * 10 + 22}", "category": "markdown_table"})
        queries.append({"id": f"q-md-{d}-1", "query": f"What is the SLA target for cluster_md_{d}?", "doc_id": doc_id, "needle": f"failover_{d}_sec", "category": "markdown_table"})
        queries.append({"id": f"q-md-{d}-2", "query": f"Which tier is assigned to svc_{d}_25?", "doc_id": doc_id, "needle": f"svc_{d}_25", "category": "markdown_table"})
        queries.append({"id": f"q-md-{d}-3", "query": f"What region hosts svc_{d}_27?", "doc_id": doc_id, "needle": f"svc_{d}_27", "category": "markdown_table"})

    # 2. Dense prose & long paragraphs (6 docs, 24 queries)
    for d in range(6):
        doc_id = f"ms-prose-{d}"
        filler = ("Distributed retrieval pipelines coordinate PostgreSQL persistence with Qdrant vector search. " * 22).strip()
        fact_a = f"Control directive alpha_prose_{d} mandates key rotation every {30 + d} days."
        fact_b = f"Control directive omega_prose_{d} enforces audit_retention_{180 + d}_days."
        text = f"{fact_a} {filler} {fact_b}\n\n{filler} Final clause verify_prose_{d}."
        docs.append({"id": doc_id, "category": "dense_prose", "mime": "text/plain", "text": text})
        for idx, (q_txt, needle) in enumerate([
            (f"What does alpha_prose_{d} mandate?", f"alpha_prose_{d}"),
            (f"How many days for audit_retention_{180 + d}_days?", f"omega_prose_{d}"),
            (f"What is the rotation cadence in {30 + d} days policy?", f"alpha_prose_{d}"),
            (f"Where is verify_prose_{d} specified?", f"verify_prose_{d}"),
        ]):
            queries.append({"id": f"q-prose-{d}-{idx}", "query": q_txt, "doc_id": doc_id, "needle": needle, "category": "dense_prose"})

    # 3. Large CSV tables (6 docs, 24 queries)
    for d in range(6):
        doc_id = f"ms-csv-{d}"
        csv_rows = "\n".join(
            f'{r},tenant_csv_{d}_{r},"Policy note for row {r} with threshold_{d}_{r}"'
            for r in range(32)
        )
        text = f"row_id,tenant_code,notes\n{csv_rows}"
        docs.append({"id": doc_id, "category": "csv_table", "mime": "text/csv", "text": text})
        for idx, r in enumerate([5, 18, 26, 31]):
            queries.append({
                "id": f"q-csv-{d}-{idx}",
                "query": f"What is threshold_{d}_{r} for tenant_csv_{d}_{r}?",
                "doc_id": doc_id,
                "needle": f"threshold_{d}_{r}",
                "category": "csv_table",
            })

    # 4. Nested JSON (6 docs, 24 queries) — token-dense!
    for d in range(6):
        doc_id = f"ms-json-{d}"
        payload = {
            f"service_{d}_{i}": {
                "endpoint": f"https://api.internal/v{d}/svc/{i}",
                "token_flag": f"json_secret_ref_{d}_{i}",
                "limits": {"rpm": 100 + i, "burst": 20 + i},
            }
            for i in range(18)
        }
        text = json.dumps(payload, separators=(",", ":"))
        docs.append({"id": doc_id, "category": "nested_json", "mime": "application/json", "text": text})
        for idx, item in enumerate([3, 9, 14, 17]):
            queries.append({
                "id": f"q-json-{d}-{idx}",
                "query": f"What is json_secret_ref_{d}_{item} endpoint?",
                "doc_id": doc_id,
                "needle": f"json_secret_ref_{d}_{item}",
                "category": "nested_json",
            })

    # 5. Multi-function Python/JS source code (6 docs, 24 queries)
    for d in range(6):
        doc_id = f"ms-code-{d}"
        funcs = "\n\n".join(
            f"def compute_metric_{d}_{f}(val: int) -> str:\n"
            f"    \"\"\"Compute code_token_{d}_{f} safely.\"\"\"\n"
            f"    base = val * {f + 2}\n"
            f"    return f'code_token_{d}_{f}:{{base}}'"
            for f in range(10)
        )
        docs.append({"id": doc_id, "category": "source_code", "mime": "text/x-python", "text": funcs})
        for idx, fn in enumerate([1, 4, 7, 9]):
            queries.append({
                "id": f"q-code-{d}-{idx}",
                "query": f"How does compute_metric_{d}_{fn} compute code_token_{d}_{fn}?",
                "doc_id": doc_id,
                "needle": f"code_token_{d}_{fn}",
                "category": "source_code",
            })

    # 6. Multi-section technical docs (6 docs, 18 queries)
    for d in range(6):
        doc_id = f"ms-multi-{d}"
        sec1 = f"# Architecture {d}\n\n" + ("Ingress gateway validates JWT and workspace role. " * 12) + f" Anchor sec1_tok_{d}."
        sec2 = f"## Retrieval Layer {d}\n\n" + ("Hybrid RRF merges dense Qdrant and sparse BM25 scores. " * 12) + f" Anchor sec2_tok_{d}."
        sec3 = f"## Grounding Layer {d}\n\n" + ("Citation extractor verifies every claim span. " * 12) + f" Anchor sec3_tok_{d}."
        docs.append({"id": doc_id, "category": "multi_section", "mime": "text/plain", "text": f"{sec1}\n\n{sec2}\n\n{sec3}"})
        for idx, tok in enumerate([f"sec1_tok_{d}", f"sec2_tok_{d}", f"sec3_tok_{d}"]):
            queries.append({"id": f"q-multi-{d}-{idx}", "query": f"Where is {tok} defined?", "doc_id": doc_id, "needle": tok, "category": "multi_section"})

    # 7. OCR-like noisy text without double-newlines (6 docs, 12 queries)
    for d in range(6):
        doc_id = f"ms-ocr-{d}"
        lines = [f"OCR PAGE {d} LINE {i} RECORD ocr_ref_{d}_{i} STATUS VERIFIED" for i in range(40)]
        docs.append({"id": doc_id, "category": "ocr_text", "mime": "text/plain", "text": "\n".join(lines)})
        queries.append({"id": f"q-ocr-{d}-0", "query": f"Find ocr_ref_{d}_12 status", "doc_id": doc_id, "needle": f"ocr_ref_{d}_12", "category": "ocr_text"})
        queries.append({"id": f"q-ocr-{d}-1", "query": f"Find ocr_ref_{d}_37 status", "doc_id": doc_id, "needle": f"ocr_ref_{d}_37", "category": "ocr_text"})

    assert len(docs) == 42
    assert len(queries) == 150
    return docs, queries


def _simulate_minilm_visible_text(text: str, model_name: str = "all-MiniLM-L6-v2", max_seq: int = 254) -> str:
    """Simulate MiniLM 256-token truncation: tokens past max_seq are silently dropped by SentenceTransformer."""
    from backend.modules.chunking.strategies.base import _get_hf_tokenizer

    tok = _get_hf_tokenizer(model_name)
    if tok is not None:
        ids = tok.encode(text, add_special_tokens=False)
        if len(ids) <= max_seq:
            return text
        return tok.decode(ids[:max_seq], skip_special_tokens=True)
    # Conservative fallback if HF cache unavailable
    words = text.split()
    return " ".join(words[:180])


def _score_chunks(query: str, indexed_chunks: list[dict[str, Any]], top_k: int = 5) -> list[dict[str, Any]]:
    q_terms = {t.lower() for t in query.replace("?", "").replace(":", " ").split() if len(t) >= 2}
    scored = []
    for ch in indexed_chunks:
        visible = ch["visible_text"].lower()
        hits = sum(1 for t in q_terms if t in visible)
        if hits == 0:
            continue
        score = hits / max(1, len(q_terms))
        scored.append((score, -len(ch["visible_text"]), ch))
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [item[2] for item in scored[:top_k]]


def _run_pipeline_eval(mode: str) -> dict[str, Any]:
    docs, queries = _build_multiscale_corpus_and_queries()
    factory = SplitterStrategyFactory()
    recursive = RecursiveChunkSplitter()
    budget = resolve_safe_token_budget("all-MiniLM-L6-v2", reranker_max_length=512)

    indexed: list[dict[str, Any]] = []
    latencies_ms: list[float] = []
    token_counts: list[int] = []
    over_budget_count = 0
    table_chunks_total = 0
    table_headers_retained = 0
    near_dups = 0
    total_chunks = 0

    tracemalloc.start()
    for doc in docs:
        t0 = time.perf_counter()
        if mode == "baseline":
            dtos = recursive.split_text(doc["text"], max_characters=1000, overlap_characters=200)
        else:
            splitter = factory.get_splitter(mime_type=doc["mime"], text=doc["text"])
            dtos = splitter.split_text(doc["text"], max_characters=1000, overlap_characters=200)
            dtos = enforce_token_budget(dtos, max_tokens=budget, overlap_tokens=int(budget * 0.15), model_name="all-MiniLM-L6-v2")
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        prev_words: set[str] | None = None
        for dto in dtos:
            total_chunks += 1
            toks = count_model_tokens(dto.content, model_name="all-MiniLM-L6-v2")
            token_counts.append(toks)
            if toks > 254:
                over_budget_count += 1
            if doc["category"] in ("markdown_table", "csv_table") and ("|" in dto.content or "," in dto.content):
                table_chunks_total += 1
                if dto.content.startswith("| Service |") or dto.content.startswith("row_id,tenant_code"):
                    table_headers_retained += 1
            words = set(dto.content.lower().split())
            if prev_words:
                union = len(words | prev_words)
                if union and (len(words & prev_words) / union) >= 0.92:
                    near_dups += 1
            prev_words = words

            indexed.append({
                "doc_id": doc["id"],
                "chunk_id": f"{doc['id']}:{dto.chunk_index}",
                "content": dto.content,
                "visible_text": _simulate_minilm_visible_text(dto.content),
                "section_path": dto.section_path,
            })

    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    calc = MetricCalculator()
    recalls: list[float] = []
    mrrs: list[float] = []
    ndcgs: list[float] = []
    needle_hits = 0
    citation_valid = 0

    for q in queries:
        top = _score_chunks(q["query"], indexed, top_k=5)
        ret_ids = [c["doc_id"] for c in top]
        exp_ids = [q["doc_id"]]
        recalls.append(calc.calculate_recall_at_k(exp_ids, ret_ids, 5))
        mrrs.append(calc.calculate_mrr(exp_ids, ret_ids))
        ndcgs.append(calc.calculate_ndcg_at_k(exp_ids, ret_ids, 5))
        if any(q["needle"].lower() in c["visible_text"].lower() and c["doc_id"] == q["doc_id"] for c in top):
            needle_hits += 1
        if top:
            cits = CitationExtractor().extract(
                "Answer based on retrieved evidence [1].",
                [{"document_id": top[0]["doc_id"], "content": top[0]["content"], "metadata": {"chunk_index": 0}}],
            )
            if cits and cits[0].citation_index == 1:
                citation_valid += 1

    sorted_lat = sorted(latencies_ms)
    sorted_tok = sorted(token_counts)
    return {
        "mode": mode,
        "total_chunks": total_chunks,
        "over_budget_pct": (over_budget_count / max(1, total_chunks)) * 100.0,
        "max_tokens": max(token_counts),
        "p95_tokens": sorted_tok[int(0.95 * (len(sorted_tok) - 1))],
        "p95_latency_ms": sorted_lat[int(0.95 * (len(sorted_lat) - 1))],
        "peak_kb": peak_bytes / 1024.0,
        "table_header_retention_pct": (table_headers_retained / max(1, table_chunks_total)) * 100.0,
        "near_dup_pct": (near_dups / max(1, total_chunks)) * 100.0,
        "recall_at_5": sum(recalls) / len(recalls),
        "mrr": sum(mrrs) / len(mrrs),
        "ndcg_at_5": sum(ndcgs) / len(ndcgs),
        "needle_hit_rate": needle_hits / len(queries),
        "citation_integrity": citation_valid / len(queries),
    }


def test_wp_chk3_multiscale_benchmark_candidate_beats_baseline():
    baseline = _run_pipeline_eval("baseline")
    candidate = _run_pipeline_eval("candidate")
    print("\nWP-CHK-3 BENCHMARK BASELINE:", json.dumps(baseline, indent=2))
    print("\nWP-CHK-3 BENCHMARK CANDIDATE:", json.dumps(candidate, indent=2))

    assert candidate["over_budget_pct"] == 0.0
    assert baseline["over_budget_pct"] > 0.0  # Confirms baseline actually suffered truncation!
    assert candidate["p95_latency_ms"] <= 50.0
    assert candidate["near_dup_pct"] < 5.0
    assert candidate["table_header_retention_pct"] >= 95.0
    assert candidate["needle_hit_rate"] >= baseline["needle_hit_rate"]
    assert candidate["mrr"] >= baseline["mrr"]
    assert candidate["citation_integrity"] == 1.0
