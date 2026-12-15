"""Targeted tests for Dashboard Self-Correction Rate (F-01, F-02, F-04, F-07) and Knowledge Health / Failures (F-05, F-06)."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

import pytest


@pytest.mark.asyncio
async def test_command_center_self_correction_formula_and_empty_state():
    """F-04 & F-07: Only successful corrections (retry_attempts > 0 AND outcome == 'SUCCESS') count; 0 queries yields None."""
    from backend.modules.dashboard.services.command_center_service import CommandCenterService

    def _make_session(total_q: int, successful_retries: int, outcomes: list[tuple[str, int]]):
        session = AsyncMock()
        r_stats = MagicMock()
        r_stats.first.return_value = (total_q, 0.85, 0.88, 120.0, 100.0, 150.0, 200.0, 250.0, successful_retries)
        r_outcomes = MagicMock()
        r_outcomes.all.return_value = outcomes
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
        r_jobs.first.return_value = (3, 4)
        r_alerts = MagicMock()
        r_alerts.scalars.return_value.all.return_value = []
        session.execute = AsyncMock(
            side_effect=[r_stats, r_outcomes, r_ws, r_trend, r_docs, r_chunks, r_emb, r_jobs, r_alerts]
        )
        return session

    with (
        patch("backend.modules.dashboard.services.command_center_service.check_db_health", AsyncMock(return_value=True)),
        patch("backend.modules.dashboard.services.command_center_service.check_cache_health", AsyncMock(return_value={"status": "healthy", "latency_ms": 1.0})),
        patch("backend.modules.dashboard.services.command_center_service.check_vector_db_health", AsyncMock(return_value={"status": "healthy", "latency_ms": 2.0})),
    ):
        # 1. No eligible queries -> self_correction_rate is None (renders 'N/A')
        res_empty = await CommandCenterService(_make_session(0, 0, [])).get_command_center("t1", "24h")
        assert res_empty.kpis.total_queries == 0
        assert res_empty.kpis.self_correction_rate is None
        assert res_empty.kpis.hallucination_prevention_count == 0

        # 2. 10 queries, 2 successful retries -> 20.0%, plus safety interventions & F-06 job counts
        res_pop = await CommandCenterService(
            _make_session(10, 2, [("SUCCESS", 7), ("ABORTED_HALLUCINATION", 2), ("ABORTED_LOW_CONFIDENCE", 1)])
        ).get_command_center("t1", "24h")
        assert res_pop.kpis.total_queries == 10
        assert res_pop.kpis.self_correction_rate == 20.0
        assert res_pop.kpis.hallucination_prevention_count == 3
        assert res_pop.knowledge_health.failed_documents == 2
        assert res_pop.knowledge_health.pending_jobs == 3
        assert res_pop.knowledge_health.failed_jobs == 4


def test_command_center_queries_include_soft_delete_and_dlq_filters():
    """F-06 & F-07: Verify CommandCenterService SQL queries filter is_deleted=False and include DLQ & active job statuses."""
    import inspect
    from backend.modules.dashboard.services.command_center_service import CommandCenterService

    src = inspect.getsource(CommandCenterService.get_command_center)
    assert "QueryAnalyticsRecord.is_deleted.is_(False)" in src
    assert "Document.is_deleted.is_(False)" in src
    assert "DocumentChunk.is_deleted.is_(False)" in src
    assert "ChunkEmbedding.is_deleted.is_(False)" in src
    assert "ProcessingJob.is_deleted.is_(False)" in src
    assert '"DLQ"' in src
    assert '"QUEUED"' in src
    assert 'QueryAnalyticsRecord.outcome == "SUCCESS"' in src


@pytest.mark.asyncio
async def test_chat_orchestrator_records_retry_attempts_and_safety_interventions():
    """F-01 & F-02: ChatOrchestrator persists actual retry_attempts and ABORTED_* outcomes from wrapper_metadata."""
    from backend.modules.chat.services.chat_orchestrator import ChatOrchestrator

    async def _run_with_meta(wrapper_meta: dict, is_grounded: bool):
        added_records = []
        mock_sess = AsyncMock()
        mock_sess.add = MagicMock(side_effect=lambda obj: added_records.append(obj))
        mock_sess.commit = AsyncMock()
        mock_sess_cm = AsyncMock()
        mock_sess_cm.__aenter__ = AsyncMock(return_value=mock_sess)
        mock_sess_cm.__aexit__ = AsyncMock(return_value=False)

        async def _stream_req(_req, _uid, _cid):
            yield SimpleNamespace(
                chunk_index=0,
                text_delta="Answer text",
                citations_delta=[],
                is_final=False,
                is_fully_grounded=False,
                wrapper_metadata=None,
                model_dump=lambda mode="json": {
                    "chunk_index": 0,
                    "text_delta": "Answer text",
                    "citations_delta": [],
                    "is_final": False,
                    "is_fully_grounded": False,
                },
            )
            yield SimpleNamespace(
                chunk_index=1,
                text_delta="",
                citations_delta=[],
                is_final=True,
                is_fully_grounded=is_grounded,
                wrapper_metadata=wrapper_meta,
                model_dump=lambda mode="json": {
                    "chunk_index": 1,
                    "text_delta": "",
                    "citations_delta": [],
                    "is_final": True,
                    "is_fully_grounded": is_grounded,
                },
            )

        wrapper = MagicMock()
        wrapper.stream_request = _stream_req
        orch = ChatOrchestrator(ai_wrapper_service=wrapper)

        # Simulate the post-stream analytics persistence block directly by invoking generate_chat_stream with minimal mocks
        ws_id = uuid.uuid4()
        sess_id = str(uuid.uuid4())
        user_id = str(uuid.uuid4())

        # Pre-flight DB mocks
        preflight_sess = AsyncMock()
        r_ws = MagicMock()
        r_ws.scalar_one_or_none.return_value = SimpleNamespace(
            id=ws_id,
            user_id=uuid.UUID(user_id),
            workspace_id=ws_id,
            tenant_id=str(ws_id),
        )
        r_ready = MagicMock()
        r_ready.scalar_one_or_none.return_value = SimpleNamespace(id=uuid.uuid4())
        r_user = MagicMock()
        r_user.scalar_one_or_none.return_value = {}
        preflight_sess.execute = AsyncMock(side_effect=[r_ws, r_ready, r_user])
        preflight_cm = AsyncMock()
        preflight_cm.__aenter__ = AsyncMock(return_value=preflight_sess)
        preflight_cm.__aexit__ = AsyncMock(return_value=False)

        chat_repo = MagicMock()
        chat_repo.add_message = AsyncMock()
        chat_repo.get_recent_messages = AsyncMock(return_value=[])

        with (
            patch("backend.modules.chat.services.chat_orchestrator.get_session_factory", side_effect=[MagicMock(return_value=preflight_cm), MagicMock(return_value=mock_sess_cm)]),
            patch("backend.modules.chat.services.chat_orchestrator.get_redis_client", return_value=None),
            patch("backend.modules.chat.services.chat_orchestrator.ChatRepository", return_value=chat_repo),
            patch("backend.core.dependencies.workspace.get_workspace_member_or_raise", AsyncMock()),
            patch("backend.modules.analytics.services.quota.QuotaGovernor", side_effect=RuntimeError("skip quota")),
        ):
            events = []
            async for ev in orch.stream_chat(
                session_id=sess_id,
                tenant_id=str(ws_id),
                user_id=user_id,
                query="What is our policy?",
                correlation_id=str(uuid.uuid4()),
            ):
                events.append(ev)
        return added_records

    # 1. Successful self-correction with 2 retry attempts
    recs_retry = await _run_with_meta({"reliability_score": 0.9, "retry_attempts": 2}, is_grounded=True)
    qa_retry = [r for r in recs_retry if hasattr(r, "retry_attempts")]
    assert len(qa_retry) == 1
    assert qa_retry[0].retry_attempts == 2
    assert qa_retry[0].outcome == "SUCCESS"

    # 2. Safety intervention ABORTED_HALLUCINATION
    recs_hal = await _run_with_meta({"reliability_score": 0.2, "retry_attempts": 1, "safety_intervention": "ABORTED_HALLUCINATION"}, is_grounded=False)
    qa_hal = [r for r in recs_hal if hasattr(r, "retry_attempts")]
    assert len(qa_hal) == 1
    assert qa_hal[0].retry_attempts == 1
    assert qa_hal[0].outcome == "ABORTED_HALLUCINATION"
    assert qa_hal[0].is_safe_to_serve is False

    # 3. Ordinary UNGROUNDED (no safety_intervention flag) stays UNGROUNDED
    recs_ung = await _run_with_meta({"reliability_score": 0.4, "retry_attempts": 0}, is_grounded=False)
    qa_ung = [r for r in recs_ung if hasattr(r, "retry_attempts")]
    assert len(qa_ung) == 1
    assert qa_ung[0].retry_attempts == 0
    assert qa_ung[0].outcome == "UNGROUNDED"


@pytest.mark.asyncio
async def test_ai_wrapper_tracks_zero_result_recovery_and_confidence_abort(monkeypatch):
    """F-01 & F-02: AIWrapperService sets retry_attempts on zero-result recovery and safety_intervention on ConfidenceAction.ABORT / invalid citations."""
    from backend.ai.schemas.wrapper_dto import AIWrapperRequest
    from backend.ai.wrapper.service import AIWrapperService

    ws_id = uuid.uuid4()
    uid = uuid.uuid4()
    binding = SimpleNamespace(collection_name="raguard_knowledge_test", tenant_id=str(ws_id))
    ns_resolver = MagicMock()
    ns_resolver.resolve = AsyncMock(return_value=binding)

    rel_gw = MagicMock()
    rel_gw.execute_reliable_search = AsyncMock(
        return_value=SimpleNamespace(
            candidates=[
                SimpleNamespace(
                    chunk_id=uuid.uuid4(),
                    document_id=uuid.uuid4(),
                    document_version_id=uuid.uuid4(),
                    tenant_id=str(ws_id),
                    content="Recovered chunk content",
                    score=0.75,
                    normalized_relevance_score=0.75,
                    rank=1,
                    metadata={},
                )
            ],
            is_zero_result_broadened=True,
        )
    )

    class _FakeGen:
        async def generate_stream(self, _req):
            yield SimpleNamespace(
                model_dump=lambda: {
                    "chunk_index": 0,
                    "text_delta": "Answer [99]",
                    "citations_delta": [],
                    "is_final": True,
                    "correlation_id": "c1",
                    "is_fully_grounded": False,
                },
                wrapper_metadata={"reliability_score": 0.25, "invalid_citation_count": 1},
                is_final=True,
                is_fully_grounded=False,
            )

    svc = AIWrapperService(
        namespace_resolver=ns_resolver,
        retrieval_orchestrator=MagicMock(),
        streaming_generation=_FakeGen(),
        reliability_gateway=rel_gw,
        rate_limiter=MagicMock(check_and_increment=AsyncMock()),
        event_dispatcher=MagicMock(dispatch=AsyncMock()),
        llm_manager=MagicMock(),
    )
    req = AIWrapperRequest(workspace_id=ws_id, tenant_id=ws_id, query="test query", stream=True)
    with patch.object(svc, "_validate_workspace", AsyncMock(return_value=None)):
        chunks = [c async for c in svc.stream_request(req, uid, "c1")]
    assert len(chunks) == 1
    assert chunks[0].wrapper_metadata["retry_attempts"] == 2
    assert chunks[0].wrapper_metadata["correction_lifecycle"]["attempts"] == 1
    assert chunks[0].wrapper_metadata["safety_intervention"] == "ABORTED_HALLUCINATION"


@pytest.mark.asyncio
async def test_ai_wrapper_aborts_hallucination_without_invalid_citation_count():
    """Verify ABORTED_HALLUCINATION triggers on ungrounded output with evidence even when invalid_citation_count is 0/absent."""
    from backend.ai.schemas.wrapper_dto import AIWrapperRequest
    from backend.ai.wrapper.service import AIWrapperService

    ws_id = uuid.uuid4()
    uid = uuid.uuid4()
    binding = SimpleNamespace(collection_name="raguard_knowledge_test", tenant_id=str(ws_id))
    ns_resolver = MagicMock()
    ns_resolver.resolve = AsyncMock(return_value=binding)

    evidence_candidate = SimpleNamespace(
        chunk_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        document_version_id=uuid.uuid4(),
        tenant_id=str(ws_id),
        content="Authoritative policy text",
        score=0.82,
        normalized_relevance_score=0.82,
        rank=1,
        metadata={},
    )

    class _FakeGenUngrounded:
        async def generate_stream(self, _req):
            yield SimpleNamespace(
                model_dump=lambda: {
                    "chunk_index": 0,
                    "text_delta": "Unsupported claim [1]",
                    "citations_delta": [],
                    "is_final": True,
                    "correlation_id": "c2",
                    "is_fully_grounded": False,
                },
                wrapper_metadata={"reliability_score": 0.30, "invalid_citation_count": 0},
                is_final=True,
                is_fully_grounded=False,
            )

    rel_gw_with_evidence = MagicMock()
    rel_gw_with_evidence.execute_reliable_search = AsyncMock(
        return_value=SimpleNamespace(candidates=[evidence_candidate], is_zero_result_broadened=False)
    )
    svc_with_ev = AIWrapperService(
        namespace_resolver=ns_resolver,
        retrieval_orchestrator=MagicMock(),
        streaming_generation=_FakeGenUngrounded(),
        reliability_gateway=rel_gw_with_evidence,
        rate_limiter=MagicMock(check_and_increment=AsyncMock()),
        event_dispatcher=MagicMock(dispatch=AsyncMock()),
        llm_manager=MagicMock(),
    )
    req = AIWrapperRequest(workspace_id=ws_id, tenant_id=ws_id, query="test query", stream=True)
    with patch.object(svc_with_ev, "_validate_workspace", AsyncMock(return_value=None)):
        chunks_with_ev = [c async for c in svc_with_ev.stream_request(req, uid, "c2")]
    assert len(chunks_with_ev) == 1
    assert chunks_with_ev[0].wrapper_metadata["retry_attempts"] == 1
    assert chunks_with_ev[0].wrapper_metadata["correction_lifecycle"]["attempts"] == 1
    assert chunks_with_ev[0].wrapper_metadata["safety_intervention"] == "ABORTED_HALLUCINATION"

    # Without retrieved evidence, ungrounded output should not be flagged as ABORTED_HALLUCINATION
    rel_gw_empty = MagicMock()
    rel_gw_empty.execute_reliable_search = AsyncMock(
        return_value=SimpleNamespace(candidates=[], is_zero_result_broadened=False)
    )
    svc_no_ev = AIWrapperService(
        namespace_resolver=ns_resolver,
        retrieval_orchestrator=MagicMock(),
        streaming_generation=_FakeGenUngrounded(),
        reliability_gateway=rel_gw_empty,
        rate_limiter=MagicMock(check_and_increment=AsyncMock()),
        event_dispatcher=MagicMock(dispatch=AsyncMock()),
        llm_manager=MagicMock(),
    )
    with patch.object(svc_no_ev, "_validate_workspace", AsyncMock(return_value=None)):
        chunks_no_ev = [c async for c in svc_no_ev.stream_request(req, uid, "c3")]
    assert len(chunks_no_ev) == 1
    assert "safety_intervention" not in chunks_no_ev[0].wrapper_metadata
