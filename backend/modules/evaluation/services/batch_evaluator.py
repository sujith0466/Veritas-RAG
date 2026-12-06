from backend.modules.evaluation.services.metric_calculator import MetricCalculator


class BatchEvaluator:
    def __init__(self, metric_calculator: MetricCalculator):
        self.metric_calculator = metric_calculator

    async def evaluate_batch(
        self, examples: list[dict], system_outputs: list[dict]
    ) -> dict:
        """Aggregates retrieval, ranking, citation, and abstention metrics across examples."""
        n = len(examples)
        if n != len(system_outputs):
            raise ValueError(
                f"Mismatched batch lengths: {n} examples vs {len(system_outputs)} system_outputs."
            )

        if n == 0:
            return {
                "precision": 0.0,
                "recall": 0.0,
                "f1_score": 0.0,
                "average_reliability_score": 0.0,
                "mrr": 0.0,
                "ndcg_at_5": 0.0,
                "recall_at_5": 0.0,
                "precision_at_5": 0.0,
                "hit_rate_at_5": 0.0,
                "valid_citation_rate": 0.0,
                "abstention_accuracy": 0.0,
                "answer_similarity": 0.0,
                "total": 0,
            }

        totals = {
            "precision": 0.0,
            "recall": 0.0,
            "f1_score": 0.0,
            "average_reliability_score": 0.0,
            "mrr": 0.0,
            "ndcg_at_5": 0.0,
            "recall_at_5": 0.0,
            "precision_at_5": 0.0,
            "hit_rate_at_5": 0.0,
            "valid_citation_rate": 0.0,
            "abstention_accuracy": 0.0,
            "answer_similarity": 0.0,
        }

        for example, output in zip(examples, system_outputs, strict=True):
            expected = example.get("expected_document_ids", [])
            retrieved = output.get("retrieved_document_ids", [])
            reliability = float(output.get("reliability_score", 0.0) or 0.0)
            actual_answer = output.get("answer", "") or ""
            expected_answer = example.get("expected_answer", "") or ""
            num_chunks = int(output.get("num_chunks", len(retrieved)))
            abstention_expected = bool(example.get("abstention_expected", False))
            explicit_abstained = output.get("abstained")

            p, r, f1 = self.metric_calculator.calculate_retrieval_metrics(
                expected, retrieved
            )
            valid_cite_rate, _ = self.metric_calculator.calculate_citation_integrity(
                actual_answer, num_chunks
            )

            totals["precision"] += p
            totals["recall"] += r
            totals["f1_score"] += f1
            totals["average_reliability_score"] += reliability
            totals["mrr"] += self.metric_calculator.calculate_mrr(expected, retrieved)
            totals["ndcg_at_5"] += self.metric_calculator.calculate_ndcg_at_k(
                expected, retrieved, k=5
            )
            totals["recall_at_5"] += self.metric_calculator.calculate_recall_at_k(
                expected, retrieved, k=5
            )
            totals["precision_at_5"] += self.metric_calculator.calculate_precision_at_k(
                expected, retrieved, k=5
            )
            totals["hit_rate_at_5"] += self.metric_calculator.calculate_hit_rate_at_k(
                expected, retrieved, k=5
            )
            totals["valid_citation_rate"] += valid_cite_rate
            totals["abstention_accuracy"] += (
                self.metric_calculator.calculate_abstention_accuracy(
                    abstention_expected,
                    actual_answer,
                    is_abstained=explicit_abstained,
                )
            )
            totals["answer_similarity"] += (
                self.metric_calculator.calculate_answer_similarity(
                    expected_answer, actual_answer
                )
            )

        result = {k: v / n for k, v in totals.items()}
        result["total"] = n
        return result
