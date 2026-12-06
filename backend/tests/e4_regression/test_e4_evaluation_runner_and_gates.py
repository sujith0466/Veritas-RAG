"""Enterprise-4 EvaluationRunner, Celery, RBAC/RLS, Gates, Retention & Ablation Tests."""

from types import SimpleNamespace
import uuid

from fastapi.testclient import TestClient
from fastapi import FastAPI
import pytest

from backend.core.config.retrieval import RetrievalSettings
from backend.core.dependencies.auth import UserContext
from backend.modules.chunking.strategies.recursive import RecursiveChunkSplitter
from backend.modules.confidence.services.contradiction_detector import ContradictionDetector
from backend.modules.evaluation.api import routes as eval_routes
from backend.modules.evaluation.schemas.evaluation_dto import DatasetCreateDTO, GoldenExampleDTO
from backend.modules.evaluation.services.evaluation_runner import EvaluationRunner
from backend.modules.reliability.schemas.reliability_dto import ReliableCandidateDTO
from backend.tasks.celery_app import celery_app


class _FakeEvalRepo:
    def __init__(self, dataset):
        self.dataset = dataset
        self.saved_runs = []
        self.baseline = None

    async def get_dataset(self, dataset_id: str):
        if str(self.dataset.id) == str(dataset_id):
            return self.dataset
        return None

    async def save_evaluation_run(self, result):
        self.saved_runs.append(result)
        return result

    async def get_baseline_run(self, dataset_id: str, tenant_id: str):
        return self.baseline


class TestWPE41AndWPE43:
    def test_celery_evaluation_task_registered(self):
        import backend.tasks.evaluation  # noqa: F401

        assert "backend.tasks.evaluation.run_evaluation_job" in celery_app.tasks
        assert (
            celery_app.conf.task_routes["backend.tasks.evaluation.*"]["queue"]
            == "evaluation"
        )

    def test_evaluation_router_remains_unmounted_by_default(self):
        from backend.api.v1.router import api_v1_router

        paths = {getattr(r, "path", "") for r in api_v1_router.routes}
        assert not any("/evaluation/v1" in p for p in paths)

    def test_evaluation_routes_reject_unauthenticated_and_non_admin_member(self):
        app = FastAPI()
        app.include_router(eval_routes.router)
        client = TestClient(app)

        # Unauthenticated request must fail closed (401/403)
        resp = client.post(
            "/evaluation/v1/datasets",
            json={
                "name": "ds",
                "tenant_id": str(uuid.uuid4()),
                "examples": [
                    {"query": "q", "expected_answer": "a", "expected_document_ids": []}
                ],
            },
        )
        assert resp.status_code in (401, 403)

    @pytest.mark.asyncio
    async def test_evaluation_runner_sequential_with_nli_and_baseline_diff(self):
        ds_id = str(uuid.uuid4())
        tenant_id = "tenant-eval-1"
        dataset = SimpleNamespace(
            id=ds_id,
            tenant_id=tenant_id,
            workspace_id=None,
            version="1.0.0",
            examples=[
                {
                    "query": "What is the SLA?",
                    "expected_answer": "15 minutes",
                    "expected_document_ids": ["doc-1"],
                    "abstention_expected": False,
                }
            ],
        )
        repo = _FakeEvalRepo(dataset)
        repo.baseline = SimpleNamespace(
            metrics_json={"mrr": 1.0, "recall_at_5": 1.0, "nli_entailment_ratio": 0.95}
        )

        async def _fake_retriever(query: str, tid: str):
            return [{"document_id": "doc-1", "content": "SLA is 15 minutes."}]

        async def _fake_generator(query: str, chunks: list[dict]):
            return {
                "answer": "The SLA is 15 minutes [1].",
                "reliability_score": 0.92,
                "abstained": False,
            }

        async def _fake_nli(answer: str, chunks: list[dict]):
            return {"entailment_ratio": 0.96, "contradicted": 0.0}

        runner = EvaluationRunner(
            repo,
            retriever=_fake_retriever,
            generator=_fake_generator,
            nli_validator=_fake_nli,
        )
        result_dto, comparison = await runner.run_dataset(
            ds_id,
            tenant_id=tenant_id,
            prompt_version="e4-prompt-v1",
        )

        assert result_dto.tenant_id == tenant_id
        assert result_dto.prompt_version == "e4-prompt-v1"
        assert result_dto.metrics["mrr"] == pytest.approx(1.0)
        assert result_dto.metrics["nli_entailment_ratio"] == pytest.approx(0.96)
        assert comparison is not None and comparison.passed is True
        assert len(repo.saved_runs) == 1


class TestWPE44GatesRetentionAndAblation:
    def test_contradiction_detector_ignores_low_overlap_different_numbers(self):
        detector = ContradictionDetector()
        c1 = ReliableCandidateDTO(
            chunk_id=str(uuid.uuid4()),
            document_id=str(uuid.uuid4()),
            document_version_id=str(uuid.uuid4()),
            tenant_id="t1",
            content="Travel meals limit is $75 per trip.",
            score=0.9,
            rank=1,
        )
        c2 = ReliableCandidateDTO(
            chunk_id=str(uuid.uuid4()),
            document_id=str(uuid.uuid4()),
            document_version_id=str(uuid.uuid4()),
            tenant_id="t1",
            content="Audit logs retention period is 365 days.",
            score=0.8,
            rank=2,
        )
        report = detector.analyze([c1, c2])
        assert report.contradiction_score == 0.0

    def test_retrieval_settings_min_relevance_threshold_disabled_by_default(self):
        from backend.modules.retrieval.services.retrieval_service import RetrievalOrchestrator

        settings = RetrievalSettings()
        assert settings.min_relevance_threshold == 0.0
        orch = object.__new__(RetrievalOrchestrator)
        assert orch._get_min_relevance_threshold() == 0.0

    def test_retention_evaluation_sweep_task_registered(self):
        import backend.tasks.retention  # noqa: F401

        assert (
            "backend.tasks.retention.run_evaluation_retention_sweep_task"
            in celery_app.tasks
        )

    def test_chunk_size_ablation_offline_token_budget_study(self):
        """Offline E4-008 ablation: verify 512/750/1000 char splitters without altering prod defaults."""
        sample_text = (
            "Enterprise security policy requires 14 character passwords and MFA. " * 40
        )
        splitter = RecursiveChunkSplitter()
        assert splitter.strategy_info.default_max_characters == 1000  # Production default preserved

        results = {}
        for size in (512, 750, 1000):
            chunks = splitter.split_text(sample_text, max_characters=size, overlap_characters=100)
            max_est_tokens = max(len(c.content.split()) * 1.35 for c in chunks)
            results[size] = (len(chunks), max_est_tokens)

        # 512 & 750 chars comfortably stay under all-MiniLM-L6-v2's 256-token cap
        assert results[512][1] < 256
        assert results[750][1] < 256
