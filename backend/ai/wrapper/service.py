import asyncio
from collections.abc import AsyncGenerator
import time
import uuid

from sqlalchemy import select
import structlog

from backend.ai.manager import LLMProviderManager
from backend.ai.schemas.wrapper_dto import (
    AIWrapperRequest,
    AIWrapperStreamChunk,
)
from backend.ai.wrapper.namespace import NamespaceResolver
from backend.ai.wrapper.rate_limit import RateLimiter
from backend.core.events.dispatcher import EventDispatcher
from backend.core.events.types import EventType
from backend.core.exceptions import AuthorizationException
from backend.database.engine import get_session_factory
from backend.document.models.document import Document
from backend.document.models.status import DocumentStatus
from backend.modules.generation.schemas.generation_dto import GenerationRequestDTOv2

# (Assuming these exist per the architecture and earlier modules)
from typing import TYPE_CHECKING, Any
from backend.modules.generation.services.streaming_generation_service import (
    StreamingGroundedGenerationService,
)
from backend.modules.retrieval.schemas.retrieval_dto import RankedEvidenceDTO, SearchRequestDTO
from backend.modules.retrieval.services.retrieval_service import RetrievalOrchestrator
from backend.models.entities.workspace import Workspace
from backend.models.entities.workspace_member import WorkspaceMember

if TYPE_CHECKING:
    from backend.modules.query_rewrite.services.rewrite_orchestrator import RewriteOrchestrator
    from backend.modules.reliability.services.reliability_gateway import ReliabilityGateway

logger = structlog.get_logger(__name__)


class WorkspaceValidationError(AuthorizationException):
    def __init__(self, message: str):
        super().__init__(message=message)


class AIWrapperService:
    """Canonical AI orchestration entry point (F8.1)."""

    def __init__(
        self,
        namespace_resolver: NamespaceResolver,
        rate_limiter: RateLimiter,
        retrieval_orchestrator: RetrievalOrchestrator,
        streaming_generation: StreamingGroundedGenerationService,
        event_dispatcher: EventDispatcher,
        llm_manager: LLMProviderManager,
        reliability_gateway: Any | None = None,
        query_rewrite_orchestrator: Any | None = None,
    ):
        self.namespace_resolver = namespace_resolver
        self.rate_limiter = rate_limiter
        self.retrieval_orchestrator = retrieval_orchestrator
        self.streaming_generation = streaming_generation
        self.event_dispatcher = event_dispatcher
        self.llm_manager = llm_manager

        if reliability_gateway is not None:
            self.reliability_gateway = reliability_gateway
        elif retrieval_orchestrator is not None:
            try:
                from backend.modules.reliability.circuit_breaker.engine import (
                    CircuitBreakerEngine,
                )
                from backend.modules.reliability.fallbacks.router import FallbackRouter
                from backend.modules.reliability.fallbacks.zero_result import (
                    ZeroResultRecoverer,
                )
                from backend.modules.reliability.services.reliability_gateway import (
                    ReliabilityGateway,
                )
                from backend.modules.retrieval.api.dependencies import _bm25_provider

                orch_repo = getattr(retrieval_orchestrator, "repository", None)
                orch_idx_mgr = getattr(retrieval_orchestrator, "index_manager", None)
                self.reliability_gateway = ReliabilityGateway(
                    orchestrator=retrieval_orchestrator,
                    circuit_breaker=CircuitBreakerEngine(),
                    fallback_router=FallbackRouter(
                        sparse_provider=_bm25_provider,
                        repository=orch_repo,
                        index_manager=orch_idx_mgr,
                    ),
                    zero_result_recoverer=ZeroResultRecoverer(
                        sparse_provider=_bm25_provider,
                        repository=orch_repo,
                        index_manager=orch_idx_mgr,
                    ),
                    event_dispatcher=event_dispatcher,
                    target_module="qdrant_hybrid",
                )
            except Exception as e:
                logger.warning("Failed to auto-construct default ReliabilityGateway", error=str(e))
                self.reliability_gateway = None
        else:
            self.reliability_gateway = None

        self.query_rewrite_orchestrator = query_rewrite_orchestrator

        # EP8-004 & EP8-013: Bind the real LLM manager to the generation service
        self.streaming_generation.llm_provider = self.llm_manager

    async def _validate_workspace(self, req: AIWrapperRequest, user_id: uuid.UUID) -> None:
        """Step 2: Workspace Validation (6-check gate)."""

        # 1-4. DB Checks
        session_maker = get_session_factory()
        async with session_maker() as session:
            # Workspace active & features enabled
            workspace = await session.get(Workspace, req.workspace_id)
            from backend.models.entities.workspace import WorkspaceStatus
            if not workspace or str(workspace.id) != str(req.tenant_id) or workspace.status != WorkspaceStatus.ACTIVE.value:
                raise WorkspaceValidationError("Workspace not found or inactive.")

            # EP8-006: AI enabled feature check
            from backend.models.entities.workspace_settings import WorkspaceSettings
            ws_settings = await session.execute(
                select(WorkspaceSettings).where(WorkspaceSettings.workspace_id == req.workspace_id).limit(1)
            )
            settings_obj = ws_settings.scalar_one_or_none()
            if settings_obj and not settings_obj.settings_json.get("ai_enabled", True):
                raise WorkspaceValidationError("AI features disabled for this workspace.")

            # Active member check (P3-N07)
            from backend.models.entities.workspace_member import MemberStatus
            member = await session.execute(
                select(WorkspaceMember.id).where(
                    WorkspaceMember.workspace_id == req.workspace_id,
                    WorkspaceMember.user_id == user_id,
                    WorkspaceMember.is_deleted.is_(False),
                    WorkspaceMember.status == MemberStatus.ACTIVE.value,
                ).limit(1)
            )
            if not member.scalar_one_or_none():
                raise WorkspaceValidationError("User is not an active member of this workspace.")

            # Ready KB Check (excluding soft-deleted documents and soft-deleted folders)
            from backend.models.entities.folder import Folder
            docs = await session.execute(
                select(Document.id)
                .outerjoin(Folder, Document.folder_id == Folder.id)
                .where(
                    Document.tenant_id == str(req.tenant_id),
                    Document.status == DocumentStatus.READY,
                    Document.is_deleted.is_(False),
                    Document.folder_id.is_(None) | Folder.is_deleted.is_(False),
                )
                .limit(1)
            )
            if not docs.scalar_one_or_none():
                raise WorkspaceValidationError("No READY documents in knowledge base.")

        # 5. Rate Limits (60/min/tenant, 20/min/user)
        await self.rate_limiter.check_rate_limit(req.tenant_id, user_id)

    async def stream_request(
        self, request: AIWrapperRequest, user_id: uuid.UUID, correlation_id: str
    ) -> AsyncGenerator[AIWrapperStreamChunk, None]:
        """Orchestrate the 14-step request lifecycle for streaming."""
        start_time = time.perf_counter()

        # Step 13 (partial): Event
        await self.event_dispatcher.dispatch(
            EventType.AI_WRAPPER_REQUEST_STARTED,
            tenant_id=str(request.tenant_id),
            correlation_id=correlation_id,
            payload={"workspace_id": str(request.workspace_id)}
        )

        try:
            # Step 1 & 2: Validation
            await self._validate_workspace(request, user_id)

            # Step 2.5: AI Policy Enforcement (F8.9)
            from backend.core.config import get_settings
            settings = get_settings()

            if settings.features.enable_ai_policy_engine:
                from backend.modules.security.middleware.ai_policy_middleware import (
                    AIPolicyMiddleware,
                )
                policy_middleware = AIPolicyMiddleware()
                # Modifies query if PII is redacted, blocks if violations occur
                request.query = await policy_middleware.evaluate_request(
                    tenant_id=request.tenant_id,
                    workspace_id=request.workspace_id,
                    query=request.query
                )
                if request.custom_system_prompt and request.custom_system_prompt.strip():
                    request.custom_system_prompt = await policy_middleware.evaluate_request(
                        tenant_id=request.tenant_id,
                        workspace_id=request.workspace_id,
                        query=request.custom_system_prompt,
                    )
                if request.conversation_history:
                    sanitized_history = []
                    for turn in request.conversation_history:
                        if isinstance(turn, dict):
                            turn_copy = dict(turn)
                            for key in ("content", "message"):
                                val = turn_copy.get(key)
                                if isinstance(val, str) and val.strip():
                                    turn_copy[key] = await policy_middleware.evaluate_request(
                                        tenant_id=request.tenant_id,
                                        workspace_id=request.workspace_id,
                                        query=val,
                                    )
                            sanitized_history.append(turn_copy)
                        else:
                            sanitized_history.append(turn)
                    request.conversation_history = sanitized_history

            # Step 3: Context injection (history is passed in request.conversation_history)

            # Step 4: Qdrant Namespace Binding
            binding = await self.namespace_resolver.resolve(request.workspace_id, request.tenant_id)

            # Step 5: Query Preprocessing & Contextualization for Retrieval (RET-001)
            retrieval_query = request.query
            if request.conversation_history:
                try:
                    from backend.modules.query_rewrite.schemas.rewrite_dto import (
                        RewriteRequestDTOv2,
                    )
                    history_texts = [
                        t.get("content", "") or t.get("message", "")
                        for t in request.conversation_history
                        if isinstance(t, dict)
                    ]
                    rewrite_req = RewriteRequestDTOv2(
                        original_query=request.query,
                        tenant_id=str(request.tenant_id),
                        conversation_history=[h for h in history_texts if h],
                    )
                    orchestrator = self.query_rewrite_orchestrator
                    if orchestrator is None:
                        from backend.modules.query_rewrite.services.rewrite_orchestrator import (
                            RewriteOrchestrator,
                        )
                        orchestrator = RewriteOrchestrator(llm_provider=self.llm_manager)

                    import inspect

                    rewrite_res = orchestrator.rewrite(rewrite_req)
                    if inspect.isawaitable(rewrite_res):
                        rewrite_res = await rewrite_res
                    if rewrite_res and rewrite_res.rewritten_query:
                        retrieval_query = rewrite_res.rewritten_query
                except Exception as rewrite_exc:
                    logger.warning("Query contextualization skipped", error=str(rewrite_exc))
                    retrieval_query = request.query

            # Step 6: Hybrid Retrieval (Timeout 5s - RET-004)
            search_req = SearchRequestDTO(
                tenant_id=request.tenant_id,
                workspace_id=request.workspace_id,
                query=retrieval_query[:2000],
                top_k=5,
            )

            retry_attempts = 0
            safety_intervention: str | None = None
            has_evidence_before_gate = False

            def _to_ranked_evidence(raw_candidates: list[Any]) -> list[RankedEvidenceDTO]:
                mapped: list[RankedEvidenceDTO] = []
                for c in raw_candidates:
                    if isinstance(c, RankedEvidenceDTO):
                        mapped.append(c)
                        continue
                    try:
                        cid = uuid.UUID(str(c.chunk_id))
                    except (ValueError, TypeError, AttributeError):
                        cid = uuid.uuid4()
                    try:
                        did = uuid.UUID(str(c.document_id))
                    except (ValueError, TypeError, AttributeError):
                        did = uuid.uuid4()
                    try:
                        dvid = uuid.UUID(str(c.document_version_id))
                    except (ValueError, TypeError, AttributeError):
                        dvid = uuid.uuid4()
                    mapped.append(
                        RankedEvidenceDTO(
                            chunk_id=cid,
                            document_id=did,
                            document_version_id=dvid,
                            tenant_id=str(getattr(c, "tenant_id", request.tenant_id)),
                            content=getattr(c, "content", ""),
                            rrf_score=float(getattr(c, "score", 0.0) or 0.0),
                            normalized_relevance_score=getattr(c, "normalized_relevance_score", None),
                            final_rank=int(getattr(c, "rank", 1) or 1),
                            metadata=getattr(c, "metadata", {}) or {},
                        )
                    )
                return mapped

            reliable_degraded = False
            if self.reliability_gateway is not None:
                from backend.modules.reliability.schemas.reliability_dto import SearchOptionsDTO
                search_opts = SearchOptionsDTO(
                    query=retrieval_query[:2000],
                    top_k=5,
                    sla_budget_ms=5000.0,
                    enable_fallback=True,
                    enable_zero_result_recovery=True,
                )
                reliable_result = await self.reliability_gateway.execute_reliable_search(
                    query=retrieval_query[:2000],
                    tenant_id=str(request.tenant_id),
                    options=search_opts,
                    correlation_id=correlation_id,
                )
                reliable_degraded = bool(getattr(reliable_result, "is_degraded_fallback", False))
                if getattr(reliable_result, "is_zero_result_broadened", False):
                    retry_attempts += 1
                evidence_chunks = _to_ranked_evidence(reliable_result.candidates or [])
            else:
                # Ensure consistency by passing tenant_id to the RetrievalOrchestrator
                retrieval_result = await self.retrieval_orchestrator.execute_hybrid_search(
                    options=search_req,
                    tenant_id=str(request.tenant_id),
                    correlation_id=correlation_id,
                )
                evidence_chunks = (
                    retrieval_result.final_evidence
                    if retrieval_result and retrieval_result.final_evidence
                    else []
                )

            await self.event_dispatcher.dispatch(
                EventType.AI_WRAPPER_RETRIEVAL_COMPLETED,
                tenant_id=str(request.tenant_id),
                correlation_id=correlation_id,
                payload={"found": len(evidence_chunks)},
            )

            # Step 7 & 8: Optional Pre-Gen Confidence Gate (disabled by default until calibrated)
            import os
            if (
                os.getenv("ENABLE_PRE_GEN_CONFIDENCE_GATE", "false").lower() == "true"
                and evidence_chunks
            ):
                from backend.modules.confidence.schemas.confidence_dto import (
                    ConfidenceAction,
                    ConfidenceEvalRequestDTO,
                )
                from backend.modules.confidence.services.confidence_engine import ConfidenceEngine
                from backend.modules.confidence.services.contradiction_detector import (
                    ContradictionDetector,
                )
                from backend.modules.confidence.services.coverage_analyzer import CoverageAnalyzer
                from backend.modules.confidence.services.freshness_scorer import FreshnessScorer
                from backend.modules.reliability.schemas.reliability_dto import (
                    ReliableCandidateDTO,
                    ReliableRetrievalResultDTO,
                )

                conf_candidates = [
                    ReliableCandidateDTO(
                        chunk_id=str(c.chunk_id),
                        document_id=str(c.document_id),
                        document_version_id=str(c.document_version_id),
                        tenant_id=c.tenant_id,
                        content=c.content,
                        score=float(c.normalized_relevance_score if c.normalized_relevance_score is not None else c.rrf_score),
                        rank=c.final_rank,
                        metadata=c.metadata,
                    )
                    for c in evidence_chunks
                ]
                conf_engine = ConfidenceEngine(
                    CoverageAnalyzer(), ContradictionDetector(), FreshnessScorer()
                )
                conf_result = conf_engine.evaluate(
                    ConfidenceEvalRequestDTO(
                        query=request.query,
                        tenant_id=str(request.tenant_id),
                        correlation_id=correlation_id,
                        retrieval_result=ReliableRetrievalResultDTO(
                            query_text=retrieval_query[:2000],
                            tenant_id=str(request.tenant_id),
                            correlation_id=correlation_id,
                            candidates=conf_candidates,
                            is_degraded_fallback=reliable_degraded,
                        ),
                    )
                )
                if conf_result.action == ConfidenceAction.RETRY:
                    retry_attempts += 1
                    try:
                        retry_query = retrieval_query
                        rewrite_orch = getattr(self, "query_rewrite_orchestrator", None)
                        if rewrite_orch is not None:
                            try:
                                from backend.modules.query_rewrite.schemas.rewrite_dto import (
                                    RewriteRequestDTOv2,
                                    RewriteStrategy,
                                )
                                history_strs = [
                                    str(m.get("content", ""))
                                    for m in (request.conversation_history or [])
                                    if isinstance(m, dict) and m.get("content")
                                ]
                                rw_res = await rewrite_orch.rewrite(
                                    RewriteRequestDTOv2(
                                        original_query=retrieval_query,
                                        tenant_id=str(request.tenant_id),
                                        strategy_hint=RewriteStrategy.EXPANSION,
                                        conversation_history=history_strs,
                                    )
                                )
                                if getattr(rw_res, "rewritten_query", None):
                                    retry_query = rw_res.rewritten_query
                            except Exception as rw_exc:
                                logger.warning("Confidence retry rewrite failed", error=str(rw_exc))

                        if self.reliability_gateway is not None:
                            from backend.modules.reliability.schemas.reliability_dto import SearchOptionsDTO
                            retry_opts = SearchOptionsDTO(
                                query=retry_query[:2000],
                                top_k=8,
                                sla_budget_ms=5000.0,
                                enable_fallback=True,
                                enable_zero_result_recovery=True,
                            )
                            retry_rel = await self.reliability_gateway.execute_reliable_search(
                                query=retry_query[:2000],
                                tenant_id=str(request.tenant_id),
                                options=retry_opts,
                                correlation_id=correlation_id,
                            )
                            if retry_rel and retry_rel.candidates:
                                evidence_chunks = _to_ranked_evidence(retry_rel.candidates)
                        elif self.retrieval_orchestrator is not None:
                            retry_req = SearchRequestDTO(
                                query=retry_query[:2000],
                                top_k=8,
                            )
                            retry_res = await self.retrieval_orchestrator.execute_hybrid_search(
                                options=retry_req,
                                tenant_id=str(request.tenant_id),
                                correlation_id=correlation_id,
                            )
                            if retry_res and retry_res.final_evidence:
                                evidence_chunks = retry_res.final_evidence
                    except Exception as retry_exc:
                        logger.warning("Pre-gen confidence retry retrieval failed", error=str(retry_exc))
                elif conf_result.action == ConfidenceAction.ABORT:
                    evidence_chunks = []
                    safety_intervention = "ABORTED_LOW_CONFIDENCE"

            # Step 9 & 10: Generation
            await self.event_dispatcher.dispatch(
                EventType.AI_WRAPPER_GENERATION_STARTED,
                tenant_id=str(request.tenant_id),
                correlation_id=correlation_id,
                payload={}
            )

            from backend.modules.generation.schemas.generation_dto import PromptGuardrailConfigDTO
            guardrail_cfg = PromptGuardrailConfigDTO(
                custom_system_prompt=request.custom_system_prompt
            )

            gen_request = GenerationRequestDTOv2(
                query=request.query,
                evidence_chunks=evidence_chunks,
                correlation_id=correlation_id,
                tenant_id=str(request.tenant_id),
                workspace_id=request.workspace_id,
                conversation_history=request.conversation_history or [],
                stream=True,
                max_answer_tokens=request.max_answer_tokens or 1024,
                model=request.model,
                temperature=request.temperature if request.temperature is not None else 0.1,
                guardrail_config=guardrail_cfg,
            )

            # Step 9 & 10: Buffered Draft Generation + Post-Generation Validation & Bounded Correction
            has_evidence_before_gate = bool(evidence_chunks)

            async def _run_generation_pass(
                pass_req: GenerationRequestDTOv2,
                base_retries: int,
            ) -> tuple[list[AIWrapperStreamChunk], str | None, dict[str, Any]]:
                pass_chunks: list[AIWrapperStreamChunk] = []
                pass_intervention: str | None = safety_intervention
                pass_final_meta: dict[str, Any] = {
                    "stage": "generation",
                    "retry_attempts": base_retries,
                }
                async for chunk in self.streaming_generation.generate_stream(pass_req):
                    chunk_dict = chunk.model_dump()
                    chunk_dict.pop("wrapper_metadata", None)
                    chunk_dict.pop("namespace_used", None)
                    wrapper_meta: dict[str, Any] = {
                        "stage": "generation",
                        "retry_attempts": base_retries,
                    }
                    if chunk.wrapper_metadata:
                        wrapper_meta.update(chunk.wrapper_metadata)
                    effective_intervention = safety_intervention
                    if (
                        effective_intervention is None
                        and getattr(chunk, "is_final", False)
                        and has_evidence_before_gate
                        and not getattr(chunk, "is_fully_grounded", True)
                    ):
                        effective_intervention = "ABORTED_HALLUCINATION"
                    if effective_intervention:
                        wrapper_meta["safety_intervention"] = effective_intervention
                        pass_intervention = effective_intervention
                    if getattr(chunk, "is_final", False):
                        pass_final_meta = dict(wrapper_meta)
                    pass_chunks.append(
                        AIWrapperStreamChunk(
                            **chunk_dict,
                            namespace_used=binding.collection_name,
                            wrapper_metadata=wrapper_meta,
                        )
                    )
                return pass_chunks, pass_intervention, pass_final_meta

            buffered_chunks, terminal_intervention, final_meta = await _run_generation_pass(
                gen_request, retry_attempts
            )

            # Bounded Post-Generation Correction Lifecycle (Reflection + RetryController + Regeneration)
            correction_lifecycle: dict[str, Any] | None = None
            if (
                safety_intervention is None
                and has_evidence_before_gate
                and terminal_intervention == "ABORTED_HALLUCINATION"
            ):
                from backend.modules.retry.schemas.retry_dto import (
                    RetryAction,
                    RetryReason,
                    RetryRequestContextDTO,
                )
                from backend.modules.retry.services.retry_controller import RetryController

                max_corr = min(2, max(0, int(os.getenv("RAGUARD_MAX_CORRECTION_ATTEMPTS", "1"))))
                retry_ctrl = getattr(self, "retry_controller", None) or RetryController()
                attempts_executed = 0
                try:
                    for corr_attempt in range(1, max_corr + 1):
                        decision = await retry_ctrl.handle_retry(
                            RetryRequestContextDTO(
                                query_id=correlation_id,
                                tenant_id=str(request.tenant_id),
                                attempt_number=corr_attempt,
                                reason=RetryReason.LOW_CONFIDENCE,
                                last_confidence_score=min(
                                    100.0,
                                    max(0.0, float(final_meta.get("reliability_score", 0.0) or 0.0) * 100.0),
                                ),
                            )
                        )
                        if decision.action == RetryAction.ABORT:
                            correction_lifecycle = {
                                "initial_failure": "UNGROUNDED_DRAFT",
                                "strategy": "RETRY_ABORTED",
                                "attempts": attempts_executed,
                                "final_validation": "FAILED",
                                "reason_code": decision.reason_code,
                            }
                            break

                        attempts_executed = corr_attempt
                        strategy_used = "GROUNDED_REGENERATION"
                        revised_evidence = evidence_chunks
                        rewrite_orch = getattr(self, "query_rewrite_orchestrator", None)
                        if corr_attempt == 1 and rewrite_orch is not None:
                            try:
                                from backend.modules.query_rewrite.schemas.rewrite_dto import (
                                    RewriteRequestDTOv2,
                                    RewriteStrategy,
                                )
                                history_strs = [
                                    str(m.get("content", ""))
                                    for m in (request.conversation_history or [])
                                    if isinstance(m, dict) and m.get("content")
                                ]
                                rw_res = await rewrite_orch.rewrite(
                                    RewriteRequestDTOv2(
                                        original_query=retrieval_query,
                                        tenant_id=str(request.tenant_id),
                                        strategy_hint=RewriteStrategy.EXPANSION,
                                        conversation_history=history_strs,
                                    )
                                )
                                expanded_q = getattr(rw_res, "rewritten_query", None)
                                if expanded_q and expanded_q.strip() and expanded_q.strip() != retrieval_query.strip():
                                    if self.reliability_gateway is not None:
                                        from backend.modules.reliability.schemas.reliability_dto import (
                                            SearchOptionsDTO,
                                        )
                                        corr_rel = await self.reliability_gateway.execute_reliable_search(
                                            query=expanded_q[:2000],
                                            tenant_id=str(request.tenant_id),
                                            options=SearchOptionsDTO(
                                                query=expanded_q[:2000],
                                                top_k=6,
                                                sla_budget_ms=5000.0,
                                                enable_fallback=True,
                                                enable_zero_result_recovery=False,
                                            ),
                                            correlation_id=correlation_id,
                                        )
                                        if corr_rel and corr_rel.candidates:
                                            revised_evidence = _to_ranked_evidence(corr_rel.candidates)
                                            strategy_used = "QUERY_EXPANSION_AND_REGENERATION"
                            except Exception as corr_ret_exc:
                                logger.warning("Corrective re-retrieval skipped", error=str(corr_ret_exc))

                        correction_instruction = (
                            "CORRECTION PASS: The previous draft contained unsupported or uncited claims. "
                            "Cite every factual claim with exact [N] markers matching the provided evidence only, "
                            "preserve negations and numbers verbatim, and omit anything not directly supported."
                        )
                        base_sys = (request.custom_system_prompt or "").strip()
                        corr_sys = f"{base_sys}\n\n{correction_instruction}".strip()
                        corr_req = gen_request.model_copy(
                            update={
                                "evidence_chunks": revised_evidence,
                                "guardrail_config": PromptGuardrailConfigDTO(custom_system_prompt=corr_sys),
                            }
                        )
                        rev_chunks, rev_intervention, rev_final_meta = await _run_generation_pass(
                            corr_req, retry_attempts + corr_attempt
                        )
                        if rev_intervention is None:
                            retry_attempts += corr_attempt
                            correction_lifecycle = {
                                "initial_failure": "UNGROUNDED_DRAFT",
                                "strategy": strategy_used,
                                "attempts": corr_attempt,
                                "final_validation": "PASSED",
                            }
                            if rev_chunks and rev_chunks[-1].wrapper_metadata is not None:
                                rev_chunks[-1].wrapper_metadata["retry_attempts"] = retry_attempts
                                rev_chunks[-1].wrapper_metadata["correction_lifecycle"] = correction_lifecycle
                            buffered_chunks = rev_chunks
                            terminal_intervention = None
                            final_meta = rev_final_meta
                            break
                        else:
                            correction_lifecycle = {
                                "initial_failure": "UNGROUNDED_DRAFT",
                                "strategy": strategy_used,
                                "attempts": corr_attempt,
                                "final_validation": "FAILED",
                            }
                            final_meta = rev_final_meta
                    else:
                        retry_attempts += attempts_executed
                    if terminal_intervention is not None and correction_lifecycle and correction_lifecycle.get("strategy") == "RETRY_ABORTED":
                        retry_attempts += attempts_executed
                finally:
                    retry_ctrl.clear_history(correlation_id, tenant_id=str(request.tenant_id))

            if terminal_intervention in ("ABORTED_HALLUCINATION", "ABORTED_LOW_CONFIDENCE"):
                abstention_text = (
                    "I cannot answer this reliably because the available workspace evidence has insufficient confidence."
                    if terminal_intervention == "ABORTED_LOW_CONFIDENCE"
                    else "I cannot provide a verified answer from the available workspace documents because the generated response could not be grounded in the retrieved evidence."
                )
                aborted_meta = dict(final_meta)
                aborted_meta["stage"] = "validation_abort"
                aborted_meta["retry_attempts"] = retry_attempts
                aborted_meta["safety_intervention"] = terminal_intervention
                aborted_meta["aborted_ungrounded_draft"] = True
                if correction_lifecycle is not None:
                    aborted_meta["correction_lifecycle"] = correction_lifecycle
                aborted_meta.setdefault("reliability_score", 0.0)
                yield AIWrapperStreamChunk(
                    chunk_index=0,
                    text_delta=abstention_text,
                    citations_delta=[],
                    is_final=True,
                    correlation_id=correlation_id,
                    is_fully_grounded=False,
                    namespace_used=binding.collection_name,
                    wrapper_metadata=aborted_meta,
                )
            else:
                for validated_chunk in buffered_chunks:
                    yield validated_chunk

            # Step 11 & 12: Citation & Reliability (Calculated in chunks and accumulated by orchestrator downstream)

            # Step 13: Complete Event
            await self.event_dispatcher.dispatch(
                EventType.AI_WRAPPER_REQUEST_COMPLETED,
                tenant_id=str(request.tenant_id),
                correlation_id=correlation_id,
                payload={"latency_ms": (time.perf_counter() - start_time) * 1000}
            )

        except asyncio.CancelledError:
            await self.event_dispatcher.dispatch(
                EventType.AI_WRAPPER_REQUEST_CANCELLED,
                tenant_id=str(request.tenant_id),
                correlation_id=correlation_id,
                payload={}
            )
            raise
        except Exception as e:
            await self.event_dispatcher.dispatch(
                EventType.AI_WRAPPER_REQUEST_FAILED,
                tenant_id=str(request.tenant_id),
                correlation_id=correlation_id,
                payload={"error": str(e)}
            )
            logger.error("AI Wrapper Request Failed", error=str(e), correlation_id=correlation_id)
            raise
