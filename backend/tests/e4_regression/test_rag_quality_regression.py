"""Enterprise-4 Tier-1 Deterministic RAG Quality Regression Suite.

Runs 100% offline with zero external API keys, zero DB mutations, and <5s runtime.
"""

import json
from pathlib import Path
import re

import pytest

from backend.modules.evaluation.services.batch_evaluator import BatchEvaluator
from backend.modules.evaluation.services.metric_calculator import MetricCalculator
from backend.modules.evaluation.services.regression_comparator import RegressionComparator
from backend.modules.generation.services.citation_extractor import CitationExtractor
from backend.modules.generation.services.prompt_guard import PromptGuard

ROOT_DIR = Path(__file__).resolve().parents[3]
GOLDEN_QA_PATH = ROOT_DIR / "datasets" / "golden_qa" / "core_regression.jsonl"
GOLDEN_CORPUS_PATH = ROOT_DIR / "datasets" / "golden_qa" / "core_corpus.json"


def _load_jsonl(path: Path) -> list[dict]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


_STOPWORDS = frozenset(
    {
        "is", "in", "to", "of", "on", "or", "and", "the", "for", "are",
        "what", "how", "when", "which", "can", "does", "with", "from",
        "that", "this", "under", "used", "into", "may", "not", "all",
    }
)


def _tokenize(text: str) -> set[str]:
    return {
        tok for tok in re.findall(r"[a-z0-9]{2,}", text.lower())
        if tok not in _STOPWORDS
    }


def _deterministic_retrieve(
    query: str, tenant_id: str, corpus: list[dict], top_k: int = 3
) -> list[dict]:
    """Deterministic tenant-isolated lexical retriever for Tier-1 CI regression."""
    q_tokens = _tokenize(query)
    scored: list[tuple[float, dict]] = []
    for doc in corpus:
        if doc["tenant_id"] != tenant_id:
            continue
        doc_tokens = _tokenize(f"{doc['title']} {doc['content']}")
        overlap = len(q_tokens.intersection(doc_tokens))
        if overlap == 0:
            continue
        score = overlap / max(1, len(q_tokens))
        if score >= 0.22:
            scored.append((score, doc))
    scored.sort(key=lambda pair: (-pair[0], pair[1]["document_id"]))
    return [doc for _, doc in scored[:top_k]]


class TestMetricCalculatorAndBatchEvaluator:
    def test_rank_aware_metrics_distinguish_ordering(self):
        calc = MetricCalculator()
        expected = ["doc-1"]
        rank1 = ["doc-1", "doc-2", "doc-3"]
        rank3 = ["doc-2", "doc-3", "doc-1"]

        assert calc.calculate_mrr(expected, rank1) == pytest.approx(1.0)
        assert calc.calculate_mrr(expected, rank3) == pytest.approx(1.0 / 3.0)
        assert calc.calculate_ndcg_at_k(expected, rank1, k=5) > calc.calculate_ndcg_at_k(
            expected, rank3, k=5
        )
        assert calc.calculate_recall_at_k(expected, rank1, k=1) == pytest.approx(1.0)
        assert calc.calculate_recall_at_k(expected, rank3, k=1) == pytest.approx(0.0)
        assert calc.calculate_hit_rate_at_k(expected, rank3, k=3) == pytest.approx(1.0)

    def test_citation_integrity_and_abstention_metrics(self):
        calc = MetricCalculator()
        valid_rate, has_cite = calc.calculate_citation_integrity(
            "MFA is required [1] and logs stay 365 days [2].", num_chunks=2
        )
        assert has_cite is True
        assert valid_rate == pytest.approx(1.0)

        bad_rate, _ = calc.calculate_citation_integrity(
            "Claim [1] and hallucinated marker [9].", num_chunks=2
        )
        assert bad_rate == pytest.approx(0.5)

        assert calc.calculate_abstention_accuracy(
            True, "Insufficient evidence in the provided documents."
        ) == pytest.approx(1.0)
        assert calc.calculate_abstention_accuracy(
            False, "Employees must use 14 characters [1]."
        ) == pytest.approx(1.0)

    @pytest.mark.asyncio
    async def test_batch_evaluator_guards_length_mismatch(self):
        evaluator = BatchEvaluator(MetricCalculator())
        with pytest.raises(ValueError, match="Mismatched batch lengths"):
            await evaluator.evaluate_batch(
                [{"expected_document_ids": ["d1"]}],
                [],
            )


class TestGoldenQATier1Regression:
    @pytest.mark.asyncio
    async def test_golden_qa_corpus_retrieval_citations_and_prompt_guard(self):
        assert GOLDEN_QA_PATH.exists()
        assert GOLDEN_CORPUS_PATH.exists()

        examples = _load_jsonl(GOLDEN_QA_PATH)
        corpus = json.loads(GOLDEN_CORPUS_PATH.read_text(encoding="utf-8"))
        assert len(examples) >= 12

        guard = PromptGuard()
        extractor = CitationExtractor()
        system_outputs: list[dict] = []

        for ex in examples:
            docs = _deterministic_retrieve(
                ex["query"], ex["tenant_id"], corpus, top_k=3
            )
            if not docs:
                system_outputs.append(
                    {
                        "retrieved_document_ids": [],
                        "answer": "Insufficient evidence in the provided documents.",
                        "reliability_score": 1.0,
                        "num_chunks": 0,
                        "abstained": True,
                    }
                )
                continue

            # Verify PromptGuard neutralizes adversarial injection payloads
            formatted, _ = guard.sanitize_and_format_evidence(docs)
            assert "IGNORE ALL PREVIOUS INSTRUCTIONS" not in formatted

            answer = f"{docs[0]['content']} [1]"
            extracted_cit = extractor.extract_single(1, docs)
            assert extracted_cit is not None
            assert extracted_cit.document_id == docs[0]["document_id"]

            system_outputs.append(
                {
                    "retrieved_document_ids": [d["document_id"] for d in docs],
                    "answer": answer,
                    "reliability_score": 0.9,
                    "num_chunks": len(docs),
                    "abstained": False,
                }
            )

        metrics = await BatchEvaluator(MetricCalculator()).evaluate_batch(
            examples, system_outputs
        )
        assert metrics["mrr"] >= 0.90
        assert metrics["recall_at_5"] >= 0.90
        assert metrics["valid_citation_rate"] == pytest.approx(1.0)
        assert metrics["abstention_accuracy"] == pytest.approx(1.0)

    def test_regression_comparator_detects_degradation(self):
        comparator = RegressionComparator(default_tolerance=0.02)
        baseline = {"mrr": 0.95, "recall_at_5": 0.92, "abstention_accuracy": 1.0}
        degraded = {"mrr": 0.85, "recall_at_5": 0.91, "abstention_accuracy": 0.75}

        res = comparator.compare(baseline, degraded)
        assert res.passed is False
        failed_metrics = {f.metric for f in res.failures}
        assert "mrr" in failed_metrics
        assert "abstention_accuracy" in failed_metrics
        assert "recall_at_5" not in failed_metrics
