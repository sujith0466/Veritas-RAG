"""Pluggable local & optional ClamAV malware scanning abstraction (`VAL_005`).

Provides:
- `VirusScanner` ABC
- `CleanPassScanner` (explicitly restricted to dev/testing when enabled)
- `YaraXScanner` (in-process Rust YARA-X engine with singleton rule compilation)
- `OfficeDocumentAnalyzer` (`oletools`-backed VBA/DDE/OLE inspection with configurable macro policy)
- `PdfSecurityAnalyzer` (`pypdf`-backed bounded PDF active-content & corruption inspection)
- `CompositeDocumentScanner` (fail-closed orchestrator implementing `VirusScanner`)
- `ClamAVScanner` (retained optional `clamd` `zINSTREAM` TCP/Unix-socket scanner)
"""

from __future__ import annotations

from abc import ABC, abstractmethod
import asyncio
from concurrent.futures import ThreadPoolExecutor
import io
import os
from pathlib import Path
import re
import struct
import threading
from typing import Any, BinaryIO
import zipfile

from pypdf import PdfReader
from pypdf.errors import PdfReadError
from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject
import structlog
import yara_x

from backend.core.config import get_settings
from backend.document.schemas.errors import DocumentDomainException, DocumentErrorCode

logger = structlog.get_logger(__name__)

_DEFAULT_MAX_SCAN_BYTES = 100 * 1024 * 1024  # 100 MiB
_DEFAULT_CHUNK_SIZE = 65536
_DEFAULT_RULES_PATH = Path(__file__).resolve().parent / "rules" / "veritas_document_security.yar"

_OFFICE_EXTENSIONS = frozenset({".docx", ".doc", ".docm", ".xlsm", ".pptm", ".xlsb", ".rtf"})
_PDF_EXTENSIONS = frozenset({".pdf"})
_SUSPICIOUS_PDF_KEYS = frozenset(
    {
        "/JavaScript",
        "/JS",
        "/Launch",
        "/OpenAction",
        "/RichMedia",
        "/EmbeddedFiles",
        "/AA",
    }
)
_SUSPICIOUS_PDF_ACTIONS = frozenset({"/JavaScript", "/Launch"})
_DDE_REGEX = re.compile(rb"(DDEAUTO|ddeLink|DDE\s+\"[^\"]*(cmd|powershell|mshta|wscript|cscript))", re.IGNORECASE)

_EXECUTOR_LOCK = threading.Lock()
_SCAN_EXECUTOR: ThreadPoolExecutor | None = None

_YARA_CACHE_LOCK = threading.Lock()
_YARA_RULES_CACHE: dict[tuple[str, int, int], yara_x.Rules] = {}


def _get_scan_executor() -> ThreadPoolExecutor:
    """Return a bounded shared ThreadPoolExecutor for synchronous scanner workloads."""
    global _SCAN_EXECUTOR
    with _EXECUTOR_LOCK:
        if _SCAN_EXECUTOR is None:
            raw_workers = os.getenv("MALWARE_SCAN_MAX_WORKERS", "4").strip() or "4"
            try:
                max_workers = max(1, min(16, int(raw_workers)))
            except ValueError:
                max_workers = 4
            _SCAN_EXECUTOR = ThreadPoolExecutor(
                max_workers=max_workers,
                thread_name_prefix="raguard-scan",
            )
        return _SCAN_EXECUTOR


def _read_bounded_bytes(
    stream: BinaryIO,
    max_scan_bytes: int = _DEFAULT_MAX_SCAN_BYTES,
    chunk_size: int = _DEFAULT_CHUNK_SIZE,
) -> bytes:
    """Read stream up to `max_scan_bytes` in bounded chunks; raise VAL_001 if exceeded."""
    stream.seek(0)
    buf = bytearray()
    total = 0
    while True:
        chunk = stream.read(chunk_size)
        if not chunk:
            break
        total += len(chunk)
        if total > max_scan_bytes:
            raise DocumentDomainException(
                code=DocumentErrorCode.VAL_001,
                message="File exceeds maximum allowed malware scan size.",
                detail={"max_scan_bytes": max_scan_bytes},
            )
        buf.extend(chunk)
    return bytes(buf)


def _get_compiled_yara_rules(
    rules_path: Path | None = None,
    rules_source: str | None = None,
) -> yara_x.Rules:
    """Compile YARA-X rules once per path/mtime or explicit source; fail closed on error."""
    if rules_source is not None:
        if not rules_source.strip():
            raise DocumentDomainException(
                code=DocumentErrorCode.SYS_002,
                message="Malware scanner rules are empty.",
                detail={"scanner": "YaraXScanner"},
            )
        try:
            return yara_x.compile(rules_source)
        except Exception as exc:
            logger.error("Failed to compile inline YARA-X rules", error=type(exc).__name__)
            raise DocumentDomainException(
                code=DocumentErrorCode.SYS_002,
                message="Malware scanner rules failed to compile.",
                detail={"scanner": "YaraXScanner"},
            ) from exc

    target = rules_path or _DEFAULT_RULES_PATH
    try:
        stat = target.stat()
        if not target.is_file() or stat.st_size == 0:
            raise FileNotFoundError(str(target))
        cache_key = (str(target.resolve()), stat.st_mtime_ns, stat.st_size)
    except OSError as exc:
        logger.error("YARA-X rules file missing or unreadable", rules_path=str(target), error=type(exc).__name__)
        raise DocumentDomainException(
            code=DocumentErrorCode.SYS_002,
            message="Malware scanner ruleset is unavailable.",
            detail={"scanner": "YaraXScanner"},
        ) from exc

    with _YARA_CACHE_LOCK:
        cached = _YARA_RULES_CACHE.get(cache_key)
        if cached is not None:
            return cached
        try:
            source_text = target.read_text(encoding="utf-8")
            if not source_text.strip():
                raise ValueError("Empty ruleset")
            compiled = yara_x.compile(source_text)
        except Exception as exc:
            logger.error("YARA-X rules compilation failed", rules_path=str(target), error=type(exc).__name__)
            raise DocumentDomainException(
                code=DocumentErrorCode.SYS_002,
                message="Malware scanner ruleset is invalid.",
                detail={"scanner": "YaraXScanner"},
            ) from exc
        _YARA_RULES_CACHE.clear()
        _YARA_RULES_CACHE[cache_key] = compiled
        return compiled


class VirusScanner(ABC):
    """Abstract interface for document virus and malware scanning."""

    @abstractmethod
    async def scan(self, stream: BinaryIO, filename: str) -> bool:
        """Scan binary stream for malware (`VAL_005`).

        Returns True if clean. Raises DocumentDomainException on infection or failure.
        """
        ...


class CleanPassScanner(VirusScanner):
    """Local development and clean-pass scanner implementation."""

    async def scan(self, stream: BinaryIO, filename: str) -> bool:
        """Always passes cleanly (explicitly restricted to dev/testing environments)."""
        return True


class YaraXScanner(VirusScanner):
    """In-process YARA-X scanner compiled once per ruleset version."""

    def __init__(
        self,
        rules_path: Path | None = None,
        rules_source: str | None = None,
        scan_timeout: float = 15.0,
        max_scan_bytes: int = _DEFAULT_MAX_SCAN_BYTES,
    ) -> None:
        self.rules_path = rules_path or _DEFAULT_RULES_PATH
        self.rules_source = rules_source
        self.scan_timeout = scan_timeout
        self.max_scan_bytes = max_scan_bytes

    def _scan_bytes_sync(self, data: bytes, filename: str) -> bool:
        rules = _get_compiled_yara_rules(
            rules_path=self.rules_path if self.rules_source is None else None,
            rules_source=self.rules_source,
        )
        results = rules.scan(data)
        matching = list(getattr(results, "matching_rules", []))
        if matching:
            rule_ids = [getattr(r, "identifier", "unknown") for r in matching[:5]]
            logger.warning("YARA-X malware rule matched", filename=filename, matched_rules=rule_ids)
            raise DocumentDomainException(
                code=DocumentErrorCode.VAL_005,
                message="Security violation: Malware signature detected.",
                detail={"filename": filename, "scanner": "YaraXScanner"},
            )
        return True

    def _scan_stream_sync(self, stream: BinaryIO, filename: str) -> bool:
        data = _read_bounded_bytes(stream, max_scan_bytes=self.max_scan_bytes)
        return self._scan_bytes_sync(data, filename)

    async def scan(self, stream: BinaryIO, filename: str) -> bool:
        original_pos = stream.tell()
        try:
            loop = asyncio.get_running_loop()
            return await asyncio.wait_for(
                loop.run_in_executor(_get_scan_executor(), self._scan_stream_sync, stream, filename),
                timeout=self.scan_timeout,
            )
        except DocumentDomainException:
            raise
        except (TimeoutError, asyncio.TimeoutError) as exc:
            logger.error("YARA-X scan timed out", filename=filename)
            raise DocumentDomainException(
                code=DocumentErrorCode.SYS_002,
                message="Malware scan timed out.",
                detail={"filename": filename, "scanner": "YaraXScanner"},
            ) from exc
        except Exception as exc:
            logger.error("YARA-X scan failed", filename=filename, error=type(exc).__name__)
            raise DocumentDomainException(
                code=DocumentErrorCode.SYS_002,
                message="Malware scanner execution failed.",
                detail={"filename": filename, "scanner": "YaraXScanner"},
            ) from exc
        finally:
            try:
                stream.seek(original_pos)
            except Exception:
                pass


class OfficeDocumentAnalyzer(VirusScanner):
    """Static Office document inspector using `oletools` and OOXML structural checks."""

    def __init__(
        self,
        allow_benign_macros: bool | None = None,
        scan_timeout: float = 15.0,
        max_scan_bytes: int = _DEFAULT_MAX_SCAN_BYTES,
    ) -> None:
        if allow_benign_macros is None:
            allow_benign_macros = os.getenv("OFFICE_ALLOW_BENIGN_MACROS", "false").strip().lower() == "true"
        self.allow_benign_macros = allow_benign_macros
        self.scan_timeout = scan_timeout
        self.max_scan_bytes = max_scan_bytes

    @staticmethod
    def _is_office_candidate(filename: str, head: bytes) -> bool:
        ext = Path(filename or "").suffix.lower()
        if ext in _OFFICE_EXTENSIONS:
            return True
        if head.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
            return True
        return False

    def _inspect_sync(self, data: bytes, filename: str) -> bool:
        from oletools.olevba import VBA_Parser

        ext = Path(filename or "").suffix.lower()
        # 1. Verify OOXML zip structure & inspect DDE / embedded OLE objects
        if ext in {".docx", ".docm", ".xlsm", ".pptm"} or data.startswith(b"PK\x03\x04"):
            try:
                with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
                    infos = zf.infolist()
                    if len(infos) > 2000:
                        raise DocumentDomainException(
                            code=DocumentErrorCode.SYS_002,
                            message="Office archive exceeds maximum allowed entry count.",
                            detail={"filename": filename, "scanner": "OfficeDocumentAnalyzer"},
                        )
                    total_uncompressed = 0
                    max_cumulative_uncompressed = 100 * 1024 * 1024  # 100 MiB
                    for info in infos:
                        member = info.filename
                        lower_name = member.lower()
                        if "embeddings/" in lower_name or "oleobject" in lower_name:
                            logger.warning("Embedded OLE object detected in Office document", filename=filename, entry=member)
                            raise DocumentDomainException(
                                code=DocumentErrorCode.VAL_005,
                                message="Security violation: Embedded OLE objects are not permitted.",
                                detail={"filename": filename, "scanner": "OfficeDocumentAnalyzer"},
                            )
                        if info.file_size > max_cumulative_uncompressed:
                            raise DocumentDomainException(
                                code=DocumentErrorCode.SYS_002,
                                message="Office archive entry exceeds safe decompressed size limit.",
                                detail={"filename": filename, "scanner": "OfficeDocumentAnalyzer"},
                            )
                        if lower_name.endswith(".xml") or lower_name.endswith(".rels"):
                            overlap = b""
                            with zf.open(info, "r") as mf:
                                while True:
                                    chunk = mf.read(_DEFAULT_CHUNK_SIZE)
                                    if not chunk:
                                        break
                                    total_uncompressed += len(chunk)
                                    if total_uncompressed > max_cumulative_uncompressed:
                                        raise DocumentDomainException(
                                            code=DocumentErrorCode.SYS_002,
                                            message="Office archive exceeds safe cumulative decompressed size limit.",
                                            detail={"filename": filename, "scanner": "OfficeDocumentAnalyzer"},
                                        )
                                    window = overlap + chunk
                                    if _DDE_REGEX.search(window):
                                        logger.warning("DDE instruction detected in Office XML", filename=filename, entry=member)
                                        raise DocumentDomainException(
                                            code=DocumentErrorCode.VAL_005,
                                            message="Security violation: DDE active content detected.",
                                            detail={"filename": filename, "scanner": "OfficeDocumentAnalyzer"},
                                        )
                                    overlap = window[-256:]
            except DocumentDomainException:
                raise
            except (zipfile.BadZipFile, OSError, ValueError) as exc:
                logger.error("Malformed Office ZIP archive", filename=filename, error=type(exc).__name__)
                raise DocumentDomainException(
                    code=DocumentErrorCode.SYS_002,
                    message="Malware scan failed: malformed Office document.",
                    detail={"filename": filename, "scanner": "OfficeDocumentAnalyzer"},
                ) from exc

        # 2. Inspect VBA macros with explicit benign-macro policy
        vba_parser: VBA_Parser | None = None
        try:
            vba_parser = VBA_Parser(filename=filename, data=data)
            if vba_parser.detect_vba_macros():
                findings = list(vba_parser.analyze_macros() or [])
                has_risky_indicator = any(
                    str(kw_type).lower() in {"autoexec", "suspicious"}
                    for kw_type, _kw, _desc in findings
                )
                if has_risky_indicator or not self.allow_benign_macros:
                    logger.warning(
                        "Unsafe or disallowed VBA macro detected in Office document",
                        filename=filename,
                        risky_indicator=has_risky_indicator,
                        allow_benign_macros=self.allow_benign_macros,
                    )
                    raise DocumentDomainException(
                        code=DocumentErrorCode.VAL_005,
                        message="Security violation: Suspicious or disallowed Office macro detected.",
                        detail={"filename": filename, "scanner": "OfficeDocumentAnalyzer"},
                    )
        except DocumentDomainException:
            raise
        except Exception as exc:
            logger.error("Office VBA inspection failed", filename=filename, error=type(exc).__name__)
            raise DocumentDomainException(
                code=DocumentErrorCode.SYS_002,
                message="Malware scan failed during Office macro inspection.",
                detail={"filename": filename, "scanner": "OfficeDocumentAnalyzer"},
            ) from exc
        finally:
            if vba_parser is not None:
                try:
                    vba_parser.close()
                except Exception:
                    pass

        return True

    def _inspect_stream_sync(self, stream: BinaryIO, filename: str) -> bool:
        stream.seek(0)
        head = stream.read(16)
        if not self._is_office_candidate(filename, head):
            return True
        data = _read_bounded_bytes(stream, max_scan_bytes=self.max_scan_bytes)
        return self._inspect_sync(data, filename)

    async def scan(self, stream: BinaryIO, filename: str) -> bool:
        original_pos = stream.tell()
        try:
            loop = asyncio.get_running_loop()
            return await asyncio.wait_for(
                loop.run_in_executor(_get_scan_executor(), self._inspect_stream_sync, stream, filename),
                timeout=self.scan_timeout,
            )
        except DocumentDomainException:
            raise
        except (TimeoutError, asyncio.TimeoutError) as exc:
            logger.error("Office document scan timed out", filename=filename)
            raise DocumentDomainException(
                code=DocumentErrorCode.SYS_002,
                message="Office malware scan timed out.",
                detail={"filename": filename, "scanner": "OfficeDocumentAnalyzer"},
            ) from exc
        except Exception as exc:
            logger.error("Office document scan failed", filename=filename, error=type(exc).__name__)
            raise DocumentDomainException(
                code=DocumentErrorCode.SYS_002,
                message="Office malware scan failed.",
                detail={"filename": filename, "scanner": "OfficeDocumentAnalyzer"},
            ) from exc
        finally:
            try:
                stream.seek(original_pos)
            except Exception:
                pass


class PdfSecurityAnalyzer(VirusScanner):
    """Bounded structural PDF active-content & integrity inspector using `pypdf`."""

    def __init__(
        self,
        scan_timeout: float = 15.0,
        max_scan_bytes: int = _DEFAULT_MAX_SCAN_BYTES,
        max_objects: int = 10000,
        max_depth: int = 32,
    ) -> None:
        self.scan_timeout = scan_timeout
        self.max_scan_bytes = max_scan_bytes
        self.max_objects = max_objects
        self.max_depth = max_depth

    @staticmethod
    def _is_pdf_candidate(filename: str, head: bytes) -> bool:
        ext = Path(filename or "").suffix.lower()
        return ext in _PDF_EXTENSIONS or head.lstrip().startswith(b"%PDF-")

    def _inspect_sync(self, data: bytes, filename: str) -> bool:
        try:
            reader = PdfReader(io.BytesIO(data), strict=False)
            if reader.is_encrypted:
                logger.warning("Encrypted PDF rejected by security policy", filename=filename)
                raise DocumentDomainException(
                    code=DocumentErrorCode.VAL_005,
                    message="Security violation: Encrypted PDFs cannot be verified and are rejected.",
                    detail={"filename": filename, "scanner": "PdfSecurityAnalyzer"},
                )

            visited: set[tuple[int, int]] = set()
            nodes_inspected = 0
            stack: list[tuple[Any, int]] = [(reader.trailer, 0)]
            for page in reader.pages:
                stack.append((page, 0))

            while stack:
                obj, depth = stack.pop()
                if depth > self.max_depth:
                    raise DocumentDomainException(
                        code=DocumentErrorCode.SYS_002,
                        message="PDF structure exceeds maximum safe inspection depth.",
                        detail={"filename": filename, "scanner": "PdfSecurityAnalyzer"},
                    )
                nodes_inspected += 1
                if nodes_inspected > self.max_objects:
                    raise DocumentDomainException(
                        code=DocumentErrorCode.SYS_002,
                        message="PDF structure exceeds maximum safe object inspection budget.",
                        detail={"filename": filename, "scanner": "PdfSecurityAnalyzer"},
                    )

                if isinstance(obj, IndirectObject):
                    key = (obj.idnum, obj.generation)
                    if key in visited:
                        continue
                    visited.add(key)
                    obj = obj.get_object()

                if isinstance(obj, DictionaryObject):
                    for k, v in obj.items():
                        k_str = str(k)
                        if k_str in _SUSPICIOUS_PDF_KEYS:
                            logger.warning("Suspicious PDF active-content key detected", filename=filename, key=k_str)
                            raise DocumentDomainException(
                                code=DocumentErrorCode.VAL_005,
                                message="Security violation: Active PDF content is not permitted.",
                                detail={"filename": filename, "scanner": "PdfSecurityAnalyzer"},
                            )
                        if k_str in {"/S", "/Subtype"}:
                            v_resolved = v.get_object() if isinstance(v, IndirectObject) else v
                            if str(v_resolved) in _SUSPICIOUS_PDF_ACTIONS:
                                logger.warning("Suspicious PDF action subtype detected", filename=filename, action=str(v_resolved))
                                raise DocumentDomainException(
                                    code=DocumentErrorCode.VAL_005,
                                    message="Security violation: Active PDF action is not permitted.",
                                    detail={"filename": filename, "scanner": "PdfSecurityAnalyzer"},
                                )
                        if k_str != "/Parent":
                            stack.append((v, depth + 1))
                elif isinstance(obj, ArrayObject):
                    for item in obj:
                        stack.append((item, depth + 1))
        except DocumentDomainException:
            raise
        except (PdfReadError, ValueError, RecursionError, OSError, KeyError, IndexError) as exc:
            logger.error("Malformed or unreadable PDF rejected", filename=filename, error=type(exc).__name__)
            raise DocumentDomainException(
                code=DocumentErrorCode.SYS_002,
                message="Malware scan failed: malformed or unreadable PDF.",
                detail={"filename": filename, "scanner": "PdfSecurityAnalyzer"},
            ) from exc

        return True

    def _inspect_stream_sync(self, stream: BinaryIO, filename: str) -> bool:
        stream.seek(0)
        head = stream.read(16)
        if not self._is_pdf_candidate(filename, head):
            return True
        data = _read_bounded_bytes(stream, max_scan_bytes=self.max_scan_bytes)
        return self._inspect_sync(data, filename)

    async def scan(self, stream: BinaryIO, filename: str) -> bool:
        original_pos = stream.tell()
        try:
            loop = asyncio.get_running_loop()
            return await asyncio.wait_for(
                loop.run_in_executor(_get_scan_executor(), self._inspect_stream_sync, stream, filename),
                timeout=self.scan_timeout,
            )
        except DocumentDomainException:
            raise
        except (TimeoutError, asyncio.TimeoutError) as exc:
            logger.error("PDF security scan timed out", filename=filename)
            raise DocumentDomainException(
                code=DocumentErrorCode.SYS_002,
                message="PDF malware scan timed out.",
                detail={"filename": filename, "scanner": "PdfSecurityAnalyzer"},
            ) from exc
        except Exception as exc:
            logger.error("PDF security scan failed", filename=filename, error=type(exc).__name__)
            raise DocumentDomainException(
                code=DocumentErrorCode.SYS_002,
                message="PDF malware scan failed.",
                detail={"filename": filename, "scanner": "PdfSecurityAnalyzer"},
            ) from exc
        finally:
            try:
                stream.seek(original_pos)
            except Exception:
                pass


class ClamAVScanner(VirusScanner):
    """Optional ClamAV daemon (`clamd`) scanner over TCP or Unix socket using `zINSTREAM`."""

    def __init__(
        self,
        host: str = "clamav",
        port: int = 3310,
        unix_socket: str | None = None,
        connect_timeout: float = 5.0,
        scan_timeout: float = 30.0,
        max_scan_bytes: int = _DEFAULT_MAX_SCAN_BYTES,
        chunk_size: int = _DEFAULT_CHUNK_SIZE,
    ) -> None:
        self.host = host
        self.port = port
        self.unix_socket = unix_socket
        self.connect_timeout = connect_timeout
        self.scan_timeout = scan_timeout
        self.max_scan_bytes = max_scan_bytes
        self.chunk_size = chunk_size

    async def _open_stream(self) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        if self.unix_socket:
            open_unix = getattr(asyncio, "open_unix_connection", None)
            if open_unix is None:
                raise OSError("Unix domain sockets are not supported on this platform")
            return await asyncio.wait_for(
                open_unix(self.unix_socket),
                timeout=self.connect_timeout,
            )
        return await asyncio.wait_for(
            asyncio.open_connection(self.host, self.port),
            timeout=self.connect_timeout,
        )

    @staticmethod
    def _parse_clamd_response(raw_response: bytes, filename: str) -> bool:
        decoded = raw_response.rstrip(b"\x00 \r\n").decode("utf-8", errors="replace").strip()
        if not decoded:
            raise DocumentDomainException(
                code=DocumentErrorCode.SYS_002,
                message="Malware scanner returned an empty response.",
                detail={"filename": filename, "scanner": "ClamAVScanner"},
            )
        if decoded.endswith("FOUND"):
            logger.warning("Malware signature detected during upload scan", filename=filename)
            raise DocumentDomainException(
                code=DocumentErrorCode.VAL_005,
                message="Security violation: Malware signature detected.",
                detail={"filename": filename, "scanner": "ClamAVScanner"},
            )
        if decoded == "OK" or decoded.endswith(": OK"):
            return True
        raise DocumentDomainException(
            code=DocumentErrorCode.SYS_002,
            message="Malware scanner returned an indeterminate response.",
            detail={"filename": filename, "scanner": "ClamAVScanner"},
        )

    async def scan(self, stream: BinaryIO, filename: str) -> bool:
        """Stream file contents to `clamd` via `zINSTREAM` and fail closed on any error."""
        original_pos = stream.tell()
        writer: asyncio.StreamWriter | None = None
        try:
            stream.seek(0)
            try:
                reader, writer = await self._open_stream()
            except (OSError, TimeoutError, asyncio.TimeoutError) as exc:
                logger.error("ClamAV daemon unavailable during connect", filename=filename, error=type(exc).__name__)
                raise DocumentDomainException(
                    code=DocumentErrorCode.SYS_002,
                    message="Malware scanner is unavailable.",
                    detail={"filename": filename, "scanner": "ClamAVScanner"},
                ) from exc

            try:
                writer.write(b"zINSTREAM\x00")
                total_bytes = 0
                while True:
                    chunk = stream.read(self.chunk_size)
                    if not chunk:
                        break
                    total_bytes += len(chunk)
                    if total_bytes > self.max_scan_bytes:
                        raise DocumentDomainException(
                            code=DocumentErrorCode.VAL_001,
                            message="File exceeds maximum allowed malware scan size.",
                            detail={"filename": filename, "scanner": "ClamAVScanner"},
                        )
                    writer.write(struct.pack("!I", len(chunk)))
                    writer.write(chunk)
                writer.write(b"\x00\x00\x00\x00")
                await asyncio.wait_for(writer.drain(), timeout=self.scan_timeout)
                raw_response = await asyncio.wait_for(reader.read(4096), timeout=self.scan_timeout)
            except DocumentDomainException:
                raise
            except (OSError, TimeoutError, asyncio.TimeoutError) as exc:
                logger.error("ClamAV scan failed or timed out", filename=filename, error=type(exc).__name__)
                raise DocumentDomainException(
                    code=DocumentErrorCode.SYS_002,
                    message="Malware scan failed or timed out.",
                    detail={"filename": filename, "scanner": "ClamAVScanner"},
                ) from exc

            return self._parse_clamd_response(raw_response, filename)
        finally:
            try:
                stream.seek(original_pos)
            except Exception:
                pass
            if writer is not None:
                try:
                    writer.close()
                    await writer.wait_closed()
                except Exception:
                    pass


class CompositeDocumentScanner(VirusScanner):
    """Fail-closed composite local malware scanner (YARA-X + Office + PDF + optional ClamAV)."""

    def __init__(
        self,
        scanners: list[VirusScanner] | None = None,
        max_scan_bytes: int = _DEFAULT_MAX_SCAN_BYTES,
        include_clamav: bool = False,
        clamav_scanner: ClamAVScanner | None = None,
    ) -> None:
        self.max_scan_bytes = max_scan_bytes
        if scanners is not None:
            self.scanners = list(scanners)
        else:
            self.scanners = [
                YaraXScanner(max_scan_bytes=max_scan_bytes),
                OfficeDocumentAnalyzer(max_scan_bytes=max_scan_bytes),
                PdfSecurityAnalyzer(max_scan_bytes=max_scan_bytes),
            ]
            if include_clamav or clamav_scanner is not None:
                self.scanners.append(clamav_scanner or _build_clamav_scanner(max_scan_bytes=max_scan_bytes))

    def _check_max_size_sync(self, stream: BinaryIO, filename: str) -> None:
        stream.seek(0)
        total = 0
        while True:
            chunk = stream.read(_DEFAULT_CHUNK_SIZE)
            if not chunk:
                break
            total += len(chunk)
            if total > self.max_scan_bytes:
                raise DocumentDomainException(
                    code=DocumentErrorCode.VAL_001,
                    message="File exceeds maximum allowed malware scan size.",
                    detail={"filename": filename, "scanner": "CompositeDocumentScanner"},
                )

    async def scan(self, stream: BinaryIO, filename: str) -> bool:
        original_pos = stream.tell()
        try:
            # Fail fast on size cap in bounded executor before invoking component scanners
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(_get_scan_executor(), self._check_max_size_sync, stream, filename)

            for scanner in self.scanners:
                stream.seek(0)
                result = await scanner.scan(stream, filename)
                if result is not True:
                    raise DocumentDomainException(
                        code=DocumentErrorCode.SYS_002,
                        message="Malware scanner returned an indeterminate result.",
                        detail={"filename": filename, "scanner": type(scanner).__name__},
                    )
            return True
        except DocumentDomainException:
            raise
        except Exception as exc:
            logger.error("Composite malware scan failed unexpectedly", filename=filename, error=type(exc).__name__)
            raise DocumentDomainException(
                code=DocumentErrorCode.SYS_002,
                message="Malware scanner execution failed.",
                detail={"filename": filename, "scanner": "CompositeDocumentScanner"},
            ) from exc
        finally:
            try:
                stream.seek(original_pos)
            except Exception:
                pass


def _build_clamav_scanner(max_scan_bytes: int = _DEFAULT_MAX_SCAN_BYTES) -> ClamAVScanner:
    host = os.getenv("CLAMAV_HOST", "clamav").strip() or "clamav"
    port = int(os.getenv("CLAMAV_PORT", "3310"))
    unix_socket = os.getenv("CLAMAV_SOCKET", "").strip() or None
    return ClamAVScanner(host=host, port=port, unix_socket=unix_socket, max_scan_bytes=max_scan_bytes)


def _is_production_like_env(app_settings: Any) -> bool:
    if hasattr(app_settings, "is_production_like") and isinstance(
        getattr(app_settings, "is_production_like", None), bool
    ):
        return bool(app_settings.is_production_like)
    raw_env = str(getattr(app_settings, "environment", "development")).strip().lower()
    return raw_env in {"production", "prod", "staging"}


def get_virus_scanner() -> VirusScanner:
    """Resolve the active VirusScanner.

    Production and staging (`production`, `prod`, `staging`) always fail closed to
    `CompositeDocumentScanner` (optionally including `ClamAVScanner` when `CLAMAV_ENABLED=true`,
    or `ClamAVScanner` only if `MALWARE_SCANNER_MODE=clamav`).
    `CleanPassScanner` is permitted only in development/testing when local/ClamAV scanning
    is not explicitly enabled.
    """
    settings = get_settings()
    prod_like = _is_production_like_env(settings.app)
    mode = os.getenv("MALWARE_SCANNER_MODE", "").strip().lower()
    clamav_enabled = os.getenv("CLAMAV_ENABLED", "").strip().lower() == "true"
    local_enabled = os.getenv("LOCAL_SCANNER_ENABLED", "").strip().lower() == "true"

    if prod_like:
        if mode == "clamav":
            return _build_clamav_scanner()
        return CompositeDocumentScanner(include_clamav=clamav_enabled)

    if mode in {"composite", "hybrid"} or local_enabled:
        return CompositeDocumentScanner(include_clamav=(clamav_enabled or mode == "hybrid"))
    if mode == "clamav" or clamav_enabled:
        return _build_clamav_scanner()

    return CleanPassScanner()
