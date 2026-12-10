"""Orchestrated multi-tier Validation Pipeline (`ValidationPipeline`).

Runs size, sanitization, extension/MIME/magic bytes, virus scanning, and SHA-256 calculation.
"""

import asyncio
from dataclasses import dataclass
from typing import BinaryIO

from backend.document.utils.hashing import calculate_sha256

from .mime_magic import validate_extension_and_mime
from .sanitization import sanitize_filename
from .size import validate_size
from .virus_scan import VirusScanner, get_virus_scanner


@dataclass
class ValidationResult:
    """Structured output of a successful validation run."""

    sanitized_filename: str
    original_filename: str
    file_size_bytes: int
    extension: str
    mime_type: str
    content_hash: str


class ValidationPipeline:
    """Orchestrates sequential multi-layer file validation and security screening."""

    def __init__(self, virus_scanner: VirusScanner | None = None) -> None:
        self.virus_scanner = virus_scanner or get_virus_scanner()

    async def validate(
        self,
        stream: BinaryIO,
        original_filename: str,
        declared_mime: str,
        max_size_bytes: int | None = None,
    ) -> ValidationResult:
        """Execute the full 6-stage validation pipeline on an input file stream.

        Returns:
            ValidationResult containing sanitized filename, size, verified MIME, and SHA-256 hash.
        """
        # 1. Size check (`VAL_001`), filename sanitization (`VAL_004`), and MIME/magic (`VAL_002`, `VAL_003`)
        def _pre_scan_checks() -> tuple[int, str, str, str]:
            if max_size_bytes:
                f_size = validate_size(stream, max_bytes=max_size_bytes)
            else:
                f_size = validate_size(stream)
            clean_name = sanitize_filename(original_filename)
            f_ext, f_mime = validate_extension_and_mime(clean_name, declared_mime, stream)
            return f_size, clean_name, f_ext, f_mime

        file_size, sanitized, ext, verified_mime = await asyncio.to_thread(_pre_scan_checks)

        # 4. Virus and malware scan (`VAL_005`)
        await self.virus_scanner.scan(stream, sanitized)

        # 5. SHA-256 stream content hash calculation
        content_hash = await asyncio.to_thread(calculate_sha256, stream)

        return ValidationResult(
            sanitized_filename=sanitized,
            original_filename=original_filename,
            file_size_bytes=file_size,
            extension=ext,
            mime_type=verified_mime,
            content_hash=content_hash,
        )
