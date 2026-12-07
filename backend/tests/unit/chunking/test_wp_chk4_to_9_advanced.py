"""Unit and integration tests for WP-CHK-4 through WP-CHK-9 advanced chunking capabilities."""

from __future__ import annotations

import io
import uuid
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.document.extractors.docx_extractor import DOCXExtractor
from backend.document.extractors.html_extractor import HtmlExtractor
from backend.modules.chunking.schemas.chunk import ChunkDTO
from backend.modules.chunking.strategies.base import (
    build_hierarchical_chunks,
    count_model_tokens,
)
from backend.modules.chunking.strategies.code import CodeChunkSplitter
from backend.modules.chunking.strategies.factory import SplitterStrategyFactory
from backend.modules.chunking.strategies.semantic import SemanticChunkSplitter
from backend.modules.chunking.strategies.sliding_window import SlidingWindowChunkSplitter
from backend.modules.retrieval.schemas.retrieval_dto import (
    CandidatePointDTO,
    RankedEvidenceDTO,
    SearchRequestDTO,
)
from backend.modules.retrieval.services.retrieval_service import RetrievalOrchestrator


# ── WP-CHK-4: Hierarchical Parent-Child & Retrieval Hydration ────────────────

def test_wp_chk4_build_hierarchical_chunks_and_indexability() -> None:
    """Parents are marked is_indexable=False; children are token-bounded and linked to parent_temp_id."""
    long_para = " ".join(f"Tokenized compliance sentence {i} enforces strict tenant isolation." for i in range(45))
    parents_in = [
        ChunkDTO(
            chunk_index=0,
            content=long_para,
            character_count=len(long_para),
            token_count=count_model_tokens(long_para, "all-MiniLM-L6-v2"),
            section_path=["# Policy", "## Isolation"],
            page_numbers=[1, 2],
        )
    ]
    out = build_hierarchical_chunks(
        parents_in,
        child_max_tokens=120,
        child_overlap_tokens=16,
        model_name="all-MiniLM-L6-v2",
        parent_max_tokens=750,
    )
    parents = [c for c in out if c.chunk_role == "parent"]
    children = [c for c in out if c.chunk_role == "child"]
    assert len(parents) == 1
    assert parents[0].is_indexable is False
    assert parents[0].temp_id == "parent_0"
    assert len(children) >= 3
    for ch in children:
        assert ch.is_indexable is True
        assert ch.parent_temp_id == "parent_0"
        assert ch.token_count <= 120
        assert ch.section_path == ["# Policy", "## Isolation"]


@pytest.mark.asyncio
async def test_wp_chk4_retrieval_parent_hydration_preserves_child_citations_and_tenant() -> None:
    """RetrievalService hydrates parent content while preserving child chunk_id/page_numbers and deduplicating shared parents."""
    tenant_id = str(uuid.uuid4())
    doc_id = uuid.uuid4()
    ver_id = uuid.uuid4()
    c1_id, c2_id, p_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()

    cand1 = CandidatePointDTO(
        chunk_id=c1_id,
        document_id=doc_id,
        document_version_id=ver_id,
        tenant_id=tenant_id,
        content="child snippet one",
        score=0.9,
        source="dense",
        rank=1,
        metadata={"page_numbers": [2], "section_path": ["# Architecture"], "title": "Arch Spec"},
    )
    cand2 = CandidatePointDTO(
        chunk_id=c2_id,
        document_id=doc_id,
        document_version_id=ver_id,
        tenant_id=tenant_id,
        content="child snippet two",
        score=0.8,
        source="dense",
        rank=2,
        metadata={"page_numbers": [3], "section_path": ["# Architecture"], "title": "Arch Spec"},
    )
    ev1 = RankedEvidenceDTO(
        chunk_id=c1_id,
        document_id=doc_id,
        document_version_id=ver_id,
        tenant_id=tenant_id,
        content="child snippet one",
        dense_rank=1,
        rrf_score=0.9,
        raw_rerank_score=2.0,
        normalized_relevance_score=0.88,
        final_rank=1,
        matched_sources=["dense"],
        metadata={"page_numbers": [2], "section_path": ["# Architecture"], "title": "Arch Spec"},
    )
    ev2 = RankedEvidenceDTO(
        chunk_id=c2_id,
        document_id=doc_id,
        document_version_id=ver_id,
        tenant_id=tenant_id,
        content="child snippet two",
        dense_rank=2,
        rrf_score=0.8,
        raw_rerank_score=1.5,
        normalized_relevance_score=0.82,
        final_rank=2,
        matched_sources=["dense"],
        metadata={"page_numbers": [3], "section_path": ["# Architecture"], "title": "Arch Spec"},
    )

    emb = AsyncMock()
    emb.embed_query = AsyncMock(return_value=[0.1] * 384)
    vec = AsyncMock()
    vec.search = AsyncMock(return_value=[cand1, cand2])
    sparse = AsyncMock()
    sparse.search = AsyncMock(return_value=[])
    reranker = AsyncMock()
    reranker.model_name = "mock-reranker"
    reranker.score_is_logit = True
    reranker.rerank = AsyncMock(return_value=[ev1, ev2])

    repo = AsyncMock()
    repo.validate_active_candidates = AsyncMock(
        return_value={(c1_id, doc_id, ver_id), (c2_id, doc_id, ver_id)}
    )
    repo.fetch_parent_chunks = AsyncMock(
        return_value={
            c1_id: (p_id, "FULL PARENT CONTEXT: child snippet one + child snippet two."),
            c2_id: (p_id, "FULL PARENT CONTEXT: child snippet one + child snippet two."),
        }
    )

    svc = RetrievalOrchestrator(
        embedding_provider=emb,
        vector_provider=vec,
        sparse_provider=sparse,
        reranker_provider=reranker,
        repository=repo,
    )
    res = await svc.execute_hybrid_search(
        SearchRequestDTO(query="architecture parent hydration", top_k=5),
        tenant_id=tenant_id,
    )
    repo.fetch_parent_chunks.assert_awaited_once()
    assert res.final_evidence[0].chunk_id == c1_id
    assert res.final_evidence[0].metadata["page_numbers"] == [2]
    assert res.final_evidence[0].content.startswith("FULL PARENT CONTEXT")
    assert res.final_evidence[0].metadata["parent_hydrated"] is True
    assert res.final_evidence[0].metadata["child_content"] == "child snippet one"
    # Second child sharing the same parent does not duplicate full parent text
    assert res.final_evidence[1].metadata["parent_deduplicated"] is True
    assert res.final_evidence[1].content == "child snippet two"


# ── WP-CHK-5: Semantic Chunking ─────────────────────────────────────────────

def test_wp_chk5_semantic_topic_shift_and_fallback() -> None:
    """SemanticChunkSplitter detects orthogonal topic shifts and falls back deterministically without embedder."""
    text = (
        "PostgreSQL enforces row-level security per workspace. "
        "Every tenant table requires an explicit tenant_id predicate. "
        "Qdrant stores 384-dimensional cosine vectors. "
        "Kubernetes pods autoscale based on CPU utilization. "
        "Horizontal pod autoscalers monitor container metrics."
    )

    def _fake_embed(windows: list[str]) -> list[list[float]]:
        vecs: list[list[float]] = []
        for w in windows:
            if "kubernetes" in w.lower() or "pod" in w.lower():
                vecs.append([0.0, 1.0, 0.0])
            else:
                vecs.append([1.0, 0.0, 0.0])
        return vecs

    sem = SemanticChunkSplitter(embed_fn=_fake_embed, breakpoint_percentile=25.0)
    chunks = sem.split_text(text, max_characters=500, overlap_characters=0)
    assert len(chunks) >= 2
    assert all(c.metadata_json.get("semantic_chunking") is True for c in chunks)
    assert all(c.metadata_json.get("semantic_fallback") is False for c in chunks)

    # Fallback when no local embedder is cached
    sem_no_emb = SemanticChunkSplitter(embed_fn=None)
    fb_chunks = sem_no_emb.split_text(text, max_characters=200, overlap_characters=0)
    assert len(fb_chunks) >= 1
    assert all(c.metadata_json.get("semantic_fallback") is True for c in fb_chunks)


# ── WP-CHK-6: Boundary-Aware Sliding Window ──────────────────────────────────

def test_wp_chk6_sliding_window_boundary_and_duplicate_suppression() -> None:
    """SlidingWindowChunkSplitter aligns on sentence boundaries and suppresses trailing near-duplicates."""
    sents = [f"Sentence number {i} validates boundary alignment cleanly." for i in range(12)]
    text = " ".join(sents)
    splitter = SlidingWindowChunkSplitter()
    chunks = splitter.split_text(text, max_characters=180, overlap_characters=60)
    assert len(chunks) >= 3
    contents = [c.content for c in chunks]
    assert len(contents) == len(set(contents))
    for c in chunks:
        assert c.content.endswith(".")
        assert c.metadata_json.get("sliding_window_boundary_aware") is True


# ── WP-CHK-7: Advanced Document Structure (HTML & DOCX) ─────────────────────

@pytest.mark.asyncio
async def test_wp_chk7_html_nested_lists_dl_and_table_caption() -> None:
    """HtmlExtractor preserves nested ul/ol, dl/dt/dd, table caption, and colspan."""
    html_bytes = b"""
    <html><body>
      <h1>System Architecture</h1>
      <ul>
        <li>Ingestion
          <ol>
            <li>Validation</li>
            <li>Normalization</li>
          </ol>
        </li>
        <li>Retrieval</li>
      </ul>
      <dl>
        <dt>RLS</dt>
        <dd>Row-Level Security enforced on all tenant tables.</dd>
      </dl>
      <table>
        <caption>Service Quotas</caption>
        <tr><th>Tier</th><th colspan="2">Limits</th></tr>
        <tr><td>Pro</td><td>100 req/m</td><td>50 MB</td></tr>
      </table>
    </body></html>
    """
    ext = HtmlExtractor()
    res = await ext.extract(io.BytesIO(html_bytes), "arch.html", "text/html")
    assert "- Ingestion" in res.text
    assert "  1. Validation" in res.text
    assert "  2. Normalization" in res.text
    assert "- **RLS**: Row-Level Security enforced on all tenant tables." in res.text
    assert "**Table: Service Quotas**" in res.text
    assert "| Tier | Limits |  |" in res.text

    # Even if trafilatura returns non-empty text, colspan/rowspan triggers structural lxml table expansion
    ext_mock = HtmlExtractor()
    ext_mock._extract_with_trafilatura = lambda _raw: ("Flattened table text", {})  # type: ignore[method-assign]
    res2 = await ext_mock.extract(io.BytesIO(html_bytes), "arch.html", "text/html")
    assert "| Tier | Limits |  |" in res2.text


@pytest.mark.asyncio
async def test_wp_chk7_docx_list_hierarchy() -> None:
    """DOCXExtractor preserves List Bullet and List Number styles alongside headings and tables."""
    import docx

    doc = docx.Document()
    doc.add_heading("Runbook", level=1)
    doc.add_paragraph("First bullet item", style="List Bullet")
    doc.add_paragraph("Nested bullet item", style="List Bullet 2")
    doc.add_paragraph("First numbered step", style="List Number")
    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)

    res = await DOCXExtractor().extract(buf, "runbook.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    assert "# Runbook" in res.text
    assert "- First bullet item" in res.text
    assert "  - Nested bullet item" in res.text
    assert "1. First numbered step" in res.text


# ── WP-CHK-8: AST-Based Code Chunking ────────────────────────────────────────

def test_wp_chk8_python_ast_js_ts_and_honest_fallbacks() -> None:
    """CodeChunkSplitter uses Python ast, JS/TS structural lexer, and honestly marks ast_parsed=False on fallback."""
    py_src = (
        "import os\n\n"
        "@staticmethod\n"
        "async def fetch_tenant(tid: str) -> str:\n"
        "    return tid.strip()\n\n"
        "class Engine:\n"
        "    def run(self) -> int:\n"
        "        '''Execute engine loop deterministically.'''\n"
        "        return 1\n"
        "    def stop(self) -> int:\n"
        "        '''Stop engine loop cleanly and release state.'''\n"
        "        return 0\n"
    )
    splitter = CodeChunkSplitter()
    py_chunks = splitter.split_text(py_src, max_characters=110, overlap_characters=0, base_metadata={"language": "python"})
    assert any(c.metadata_json.get("ast_parsed") is True and c.metadata_json.get("symbol_name") == "fetch_tenant" for c in py_chunks)
    assert any(c.metadata_json.get("has_decorators") is True for c in py_chunks)
    # Oversized class split along method boundaries
    assert any(c.metadata_json.get("symbol_name") == "Engine.run" for c in py_chunks)

    # Malformed Python -> honest ast_parsed=False fallback
    bad_py = "def broken(:\n    pass\n"
    bad_chunks = splitter.split_text(bad_py, max_characters=200, overlap_characters=0, base_metadata={"language": "python"})
    assert len(bad_chunks) >= 1
    assert all(c.metadata_json.get("ast_parsed") is False and c.metadata_json.get("fallback_reason") == "syntax_error" for c in bad_chunks)

    # TypeScript structural parsing
    ts_src = (
        "export interface TenantConfig {\n  id: string;\n  tier: number;\n}\n\n"
        "export async function resolveTenant(id: string): Promise<string> {\n  return id;\n}\n"
    )
    ts_chunks = splitter.split_text(ts_src, max_characters=200, overlap_characters=0, base_metadata={"filename": "tenant.ts"})
    assert any(
        c.metadata_json.get("structural_parsed") is True
        and c.metadata_json.get("ast_parsed") is False
        and c.metadata_json.get("parser_mode") == "js_ts_structural_lexer"
        and c.metadata_json.get("symbol_name") == "TenantConfig"
        for c in ts_chunks
    )
    assert any(c.metadata_json.get("symbol_name") == "resolveTenant" for c in ts_chunks)

    # Unsupported language -> honest fallback
    go_chunks = splitter.split_text("package main\nfunc main() {}\n", max_characters=200, overlap_characters=0, base_metadata={"mime_type": "text/x-go"})
    assert all(c.metadata_json.get("ast_parsed") is False and c.metadata_json.get("fallback_reason") == "unsupported_language" for c in go_chunks)


# ── WP-CHK-9: Adaptive Hybrid Orchestrator ───────────────────────────────────

def test_wp_chk9_hybrid_orchestrator_precedence() -> None:
    """HybridAdaptiveChunkSplitter deterministically selects optimal strategy by structure."""
    factory = SplitterStrategyFactory()
    hybrid = factory.get_splitter(strategy_name="hybrid")
    assert hybrid.strategy_info.id == "hybrid"

    md_chunks = hybrid.split_text("# H1\n\nBody.\n\n## H2\n\nMore body.\n", max_characters=500, overlap_characters=50)
    assert all(c.metadata_json.get("hybrid_selected_strategy") == "markdown" for c in md_chunks)

    code_chunks = hybrid.split_text("def a():\n    return 1\n\ndef b():\n    return 2\n", max_characters=500, overlap_characters=50)
    assert all(c.metadata_json.get("hybrid_selected_strategy") == "code" for c in code_chunks)
