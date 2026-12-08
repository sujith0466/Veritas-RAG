"""Pluggable virus scanning abstraction (`VAL_005`).

Provides an abstract interface for malware checks during upload validation,
an explicit dev/test bypass (`CleanPassScanner`), and a genuine `clamd`
`zINSTREAM` protocol scanner (`ClamAVScanner`) that fails closed in production.
"""

from abc import ABC, abstractmethod
import asyncio
import os
import struct
from typing import BinaryIO

import structlog

from backend.core.config import get_settings
from backend.document.schemas.errors import DocumentDomainException, DocumentErrorCode

logger = structlog.get_logger(__name__)

_DEFAULT_MAX_SCAN_BYTES = 100 * 1024 * 1024  # 100 MiB
_DEFAULT_CHUNK_SIZE = 65536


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


class ClamAVScanner(VirusScanner):
    """ClamAV daemon (`clamd`) scanner over TCP or Unix socket using `zINSTREAM`."""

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


def get_virus_scanner() -> VirusScanner:
    """Resolve the active VirusScanner.

    Production and staging always fail closed to `ClamAVScanner`.
    `CleanPassScanner` is permitted only in development/testing unless `CLAMAV_ENABLED=true`.
    """
    settings = get_settings()
    env = str(getattr(settings.app, "environment", "development")).lower()
    clamav_enabled = os.getenv("CLAMAV_ENABLED", "").strip().lower() == "true"

    if env in {"production", "staging"} or clamav_enabled:
        host = os.getenv("CLAMAV_HOST", "clamav").strip() or "clamav"
        port = int(os.getenv("CLAMAV_PORT", "3310"))
        unix_socket = os.getenv("CLAMAV_SOCKET", "").strip() or None
        return ClamAVScanner(host=host, port=port, unix_socket=unix_socket)

    return CleanPassScanner()
