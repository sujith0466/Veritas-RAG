"""Unit tests for PR-03 real ClamAV zINSTREAM scanner and upload pipeline integration."""

import asyncio
import io
import os
import struct
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.document.schemas.errors import DocumentDomainException, DocumentErrorCode
from backend.document.validators.pipeline import ValidationPipeline
from backend.document.validators.virus_scan import (
    ClamAVScanner,
    CleanPassScanner,
    CompositeDocumentScanner,
    get_virus_scanner,
)


async def _start_mock_clamd(response_bytes: bytes, delay: float = 0.0):
    received = bytearray()

    async def _handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        try:
            header = await reader.readexactly(10)  # b"zINSTREAM\x00"
            received.extend(header)
            while True:
                size_bytes = await reader.readexactly(4)
                received.extend(size_bytes)
                chunk_len = struct.unpack("!I", size_bytes)[0]
                if chunk_len == 0:
                    break
                chunk = await reader.readexactly(chunk_len)
                received.extend(chunk)
            if delay:
                await asyncio.sleep(delay)
            writer.write(response_bytes)
            await writer.drain()
        except Exception:
            pass
        finally:
            writer.close()

    server = await asyncio.start_server(_handler, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    return server, port, received


@pytest.mark.asyncio
async def test_clamav_clean_file_accepted_and_stream_position_restored():
    server, port, received = await _start_mock_clamd(b"stream: OK\x00")
    try:
        scanner = ClamAVScanner(host="127.0.0.1", port=port)
        stream = io.BytesIO(b"Hello clean PDF content")
        stream.seek(5)

        assert await scanner.scan(stream, "report.pdf") is True
        assert stream.tell() == 5
        assert received.startswith(b"zINSTREAM\x00")
        assert b"Hello clean PDF content" in received
        assert received.endswith(b"\x00\x00\x00\x00")
    finally:
        server.close()
        await server.wait_closed()


@pytest.mark.asyncio
async def test_clamav_infected_file_rejected_val_005_and_stream_restored():
    server, port, _ = await _start_mock_clamd(b"stream: Win.Test.EICAR_HDB-1 FOUND\x00")
    try:
        scanner = ClamAVScanner(host="127.0.0.1", port=port)
        eicar = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
        stream = io.BytesIO(eicar)
        stream.seek(3)

        with pytest.raises(DocumentDomainException) as exc:
            await scanner.scan(stream, "eicar.txt")
        assert exc.value.code == DocumentErrorCode.VAL_005
        assert stream.tell() == 3
    finally:
        server.close()
        await server.wait_closed()


@pytest.mark.asyncio
async def test_clamav_unavailable_connection_failure_fails_closed():
    scanner = ClamAVScanner(host="127.0.0.1", port=1, connect_timeout=0.5)
    stream = io.BytesIO(b"data")

    with pytest.raises(DocumentDomainException) as exc:
        await scanner.scan(stream, "doc.txt")
    assert exc.value.code == DocumentErrorCode.SYS_002
    assert stream.tell() == 0


@pytest.mark.asyncio
async def test_clamav_scan_timeout_fails_closed():
    server, port, _ = await _start_mock_clamd(b"stream: OK\x00", delay=0.5)
    try:
        scanner = ClamAVScanner(host="127.0.0.1", port=port, scan_timeout=0.05)
        stream = io.BytesIO(b"slow-scan-data")

        with pytest.raises(DocumentDomainException) as exc:
            await scanner.scan(stream, "slow.pdf")
        assert exc.value.code == DocumentErrorCode.SYS_002
        assert stream.tell() == 0
    finally:
        server.close()
        await server.wait_closed()


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_response", [b"", b"stream: ERROR\x00", b"GARBAGE_RESPONSE\x00"])
async def test_clamav_invalid_or_empty_response_fails_closed(bad_response: bytes):
    server, port, _ = await _start_mock_clamd(bad_response)
    try:
        scanner = ClamAVScanner(host="127.0.0.1", port=port)
        stream = io.BytesIO(b"data")

        with pytest.raises(DocumentDomainException) as exc:
            await scanner.scan(stream, "malformed.pdf")
        assert exc.value.code == DocumentErrorCode.SYS_002
    finally:
        server.close()
        await server.wait_closed()


@pytest.mark.asyncio
async def test_clamav_oversized_upload_rejected_val_001():
    server, port, _ = await _start_mock_clamd(b"stream: OK\x00")
    try:
        scanner = ClamAVScanner(host="127.0.0.1", port=port, max_scan_bytes=10, chunk_size=4)
        stream = io.BytesIO(b"0123456789ABCDEF")

        with pytest.raises(DocumentDomainException) as exc:
            await scanner.scan(stream, "big.bin")
        assert exc.value.code == DocumentErrorCode.VAL_001
        assert stream.tell() == 0
    finally:
        server.close()
        await server.wait_closed()


def test_get_virus_scanner_dev_bypass_vs_production_fail_closed():
    with (
        patch.dict(
            os.environ,
            {"CLAMAV_ENABLED": "false", "LOCAL_SCANNER_ENABLED": "false", "MALWARE_SCANNER_MODE": ""},
            clear=False,
        ),
        patch("backend.document.validators.virus_scan.get_settings") as mock_settings,
    ):
        mock_settings.return_value = SimpleNamespace(app=SimpleNamespace(environment="development"))
        assert isinstance(get_virus_scanner(), CleanPassScanner)

        # Production defaults to CompositeDocumentScanner (never CleanPassScanner)
        mock_settings.return_value = SimpleNamespace(app=SimpleNamespace(environment="production"))
        prod_scanner = get_virus_scanner()
        assert isinstance(prod_scanner, CompositeDocumentScanner)

        # ValidationPipeline defaults to get_virus_scanner()
        pipeline = ValidationPipeline()
        assert isinstance(pipeline.virus_scanner, CompositeDocumentScanner)

        # Optional ClamAV mode remains selectable in production
        with patch.dict(os.environ, {"MALWARE_SCANNER_MODE": "clamav"}, clear=False):
            assert isinstance(get_virus_scanner(), ClamAVScanner)
