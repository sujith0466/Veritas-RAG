"""Targeted regression tests for Findings F-01 through F-08 from Master Chunking Audit."""

import io
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.document.extractors.text_extractor import PlainTextExtractor
from backend.document.validators.mime_magic import validate_extension_and_mime
from backend.modules.chunking.schemas.chunk import StrategyDiscoveryDTO
from backend.modules.chunking.services.chunk_service import ChunkingService
from backend.modules.chunking.strategies.code import CodeChunkSplitter
from backend.modules.chunking.strategies.sentence import ParagraphChunkSplitter, SentenceChunkSplitter
from backend.modules.chunking.strategies.table import TableChunkSplitter


def test_f01_oversized_python_class_preserves_nested_class_and_trailing_attrs():
    src = (
        "class MegaService:\n"
        "    HEADER_CONST = 'alpha'\n\n"
        "    def step_one(self):\n"
        "        return 'step1_' + ('x' * 120)\n\n"
        "    class NestedConfig:\n"
        "        RETRY_LIMIT = 5\n\n"
        "    def step_two(self):\n"
        "        return 'step2_' + ('y' * 120)\n\n"
        "    TRAILING_ATTR = 'omega_preserved'\n"
    )
    chunks = CodeChunkSplitter().split_text(
        src, max_characters=160, overlap_characters=0, base_metadata={"filename": "mega.py"}
    )
    joined = "\n".join(c.content for c in chunks)
    assert "HEADER_CONST" in joined
    assert "def step_one" in joined
    assert "class NestedConfig" in joined
    assert "RETRY_LIMIT = 5" in joined
    assert "def step_two" in joined
    assert "TRAILING_ATTR = 'omega_preserved'" in joined


def test_f05_f06_code_import_prepending_and_js_multiline_template_literal():
    py_src = "import os\n\ndef get_cwd():\n    return os.getcwd()\n"
    py_chunks = CodeChunkSplitter().split_text(
        py_src, max_characters=500, overlap_characters=0, base_metadata={"filename": "mod.py"}
    )
    assert len(py_chunks) >= 1
    fn_chunk = next(c for c in py_chunks if c.metadata_json.get("symbol_name") == "get_cwd")
    assert fn_chunk.metadata_json.get("has_module_imports") is True
    assert "import os" in fn_chunk.content

    js_src = (
        "export function renderTpl(name) {\n"
        "  const msg = `hello\n"
        "  {\n"
        "    ${name}\n"
        "  }`;\n"
        "  return msg;\n"
        "}\n"
    )
    js_chunks = CodeChunkSplitter().split_text(
        js_src, max_characters=500, overlap_characters=0, base_metadata={"filename": "tpl.js"}
    )
    assert len(js_chunks) == 1
    meta = js_chunks[0].metadata_json
    assert meta.get("parser_mode") == "js_ts_structural_lexer"
    assert meta.get("ast_parsed") is False
    assert meta.get("structural_parsed") is True
    assert meta.get("symbol_name") == "renderTpl"


@pytest.mark.asyncio
async def test_f02_advertised_code_and_tsv_formats_validate_and_extract():
    for fname, mime, sample in [
        ("script.py", "text/x-python", b"def hello():\n    return 1\n"),
        ("app.js", "application/javascript", b"export function hi() { return 1; }\n"),
        ("types.ts", "application/typescript", b"export interface User { id: string; }\n"),
        ("data.tsv", "text/tab-separated-values", b"col1\tcol2\nval1\tval2\n"),
    ]:
        extracted = await PlainTextExtractor().extract(io.BytesIO(sample), fname, mime)
        assert extracted.text.strip() == sample.decode("utf-8").strip()
    ext, _ = validate_extension_and_mime("notes.md", "text/markdown", io.BytesIO(b"# Hi\n"))
    assert ext == ".md"


def test_f03_f07_sentence_abbreviations_unicode_cjk_and_paragraph_crlf():
    text = "Dr. Smith visited U.S. Capitol today. Émile arrived! こんにちは。次の文。"
    sent_chunks = SentenceChunkSplitter().split_text(text, max_characters=38, overlap_characters=0)
    assert not any(c.content.endswith("Dr.") for c in sent_chunks)
    assert not any(c.content.endswith("U.S.") for c in sent_chunks)
    joined = " ".join(c.content for c in sent_chunks)
    assert "Émile arrived!" in joined
    assert "こんにちは。" in joined
    assert "次の文。" in joined

    para_chunks = ParagraphChunkSplitter().split_text(
        "First paragraph.\r\n\r\nSecond paragraph.\n   \nThird paragraph.",
        max_characters=30,
        overlap_characters=0,
    )
    assert [c.content for c in para_chunks] == [
        "First paragraph.",
        "Second paragraph.",
        "Third paragraph.",
    ]


def test_f04_table_headerless_pipe_and_comma_containing_tsv():
    pipe_no_div = "| ColA | ColB |\n| val1 | val2 |\n| val3 | val4 |\n| val5 | val6 |"
    pipe_chunks = TableChunkSplitter().split_text(pipe_no_div, max_characters=55, overlap_characters=0)
    assert len(pipe_chunks) >= 2
    assert pipe_chunks[0].metadata_json.get("divider_row") is None
    assert "| val1 | val2 |" not in pipe_chunks[1].content

    tsv = "Name, Title\tRole\nAlice, Lead\tEngineer\nBob, Staff\tArchitect"
    tsv_chunks = TableChunkSplitter().split_text(
        tsv,
        max_characters=55,
        overlap_characters=0,
        base_metadata={"mime_type": "text/tab-separated-values"},
    )
    assert len(tsv_chunks) >= 2
    assert "\t" in tsv_chunks[0].metadata_json["header_row"]


@pytest.mark.asyncio
async def test_f08_hybrid_code_stays_flat_and_list_strategies_returns_discovery_dto(monkeypatch):
    monkeypatch.setenv("ENABLE_HYBRID_CHUNKING", "true")
    monkeypatch.setenv("ENABLE_HIERARCHICAL_CHUNKING", "true")
    service = ChunkingService(storage_provider=MagicMock())
    discovery = service.list_strategies()
    assert isinstance(discovery, StrategyDiscoveryDTO)
    assert "code" in [s.id for s in discovery.supported]
    assert "hybrid" in [s.id for s in discovery.supported]

    py_bytes = b"import os\n\ndef alpha():\n    return 'a' * 120\n\ndef beta():\n    return 'b' * 120\n"
    service.storage.object_exists = AsyncMock(return_value=True)
    service.storage.get_bytes = AsyncMock(return_value=py_bytes)
    service.validator.validate_chunks = MagicMock(return_value=[])
    captured = []

    class _DummyRepo:
        def __init__(self, _s):
            pass

        async def delete_chunks_by_version(self, *_a, **_kw):
            return 0

        async def get_chunks_by_version(self, *_a, **_kw):
            return []

        async def find_existing_chunks_by_hashes(self, *_a, **_kw):
            return {}

        async def batch_create_chunks(self, dtos, **_kw):
            captured.extend(dtos)
            return [SimpleNamespace(id=d.metadata_json.get("_id") or str(i), chunk_index=d.chunk_index, token_count=d.token_count, content_hash=d.content_hash) for i, d in enumerate(dtos)]

        async def link_chunk_chain(self, *_a, **_kw):
            return None

    import backend.modules.chunking.services.chunk_service as cs_mod
    monkeypatch.setattr(cs_mod, "DocumentChunkRepository", _DummyRepo)
    monkeypatch.setattr(cs_mod.ChunkProcessingContract, "verify", lambda *_a, **_kw: None)

    mock_session = AsyncMock()
    doc = SimpleNamespace(
        id="00000000-0000-0000-0000-000000000001",
        filename="mod.py",
        relative_path="mod.py",
        chunk_count=0,
        status="PROCESSED",
    )
    ver = SimpleNamespace(id="00000000-0000-0000-0000-000000000002", extracted_text_path="norm.txt", metadata_json={})
    r_doc = MagicMock()
    r_doc.scalar_one_or_none.return_value = doc
    r_ver = MagicMock()
    r_ver.scalar_one_or_none.return_value = ver
    mock_session.execute = AsyncMock(side_effect=[r_doc, r_ver])

    import uuid
    await service.chunk_document_version(
        tenant_id="tenant-f08",
        document_id=uuid.UUID(doc.id),
        version_id=uuid.UUID(ver.id),
        session=mock_session,
        strategy_override="hybrid",
        max_characters=200,
    )
    assert captured
    assert all(d.chunk_role == "flat" and d.is_indexable is True for d in captured)
