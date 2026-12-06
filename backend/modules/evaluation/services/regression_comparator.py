from dataclasses import dataclass, field


@dataclass(frozen=True)
class RegressionFailure:
    metric: str
    baseline: float
    current: float
    delta: float
    tolerance: float


@dataclass(frozen=True)
class RegressionComparisonResult:
    passed: bool
    failures: list[RegressionFailure] = field(default_factory=list)
    deltas: dict[str, float] = field(default_factory=dict)


DEFAULT_MONITORED_METRICS: tuple[str, ...] = (
    "mrr",
    "ndcg_at_5",
    "recall_at_5",
    "precision_at_5",
    "hit_rate_at_5",
    "valid_citation_rate",
    "abstention_accuracy",
    "nli_entailment_ratio",
)


class RegressionComparator:
    """Compares current evaluation metrics against a pinned baseline run."""

    def __init__(
        self,
        *,
        default_tolerance: float = 0.02,
        per_metric_tolerance: dict[str, float] | None = None,
    ):
        self.default_tolerance = default_tolerance
        self.per_metric_tolerance = per_metric_tolerance or {}

    def compare(
        self,
        baseline_metrics: dict[str, float],
        current_metrics: dict[str, float],
        *,
        baseline_stddev: dict[str, float] | None = None,
        monitored_metrics: tuple[str, ...] = DEFAULT_MONITORED_METRICS,
    ) -> RegressionComparisonResult:
        failures: list[RegressionFailure] = []
        deltas: dict[str, float] = {}
        stddev_map = baseline_stddev or {}

        for metric in monitored_metrics:
            if metric not in baseline_metrics or metric not in current_metrics:
                continue
            base_val = float(baseline_metrics[metric])
            curr_val = float(current_metrics[metric])
            delta = curr_val - base_val
            deltas[metric] = delta

            base_tol = self.per_metric_tolerance.get(metric, self.default_tolerance)
            effective_tol = max(base_tol, 2.0 * float(stddev_map.get(metric, 0.0)))

            if delta < -effective_tol:
                failures.append(
                    RegressionFailure(
                        metric=metric,
                        baseline=base_val,
                        current=curr_val,
                        delta=delta,
                        tolerance=effective_tol,
                    )
                )

        return RegressionComparisonResult(
            passed=len(failures) == 0,
            failures=failures,
            deltas=deltas,
        )
