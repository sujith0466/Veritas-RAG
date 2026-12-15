"""Comprehensive Wave 3 tests for Veritas RAG Self-Correction Architecture (SC-01 through SC-10)."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

import pytest


# ---------------------------------------------------------------------------
# SC-04: Semantic Grounding, Negations, Numbers, Bullets & Short Answers
# ---------------------------------------------------------------------------


def test_citation_extractor_detects_negation_and_numeric_contradictions():
    from backend.modules.generation.schemas.generation_dto import CitationDTO
    from backend.modules.generation.services.citation_extractor import CitationExtractor
    from backend.modules.retrieval.schemas.retrieval_dto import RankedEvidenceDTO

    extractor = CitationExtractor()
    ev = [
        RankedEvidenceDTO(
            chunk_id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            document_version_id=uuid.uuid4(),
            tenant_id="t1",
            content="Company revenue increased by 15% in 2025 under the standard policy.",
            rrf_score=0.9,
            final_rank=1,
            metadata={},
        )
    ]
    cit = [
        CitationDTO(
            citation_index=1,
            chunk_id=str(ev[0].chunk_id),
            document_id=str(ev[0].document_id),
            document_version_id=str(ev[0].document_version_id),
            excerpt=ev[0].content,
            relevance_score=0.9,
        )
    ]

    # Supported claim passes
    assert extractor.check_grounding("Revenue increased by 15% in 2025. [1]", cit, ev) is True
    # Negation flip fails
    assert extractor.check_grounding("Revenue did not increase by 15% in 2025. [1]", cit, ev) is False
    # Numeric mismatch fails
    assert extractor.check_grounding("Revenue increased by 42% in 2025. [1]", cit, ev) is False
    # Antonym polarity flip fails
    assert extractor.check_grounding("Revenue decreased by 15% in 2025. [1]", cit, ev) is False
    # Unpunctuated bullet list with one uncited bullet fails
    bullets_bad = "- Revenue increased by 15% in 2025 [1]\n- All employees receive unlimited bonuses"
    assert extractor.check_grounding(bullets_bad, cit, ev) is False
    # Short uncited answer when evidence exists fails
    assert extractor.check_grounding("Revenue increased 15%", [], ev) is False


@pytest.mark.asyncio
async def test_command_center_separate_metric_semantics():
    from backend.modules.dashboard.services.command_center_service import CommandCenterService

    session = AsyncMock()
    r_stats = MagicMock()
    r_stats.first.return_value = (10, 0.85, 0.88, 120.0, 100.0, 150.0, 200.0, 250.0, 2)
    r_outcomes = MagicMock()
    r_outcomes.all.return_value = [("SUCCESS", 7), ("ABORTED_HALLUCINATION", 2), ("ABORTED_LOW_CONFIDENCE", 1)]
    r_ws = MagicMock()
    r_ws.scalar.return_value = 1
    r_trend = MagicMock()
    r_trend.all.return_value = []
    r_docs = MagicMock()
    r_docs.first.return_value = (10, 8, 2)
    r_chunks = MagicMock()
    r_chunks.scalar.return_value = 50
    r_emb = MagicMock()
    r_emb.scalar.return_value = 50
    r_jobs = MagicMock()
    r_jobs.first.return_value = (0, 0)
    r_alerts = MagicMock()
    r_alerts.scalars.return_value.all.return_value = []
    session.execute = AsyncMock(
        side_effect=[r_stats, r_outcomes, r_ws, r_trend, r_docs, r_chunks, r_emb, r_jobs, r_alerts]
    )

    with (
        patch("backend.modules.dashboard.services.command_center_service.check_db_health", AsyncMock(return_value=True)),
        patch("backend.modules.dashboard.services.command_center_service.check_cache_health", AsyncMock(return_value={"status": "healthy", "latency_ms": 1.0})),
        patch("backend.modules.dashboard.services.command_center_service.check_vector_db_health", AsyncMock(return_value={"status": "healthy", "latency_ms": 2.0})),
    ):
        res = await CommandCenterService(session).get_command_center("t1", "24h")

    assert res.kpis.safety_intervention_rate == 30.0
    assert res.kpis.hallucination_prevention_count == 3
    assert res.kpis.self_correction_rate == 20.0
    # Unseparated counters must remain None (N/A) rather than inferred from retry_attempts
    assert res.kpis.retrieval_recovery_rate is None
    assert res.kpis.answer_self_correction_rate is None
    assert res.kpis.correction_attempt_rate is None
    assert res.kpis.correction_success_rate is None
    assert res.kpis.retry_exhaustion_rate is None
    assert res.kpis.provider_retry_rate is None


# ---------------------------------------------------------------------------
# SC-01 & SC-03: Buffered Validation, Bounded Regeneration & Abstention
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ai_wrapper_buffered_regeneration_succeeds_without_leaking_ungrounded_draft():
    from backend.ai.schemas.wrapper_dto import AIWrapperRequest
    from backend.ai.wrapper.service import AIWrapperService

    ws_id = uuid.uuid4()
    uid = uuid.uuid4()
    binding = SimpleNamespace(collection_name="raguard_knowledge_test", tenant_id=str(ws_id))
    ns_resolver = MagicMock()
    ns_resolver.resolve = AsyncMock(return_value=binding)

    cand = SimpleNamespace(
        chunk_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        document_version_id=uuid.uuid4(),
        tenant_id=str(ws_id),
        content="Verified policy requires MFA.",
        score=0.9,
        normalized_relevance_score=0.9,
        rank=1,
        metadata={},
    )
    rel_gw = MagicMock()
    rel_gw.execute_reliable_search = AsyncMock(
        return_value=SimpleNamespace(candidates=[cand], is_zero_result_broadened=False, is_degraded_fallback=False)
    )

    class _RegenGen:
        def __init__(self):
            self.calls = 0

        async def generate_stream(self, _req):
            self.calls += 1
            if self.calls == 1:
                yield SimpleNamespace(
                    model_dump=lambda: {
                        "chunk_index": 0,
                        "text_delta": "UNGROUNDED HALLUCINATED DRAFT",
                        "citations_delta": [],
                        "is_final": False,
                        "correlation_id": "c-regen",
                        "is_fully_grounded": False,
                    },
                    wrapper_metadata=None,
                    is_final=False,
                    is_fully_grounded=False,
                )
                yield SimpleNamespace(
                    model_dump=lambda: {
                        "chunk_index": 1,
                        "text_delta": "",
                        "citations_delta": [],
                        "is_final": True,
                        "correlation_id": "c-regen",
                        "is_fully_grounded": False,
                    },
                    wrapper_metadata={"reliability_score": 0.25, "invalid_citation_count": 0},
                    is_final=True,
                    is_fully_grounded=False,
                )
            else:
                yield SimpleNamespace(
                    model_dump=lambda: {
                        "chunk_index": 0,
                        "text_delta": "Policy requires MFA [1].",
                        "citations_delta": [],
                        "is_final": True,
                        "correlation_id": "c-regen",
                        "is_fully_grounded": True,
                    },
                    wrapper_metadata={"reliability_score": 0.94, "invalid_citation_count": 0},
                    is_final=True,
                    is_fully_grounded=True,
                )

    gen = _RegenGen()
    rw_orch = MagicMock()
    rw_orch.rewrite = AsyncMock(
        return_value=SimpleNamespace(rewritten_query="Is MFA multi-factor authentication required?")
    )
    svc = AIWrapperService(
        namespace_resolver=ns_resolver,
        retrieval_orchestrator=MagicMock(),
        streaming_generation=gen,
        reliability_gateway=rel_gw,
        rate_limiter=MagicMock(check_and_increment=AsyncMock()),
        event_dispatcher=MagicMock(dispatch=AsyncMock()),
        llm_manager=MagicMock(),
        query_rewrite_orchestrator=rw_orch,
    )
    req = AIWrapperRequest(
        workspace_id=ws_id,
        tenant_id=ws_id,
        query="Is MFA required?",
        conversation_history=[{"role": "user", "content": "Tell me about security."}],
        stream=True,
    )
    with patch.object(svc, "_validate_workspace", AsyncMock(return_value=None)):
        chunks = [c async for c in svc.stream_request(req, uid, "c-regen")]

    assert gen.calls == 2
    assert rw_orch.rewrite.await_count >= 2
    full_out = "".join(c.text_delta for c in chunks)
    assert "HALLUCINATED" not in full_out
    assert "Policy requires MFA [1]." in full_out
    assert chunks[-1].wrapper_metadata["retry_attempts"] == 1
    assert chunks[-1].wrapper_metadata["correction_lifecycle"]["final_validation"] == "PASSED"


@pytest.mark.asyncio
async def test_ai_wrapper_aborts_and_withholds_ungrounded_draft_when_correction_exhausted():
    from backend.ai.schemas.wrapper_dto import AIWrapperRequest
    from backend.ai.wrapper.service import AIWrapperService

    ws_id = uuid.uuid4()
    uid = uuid.uuid4()
    binding = SimpleNamespace(collection_name="raguard_knowledge_test", tenant_id=str(ws_id))
    ns_resolver = MagicMock()
    ns_resolver.resolve = AsyncMock(return_value=binding)

    cand = SimpleNamespace(
        chunk_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        document_version_id=uuid.uuid4(),
        tenant_id=str(ws_id),
        content="Verified policy requires MFA.",
        score=0.9,
        normalized_relevance_score=0.9,
        rank=1,
        metadata={},
    )
    rel_gw = MagicMock()
    rel_gw.execute_reliable_search = AsyncMock(
        return_value=SimpleNamespace(candidates=[cand], is_zero_result_broadened=False, is_degraded_fallback=False)
    )

    class _AlwaysBadGen:
        async def generate_stream(self, _req):
            yield SimpleNamespace(
                model_dump=lambda: {
                    "chunk_index": 0,
                    "text_delta": "SECRET HALLUCINATION THAT MUST NOT LEAK",
                    "citations_delta": [],
                    "is_final": False,
                    "correlation_id": "c-abort",
                    "is_fully_grounded": False,
                },
                wrapper_metadata=None,
                is_final=False,
                is_fully_grounded=False,
            )
            yield SimpleNamespace(
                model_dump=lambda: {
                    "chunk_index": 1,
                    "text_delta": "",
                    "citations_delta": [],
                    "is_final": True,
                    "correlation_id": "c-abort",
                    "is_fully_grounded": False,
                },
                wrapper_metadata={"reliability_score": 0.15, "invalid_citation_count": 0},
                is_final=True,
                is_fully_grounded=False,
            )

    svc = AIWrapperService(
        namespace_resolver=ns_resolver,
        retrieval_orchestrator=MagicMock(),
        streaming_generation=_AlwaysBadGen(),
        reliability_gateway=rel_gw,
        rate_limiter=MagicMock(check_and_increment=AsyncMock()),
        event_dispatcher=MagicMock(dispatch=AsyncMock()),
        llm_manager=MagicMock(),
    )
    req = AIWrapperRequest(workspace_id=ws_id, tenant_id=ws_id, query="Is MFA required?", stream=True)
    with patch.object(svc, "_validate_workspace", AsyncMock(return_value=None)):
        chunks = [c async for c in svc.stream_request(req, uid, "c-abort")]

    assert len(chunks) == 1
    assert "SECRET HALLUCINATION" not in chunks[0].text_delta
    assert "could not be grounded" in chunks[0].text_delta
    assert chunks[0].wrapper_metadata["safety_intervention"] == "ABORTED_HALLUCINATION"
    assert chunks[0].wrapper_metadata["aborted_ungrounded_draft"] is True


# ---------------------------------------------------------------------------
# SC-02: Pre-Gen Confidence Gate (Enabled: ACCEPT, RETRY, ABORT)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_pre_gen_confidence_gate_enabled_handles_retry_and_abort(monkeypatch):
    from backend.ai.schemas.wrapper_dto import AIWrapperRequest
    from backend.ai.wrapper.service import AIWrapperService
    from backend.modules.confidence.schemas.confidence_dto import (
        ConfidenceAction,
        ConfidenceResultDTO,
        ContradictionReportDTO,
        CoverageMetricsDTO,
        FreshnessReportDTO,
    )

    monkeypatch.setenv("ENABLE_PRE_GEN_CONFIDENCE_GATE", "true")

    ws_id = uuid.uuid4()
    uid = uuid.uuid4()
    binding = SimpleNamespace(collection_name="raguard_knowledge_test", tenant_id=str(ws_id))
    ns_resolver = MagicMock()
    ns_resolver.resolve = AsyncMock(return_value=binding)

    cand = SimpleNamespace(
        chunk_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        document_version_id=uuid.uuid4(),
        tenant_id=str(ws_id),
        content="Evidence text.",
        score=0.8,
        normalized_relevance_score=0.8,
        rank=1,
        metadata={},
    )
    rel_gw = MagicMock()
    rel_gw.execute_reliable_search = AsyncMock(
        return_value=SimpleNamespace(candidates=[cand], is_zero_result_broadened=False, is_degraded_fallback=False)
    )

    class _OkGen:
        async def generate_stream(self, _req):
            yield SimpleNamespace(
                model_dump=lambda: {
                    "chunk_index": 0,
                    "text_delta": "Grounded [1].",
                    "citations_delta": [],
                    "is_final": True,
                    "correlation_id": "c-conf",
                    "is_fully_grounded": True,
                },
                wrapper_metadata={"reliability_score": 0.9},
                is_final=True,
                is_fully_grounded=True,
            )

    svc = AIWrapperService(
        namespace_resolver=ns_resolver,
        retrieval_orchestrator=MagicMock(),
        streaming_generation=_OkGen(),
        reliability_gateway=rel_gw,
        rate_limiter=MagicMock(check_and_increment=AsyncMock()),
        event_dispatcher=MagicMock(dispatch=AsyncMock()),
        llm_manager=MagicMock(),
    )
    req = AIWrapperRequest(workspace_id=ws_id, tenant_id=ws_id, query="test", stream=True)

    def _make_conf(action: ConfidenceAction) -> ConfidenceResultDTO:
        return ConfidenceResultDTO(
            score=50.0,
            action=action,
            coverage_metrics=CoverageMetricsDTO(coverage_score=0.5, clauses_covered=1, total_clauses=2),
            contradiction_report=ContradictionReportDTO(has_contradiction=False, contradiction_score=0.0),
            freshness_report=FreshnessReportDTO(freshness_score=1.0),
            is_degraded=False,
        )

    # 1. RETRY path executes a second search and increments retry_attempts
    with (
        patch.object(svc, "_validate_workspace", AsyncMock(return_value=None)),
        patch("backend.modules.confidence.services.confidence_engine.ConfidenceEngine.evaluate", return_value=_make_conf(ConfidenceAction.RETRY)),
    ):
        chunks_retry = [c async for c in svc.stream_request(req, uid, "c-conf-retry")]
    assert rel_gw.execute_reliable_search.await_count == 2
    assert chunks_retry[-1].wrapper_metadata["retry_attempts"] == 1

    # 2. ABORT path yields ABORTED_LOW_CONFIDENCE safe abstention
    with (
        patch.object(svc, "_validate_workspace", AsyncMock(return_value=None)),
        patch("backend.modules.confidence.services.confidence_engine.ConfidenceEngine.evaluate", return_value=_make_conf(ConfidenceAction.ABORT)),
    ):
        chunks_abort = [c async for c in svc.stream_request(req, uid, "c-conf-abort")]
    assert len(chunks_abort) == 1
    assert chunks_abort[0].wrapper_metadata["safety_intervention"] == "ABORTED_LOW_CONFIDENCE"


# ---------------------------------------------------------------------------
# SC-06: ZeroResultRecoverer Query Expansion & Tenant Isolation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_zero_result_recoverer_expands_synonyms_and_preserves_tenant_isolation():
    from backend.modules.reliability.fallbacks.zero_result import ZeroResultRecoverer

    captured_queries: list[tuple[str, str]] = []
    cid = uuid.uuid4()
    did = uuid.uuid4()
    dvid = uuid.uuid4()

    class _FakeSparse:
        async def search_keywords(self, tenant_id: str, query: str, limit: int = 5):
            captured_queries.append((tenant_id, query))
            return [SimpleNamespace(chunk_id=cid, document_id=did, document_version_id=dvid, tenant_id=tenant_id, content="policy guideline", score=0.7, metadata={})]

    repo = MagicMock()
    repo.validate_active_candidates = AsyncMock(return_value={(cid, did, dvid)})
    idx_mgr = MagicMock()
    idx_mgr.ensure_index = AsyncMock()

    recoverer = ZeroResultRecoverer(sparse_provider=_FakeSparse(), repository=repo, index_manager=idx_mgr)
    res = await recoverer.recover_empty_results(query="policy", tenant_id="tenant-xyz", correlation_id="corr-1", limit=5)

    assert len(captured_queries) == 1
    assert captured_queries[0][0] == "tenant-xyz"
    assert "regulation" in captured_queries[0][1] or "guideline" in captured_queries[0][1]
    assert res.is_zero_result_broadened is True
    repo.validate_active_candidates.assert_awaited_once()
    assert repo.validate_active_candidates.call_args.args[1] == "tenant-xyz"


# ---------------------------------------------------------------------------
# SC-03 (Tenant Isolation): RetryController isolates history by tenant_id
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_retry_controller_isolates_score_history_across_tenants():
    from backend.modules.retry.schemas.retry_dto import RetryAction, RetryReason, RetryRequestContextDTO
    from backend.modules.retry.services.retry_controller import RetryController

    ctrl = RetryController()
    d1 = await ctrl.handle_retry(
        RetryRequestContextDTO(query_id="shared-id", tenant_id="tenant-a", attempt_number=1, reason=RetryReason.LOW_CONFIDENCE, last_confidence_score=80.0)
    )
    # Lower score on a DIFFERENT tenant with the same query_id must NOT trigger MONOTONIC_REGRESSION
    d2 = await ctrl.handle_retry(
        RetryRequestContextDTO(query_id="shared-id", tenant_id="tenant-b", attempt_number=1, reason=RetryReason.LOW_CONFIDENCE, last_confidence_score=40.0)
    )
    assert d1.action != RetryAction.ABORT
    assert d2.action != RetryAction.ABORT


# ---------------------------------------------------------------------------
# SC-05 & SC-08: Non-Mutating Sandbox & No Fabricated SelfCorrectionTraceDTO
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_analytics_sandbox_is_non_mutating_and_trace_never_fabricates_corrections():
    from backend.modules.analytics.schemas.analytics_dto import QuerySandboxRequestDTO
    from backend.modules.analytics.services.analytics_service import QueryAnalyticsService

    repo = MagicMock()
    rec = SimpleNamespace(
        id=uuid.uuid4(),
        tenant_id="t1",
        correlation_id="corr-real",
        query_text="What is SLA?",
        outcome="SUCCESS",
        confidence_score=0.88,
        hallucination_score=0.0,
        reliability_score=0.91,
        retry_attempts=1,
        total_duration_ms=250.0,
        is_safe_to_serve=True,
        created_at=datetime.now(UTC),
    )
    repo.get_record_by_correlation_id = AsyncMock(return_value=rec)
    repo.get_retrieval_query_log = AsyncMock(return_value=None)
    repo.create_record = AsyncMock()

    svc = QueryAnalyticsService(repo)
    trace = await svc.get_query_trace_detail("corr-real", "t1")
    assert trace.self_corrections == []

    sandbox_res = await svc.execute_query_sandbox(
        QuerySandboxRequestDTO(query_text="Test query", retrieval_strategy="hybrid", confidence_threshold=0.9, enable_self_correction=True),
        tenant_id="t1",
    )
    repo.create_record.assert_not_awaited()
    assert sandbox_res.trace_detail is not None
    assert sandbox_res.trace_detail.is_authoritative is False


# ---------------------------------------------------------------------------
# SC-10: RemoteHTTPRerankerProvider DTO field & LLMProviderManager stream 429
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_remote_reranker_populates_raw_rerank_score_and_final_rank():
    from backend.modules.retrieval.providers.reranker.remote_reranker import RemoteHTTPRerankerProvider
    from backend.modules.retrieval.schemas.retrieval_dto import RankedEvidenceDTO

    c1 = RankedEvidenceDTO(
        chunk_id=uuid.uuid4(), document_id=uuid.uuid4(), document_version_id=uuid.uuid4(),
        tenant_id="t1", content="doc1", rrf_score=0.5, final_rank=1, metadata={}
    )
    mock_resp = MagicMock()
    mock_resp.raise_for_status = MagicMock()
    mock_resp.json.return_value = {"results": [{"index": 0, "relevance_score": 0.93}]}

    with patch("backend.modules.retrieval.providers.reranker.remote_reranker.httpx.AsyncClient") as MockClient:
        MockClient.return_value.__aenter__.return_value.post = AsyncMock(return_value=mock_resp)
        provider = RemoteHTTPRerankerProvider(service_url="http://reranker.local")
        ranked = await provider.rerank("query", [c1], top_k=1)

    assert len(ranked) == 1
    assert ranked[0].raw_rerank_score == 0.93
    assert ranked[0].final_rank == 1
