import math
import re

_ABSTENTION_PATTERNS = (
    "insufficient evidence",
    "cannot answer",
    "can't answer",
    "do not contain",
    "does not contain",
    "not enough information",
    "no relevant",
    "unable to answer",
    "cannot verify",
)


class MetricCalculator:
    def calculate_retrieval_metrics(
        self, expected_ids: list[str], retrieved_ids: list[str]
    ) -> tuple[float, float, float]:
        """Calculates Precision, Recall, and F1 score for document retrieval."""
        if not expected_ids and not retrieved_ids:
            return 1.0, 1.0, 1.0
        if not expected_ids or not retrieved_ids:
            return 0.0, 0.0, 0.0

        expected_set = set(expected_ids)
        retrieved_set = set(retrieved_ids)

        true_positives = len(expected_set.intersection(retrieved_set))

        precision = true_positives / len(retrieved_set) if retrieved_set else 0.0
        recall = true_positives / len(expected_set) if expected_set else 0.0

        if precision + recall == 0:
            f1 = 0.0
        else:
            f1 = 2 * (precision * recall) / (precision + recall)

        return precision, recall, f1

    def calculate_recall_at_k(
        self, expected_ids: list[str], retrieved_ids: list[str], k: int = 5
    ) -> float:
        """Fraction of expected IDs appearing in the top-k retrieved IDs."""
        if not expected_ids:
            return 1.0 if not retrieved_ids else 0.0
        if k <= 0 or not retrieved_ids:
            return 0.0
        top_k = set(retrieved_ids[:k])
        expected_set = set(expected_ids)
        return len(expected_set.intersection(top_k)) / len(expected_set)

    def calculate_precision_at_k(
        self, expected_ids: list[str], retrieved_ids: list[str], k: int = 5
    ) -> float:
        """Fraction of top-k retrieved IDs that are relevant."""
        if not expected_ids and not retrieved_ids:
            return 1.0
        if k <= 0 or not retrieved_ids or not expected_ids:
            return 0.0
        top_k = retrieved_ids[:k]
        expected_set = set(expected_ids)
        hits = sum(1 for doc_id in top_k if doc_id in expected_set)
        return hits / len(top_k)

    def calculate_hit_rate_at_k(
        self, expected_ids: list[str], retrieved_ids: list[str], k: int = 5
    ) -> float:
        """1.0 if at least one expected ID appears in top-k, else 0.0."""
        if not expected_ids:
            return 1.0 if not retrieved_ids else 0.0
        if k <= 0 or not retrieved_ids:
            return 0.0
        expected_set = set(expected_ids)
        return 1.0 if any(doc_id in expected_set for doc_id in retrieved_ids[:k]) else 0.0

    def calculate_mrr(
        self, expected_ids: list[str], retrieved_ids: list[str]
    ) -> float:
        """Reciprocal rank (1 / 1-based rank) of the first relevant retrieved ID."""
        if not expected_ids:
            return 1.0 if not retrieved_ids else 0.0
        expected_set = set(expected_ids)
        for idx, doc_id in enumerate(retrieved_ids, start=1):
            if doc_id in expected_set:
                return 1.0 / idx
        return 0.0

    def calculate_ndcg_at_k(
        self,
        expected_ids: list[str],
        retrieved_ids: list[str],
        k: int = 5,
        relevance_grades: dict[str, float] | None = None,
    ) -> float:
        """Normalized Discounted Cumulative Gain at rank k."""
        if not expected_ids:
            return 1.0 if not retrieved_ids else 0.0
        if k <= 0 or not retrieved_ids:
            return 0.0

        grades = relevance_grades or {doc_id: 1.0 for doc_id in expected_ids}
        seen: set[str] = set()
        dcg = 0.0
        for idx, doc_id in enumerate(retrieved_ids[:k], start=1):
            if doc_id in seen:
                continue
            seen.add(doc_id)
            rel = grades.get(doc_id, 0.0)
            if rel > 0.0:
                dcg += (2.0**rel - 1.0) / math.log2(idx + 1)

        ideal_rels = sorted(
            (grades.get(doc_id, 0.0) for doc_id in set(expected_ids)),
            reverse=True,
        )[:k]
        idcg = sum(
            (2.0**rel - 1.0) / math.log2(idx + 1)
            for idx, rel in enumerate(ideal_rels, start=1)
            if rel > 0.0
        )
        return dcg / idcg if idcg > 0.0 else 0.0

    def calculate_citation_integrity(
        self, answer_text: str, num_chunks: int
    ) -> tuple[float, bool]:
        """Return (valid_citation_rate, has_citations) for `[N]` markers."""
        markers = [int(m) for m in re.findall(r"\[(\d+)\]", answer_text or "")]
        if not markers:
            return (1.0 if num_chunks == 0 else 0.0), False
        valid = sum(1 for m in markers if 1 <= m <= num_chunks)
        return valid / len(markers), True

    def calculate_abstention_accuracy(
        self,
        abstention_expected: bool,
        actual_answer: str,
        *,
        is_abstained: bool | None = None,
    ) -> float:
        """Evaluate whether refusal/abstention matches ground-truth expectation."""
        if is_abstained is None:
            lowered = (actual_answer or "").lower()
            is_abstained = any(p in lowered for p in _ABSTENTION_PATTERNS)
        return 1.0 if bool(is_abstained) == bool(abstention_expected) else 0.0

    def calculate_answer_similarity(
        self, expected_answer: str, actual_answer: str
    ) -> float:
        """Simple token overlap for exact answer match estimation."""
        words1 = set(re.findall(r"\w+", expected_answer.lower()))
        words2 = set(re.findall(r"\w+", actual_answer.lower()))
        if not words1 or not words2:
            return 0.0
        return len(words1.intersection(words2)) / max(len(words1), len(words2))
