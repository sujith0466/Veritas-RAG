"""AST-Based and Structure-Aware Source Code Chunk Splitter (`code`).

Supports:
- Python via standard-library `ast` (`FunctionDef`, `AsyncFunctionDef`, `ClassDef`, decorators, imports).
- JavaScript and TypeScript via deterministic string/comment/brace-aware structural parsing.
- Unsupported or malformed source code via deterministic `RecursiveChunkSplitter` fallback
  with `ast_parsed=False` explicitly recorded in metadata.
"""

from __future__ import annotations

import ast
import re
from typing import Any

from backend.modules.chunking.schemas.chunk import ChunkDTO, StrategyInfoDTO

from .base import BaseChunkSplitter, estimate_token_count
from .recursive import RecursiveChunkSplitter

_PY_DEF_RE = re.compile(r"^\s*(?:async\s+def|def|class)\s+[A-Za-z_]\w*", re.MULTILINE)
_TS_HINT_RE = re.compile(
    r"^\s*(?:export\s+)?(?:interface|type\s+\w+\s*=|enum)\s+\w+|:\s*(?:string|number|boolean|Promise<)",
    re.MULTILINE,
)
_JS_DEF_RE = re.compile(
    r"^\s*(?:export\s+(?:default\s+)?)?(?:async\s+)?(?:function\s+[A-Za-z_$][\w$]*|class\s+[A-Za-z_$][\w$]*|(?:const|let|var)\s+[A-Za-z_$][\w$]*\s*=\s*(?:async\s*)?\([^)]*\)\s*=>)",
    re.MULTILINE,
)
_JS_TS_DECL_LINE_RE = re.compile(
    r"^\s*(?:export\s+(?:default\s+)?)?(?:abstract\s+)?(?:async\s+)?(?:(class|interface|function)\s+([A-Za-z_$][\w$]*)|(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>|(type)\s+([A-Za-z_$][\w$]*)\s*=\s*\{)"
)


def _detect_code_language(text: str, base_meta: dict[str, Any]) -> str:
    """Infer programming language from metadata or deterministic syntax cues."""
    lang = str(base_meta.get("language") or "").strip().lower()
    if lang in {"python", "py", "javascript", "js", "typescript", "ts"}:
        return {"py": "python", "js": "javascript", "ts": "typescript"}.get(lang, lang)

    rel_path = str(base_meta.get("relative_path") or base_meta.get("filename") or "").lower()
    if rel_path.endswith(".py"):
        return "python"
    if rel_path.endswith((".ts", ".tsx")):
        return "typescript"
    if rel_path.endswith((".js", ".jsx", ".mjs", ".cjs")):
        return "javascript"

    mime = str(base_meta.get("mime_type") or "").lower()
    if "python" in mime:
        return "python"
    if "typescript" in mime:
        return "typescript"
    if "javascript" in mime:
        return "javascript"
    if "json" in mime:
        return "json"

    if _PY_DEF_RE.search(text):
        return "python"
    if _TS_HINT_RE.search(text):
        return "typescript"
    if _JS_DEF_RE.search(text):
        return "javascript"
    return "unknown"


class CodeChunkSplitter(BaseChunkSplitter):
    """AST-based code splitter for Python, JS/TS structural lexer, and safe recursive fallback."""

    BLOCK_SEPARATORS = [
        "\nclass ",
        "\ndef ",
        "\nasync def ",
        "\nfunction ",
        "\nexport class ",
        "\nexport function ",
        "\n// ",
        "\n# ",
        "\n\n",
        "\n",
    ]

    @property
    def strategy_info(self) -> StrategyInfoDTO:
        return StrategyInfoDTO(
            id="code",
            display_name="AST & Structure Code",
            description="Splits Python via stdlib AST, JS/TS via structural block parsing, and falls back deterministically for unsupported or malformed code.",
            status="supported",
            supported_mime_types=[
                "application/x-python",
                "text/x-python",
                "application/javascript",
                "text/javascript",
                "application/typescript",
                "text/typescript",
                "application/json",
                "text/x-go",
                "text/x-sql",
            ],
            default_max_characters=1500,
            default_overlap_characters=200,
        )

    def _fallback_recursive(
        self,
        text: str,
        max_characters: int,
        overlap_characters: int,
        base_meta: dict[str, Any],
        language: str,
        fallback_reason: str,
    ) -> list[ChunkDTO]:
        recursive_code = RecursiveChunkSplitter(separators=self.BLOCK_SEPARATORS)
        raw_dtos = recursive_code.split_text(
            text, max_characters, overlap_characters, base_meta
        )
        for dto in raw_dtos:
            dto.metadata_json["is_code_block"] = True
            dto.metadata_json["ast_parsed"] = False
            dto.metadata_json["language"] = language
            dto.metadata_json["fallback_reason"] = fallback_reason
            head = dto.content[:80]
            if any(kw in head for kw in ("class ", "def ", "async def ", "function ", "export ")):
                dto.metadata_json["has_definition"] = True
        return raw_dtos

    def _emit_segment_or_split(
        self,
        content: str,
        max_characters: int,
        overlap_characters: int,
        meta: dict[str, Any],
        out: list[ChunkDTO],
    ) -> None:
        cleaned = content.strip()
        if not cleaned:
            return
        if len(cleaned) <= max_characters:
            out.append(
                ChunkDTO(
                    chunk_index=len(out),
                    content=cleaned,
                    character_count=len(cleaned),
                    token_count=estimate_token_count(cleaned),
                    metadata_json=dict(meta),
                )
            )
            return
        sub_splitter = RecursiveChunkSplitter(separators=self.BLOCK_SEPARATORS)
        for sub in sub_splitter.split_text(cleaned, max_characters, overlap_characters, meta):
            sub.chunk_index = len(out)
            out.append(sub)

    def _split_python_ast(
        self,
        text: str,
        max_characters: int,
        overlap_characters: int,
        base_meta: dict[str, Any],
    ) -> list[ChunkDTO] | None:
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return None

        lines = text.splitlines()
        if not lines:
            return []

        import_lines: list[str] = []
        for node in tree.body:
            if isinstance(node, (ast.Import, ast.ImportFrom)) and node.end_lineno:
                import_lines.extend(lines[node.lineno - 1 : node.end_lineno])
        import_context = "\n".join(import_lines).strip()
        if len(import_context) > max(120, max_characters // 4):
            import_context = ""

        dtos: list[ChunkDTO] = []
        cursor_line = 1  # 1-indexed inclusive

        def _flush_gap(up_to_line: int) -> None:
            nonlocal cursor_line
            if up_to_line > cursor_line:
                gap = "\n".join(lines[cursor_line - 1 : up_to_line - 1]).strip()
                if gap:
                    gap_meta = {
                        **base_meta,
                        "is_code_block": True,
                        "ast_parsed": True,
                        "language": "python",
                        "symbol_type": "module_scope",
                    }
                    self._emit_segment_or_split(
                        gap, max_characters, overlap_characters, gap_meta, dtos
                    )
            cursor_line = max(cursor_line, up_to_line)

        for node in tree.body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            decs = getattr(node, "decorator_list", []) or []
            start_line = min([node.lineno, *(d.lineno for d in decs)])
            end_line = getattr(node, "end_lineno", None) or node.lineno
            _flush_gap(start_line)

            block_text = "\n".join(lines[start_line - 1 : end_line]).strip()
            sym_type = (
                "class"
                if isinstance(node, ast.ClassDef)
                else ("async_function" if isinstance(node, ast.AsyncFunctionDef) else "function")
            )
            sym_meta = {
                **base_meta,
                "is_code_block": True,
                "ast_parsed": True,
                "language": "python",
                "symbol_name": node.name,
                "symbol_type": sym_type,
                "has_decorators": bool(decs),
                "has_definition": True,
            }

            if (
                isinstance(node, ast.ClassDef)
                and len(block_text) > max_characters
                and any(
                    isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
                    for m in node.body
                )
            ):
                # Split oversized class in source order preserving header, methods, nested classes, and class attributes
                methods = [
                    m
                    for m in node.body
                    if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
                ]
                first_m_decs = getattr(methods[0], "decorator_list", []) or []
                first_m_start = min([methods[0].lineno, *(d.lineno for d in first_m_decs)])
                class_header = "\n".join(lines[start_line - 1 : first_m_start - 1]).strip()
                if class_header:
                    self._emit_segment_or_split(
                        class_header, max_characters, overlap_characters, sym_meta, dtos
                    )
                cls_cursor = first_m_start
                for m in methods:
                    m_decs = getattr(m, "decorator_list", []) or []
                    m_start = min([m.lineno, *(d.lineno for d in m_decs)])
                    m_end = getattr(m, "end_lineno", None) or m.lineno
                    if m_start > cls_cursor:
                        body_gap = "\n".join(lines[cls_cursor - 1 : m_start - 1]).strip()
                        if body_gap:
                            gap_meta = {
                                **sym_meta,
                                "symbol_name": f"{node.name}.__body__",
                                "symbol_type": "class_body",
                                "parent_symbol": node.name,
                                "has_decorators": False,
                            }
                            self._emit_segment_or_split(
                                body_gap, max_characters, overlap_characters, gap_meta, dtos
                            )
                    m_text = "\n".join(lines[m_start - 1 : m_end]).strip()
                    m_meta = {
                        **sym_meta,
                        "symbol_name": f"{node.name}.{m.name}",
                        "symbol_type": "method",
                        "parent_symbol": node.name,
                        "has_decorators": bool(m_decs),
                    }
                    self._emit_segment_or_split(
                        m_text, max_characters, overlap_characters, m_meta, dtos
                    )
                    cls_cursor = max(cls_cursor, m_end + 1)
                if cls_cursor <= end_line:
                    tail_body = "\n".join(lines[cls_cursor - 1 : end_line]).strip()
                    if tail_body:
                        tail_meta = {
                            **sym_meta,
                            "symbol_name": f"{node.name}.__body__",
                            "symbol_type": "class_body",
                            "parent_symbol": node.name,
                            "has_decorators": False,
                        }
                        self._emit_segment_or_split(
                            tail_body, max_characters, overlap_characters, tail_meta, dtos
                        )
            else:
                if import_context and len(import_context) + len(block_text) + 2 <= max_characters:
                    block_text = f"{import_context}\n\n{block_text}"
                    sym_meta["has_module_imports"] = True
                self._emit_segment_or_split(
                    block_text, max_characters, overlap_characters, sym_meta, dtos
                )

            cursor_line = end_line + 1

        _flush_gap(len(lines) + 1)
        return dtos

    def _split_js_ts_structural(
        self,
        text: str,
        language: str,
        max_characters: int,
        overlap_characters: int,
        base_meta: dict[str, Any],
    ) -> list[ChunkDTO] | None:
        """Deterministic brace/string/comment-aware structural splitter for JS/TS."""
        lines = text.splitlines()
        if not lines:
            return []

        # Track brace balance across lines ignoring strings, template literals, and comments
        line_deltas: list[tuple[int, int]] = []  # (min_depth_seen, end_depth)
        depth = 0
        in_block_comment = False
        in_template_str = False
        for ln in lines:
            i = 0
            n = len(ln)
            in_str: str | None = "`" if in_template_str else None
            min_d = depth
            while i < n:
                ch = ln[i]
                nxt = ln[i + 1] if i + 1 < n else ""
                if in_block_comment:
                    if ch == "*" and nxt == "/":
                        in_block_comment = False
                        i += 2
                        continue
                    i += 1
                    continue
                if in_str is not None:
                    if ch == "\\":
                        i += 2
                        continue
                    if ch == in_str:
                        if in_str == "`":
                            in_template_str = False
                        in_str = None
                    i += 1
                    continue
                if ch == "/" and nxt == "/":
                    break
                if ch == "/" and nxt == "*":
                    in_block_comment = True
                    i += 2
                    continue
                if ch in ("'", '"', "`"):
                    in_str = ch
                    if ch == "`":
                        in_template_str = True
                    i += 1
                    continue
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth < 0:
                        return None  # Malformed/unbalanced braces -> fallback
                    min_d = min(min_d, depth)
                i += 1
            line_deltas.append((min_d, depth))

        if depth != 0 or in_block_comment or in_template_str:
            return None  # Unclosed brace/comment/template -> fallback

        dtos: list[ChunkDTO] = []
        i = 0
        gap_buf: list[str] = []

        def _flush_js_gap() -> None:
            if not gap_buf:
                return
            gap_txt = "\n".join(gap_buf).strip()
            gap_buf.clear()
            if gap_txt:
                meta = {
                    **base_meta,
                    "is_code_block": True,
                    "ast_parsed": False,
                    "structural_parsed": True,
                    "parser_mode": "js_ts_structural_lexer",
                    "language": language,
                    "symbol_type": "module_scope",
                }
                self._emit_segment_or_split(
                    gap_txt, max_characters, overlap_characters, meta, dtos
                )

        while i < len(lines):
            # Capture leading decorators (@Component, @Injectable, etc.)
            dec_start = i
            while i < len(lines) and lines[i].lstrip().startswith("@"):
                i += 1
            has_decs = i > dec_start
            if i >= len(lines):
                gap_buf.extend(lines[dec_start:])
                break

            match = _JS_TS_DECL_LINE_RE.match(lines[i])
            base_depth = line_deltas[i - 1][1] if i > 0 else 0
            if match and base_depth == 0:
                _flush_js_gap()
                sym_kind = match.group(1) or match.group(4) or "function"
                sym_name = match.group(2) or match.group(3) or match.group(5) or "anonymous"
                block_start = dec_start if has_decs else i
                # Find end line where depth returns to 0 after opening brace
                j = i
                saw_open = "{" in lines[j]
                while j < len(lines):
                    if "{" in lines[j]:
                        saw_open = True
                    if saw_open and line_deltas[j][1] == 0:
                        break
                    j += 1
                block_text = "\n".join(lines[block_start : min(len(lines), j + 1)]).strip()
                meta = {
                    **base_meta,
                    "is_code_block": True,
                    "ast_parsed": False,
                    "structural_parsed": True,
                    "parser_mode": "js_ts_structural_lexer",
                    "language": language,
                    "symbol_name": sym_name,
                    "symbol_type": sym_kind,
                    "has_decorators": has_decs,
                    "has_definition": True,
                }
                self._emit_segment_or_split(
                    block_text, max_characters, overlap_characters, meta, dtos
                )
                i = j + 1
                continue

            if has_decs:
                gap_buf.extend(lines[dec_start:i])
            gap_buf.append(lines[i])
            i += 1

        _flush_js_gap()
        return dtos

    def split_text(
        self,
        text: str,
        max_characters: int = 1500,
        overlap_characters: int = 200,
        base_metadata: dict[str, Any] | None = None,
    ) -> list[ChunkDTO]:
        if not text or not text.strip():
            return []

        base_meta = dict(base_metadata or {})
        language = _detect_code_language(text, base_meta)

        if language == "python":
            parsed = self._split_python_ast(
                text, max_characters, overlap_characters, base_meta
            )
            if parsed is not None:
                return parsed
            return self._fallback_recursive(
                text, max_characters, overlap_characters, base_meta, "python", "syntax_error"
            )

        if language in {"javascript", "typescript"}:
            parsed = self._split_js_ts_structural(
                text, language, max_characters, overlap_characters, base_meta
            )
            if parsed is not None:
                return parsed
            return self._fallback_recursive(
                text, max_characters, overlap_characters, base_meta, language, "malformed_braces"
            )

        return self._fallback_recursive(
            text, max_characters, overlap_characters, base_meta, language, "unsupported_language"
        )


ASTCodeChunkSplitter = CodeChunkSplitter
