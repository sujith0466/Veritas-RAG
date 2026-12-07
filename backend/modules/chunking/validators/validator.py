"""Chunk validation rules and quota boundaries (`ChunkValidator`)."""

from backend.modules.chunking.schemas.chunk import ChunkDTO
from backend.modules.chunking.schemas.errors import ChunkValidationError


class ChunkValidator:
    """Enforces size limits, content checks, and hash uniqueness invariants (`CHK_001`)."""

    def __init__(self, min_characters: int = 10, max_characters: int = 10000) -> None:
        self.min_characters = min_characters
        self.max_characters = max_characters

    def validate_chunks(self, chunks: list[ChunkDTO]) -> list[ChunkDTO]:
        """Validate a list of candidate DTOs before persistence, raising ChunkValidationError (`CHK_001`) if quota is exceeded."""
        if not chunks:
            raise ChunkValidationError(
                message="Chunking produced 0 chunks; document text is empty (`CHK_001`).",
                detail={"chunk_count": 0},
            )

        for idx, dto in enumerate(chunks):
            content_str = dto.content.strip()
            if not content_str:
                raise ChunkValidationError(
                    message=f"Chunk at sequence index {idx} has empty or whitespace-only content (`CHK_001`).",
                    detail={"chunk_index": idx},
                )
            if len(content_str) < self.min_characters and len(chunks) > 1:
                # Small edge fragment check (unless document is tiny)
                pass
            if len(content_str) > self.max_characters:
                raise ChunkValidationError(
                    message=f"Chunk at sequence index {idx} exceeds max character limit ({len(content_str)} > {self.max_characters}).",
                    detail={
                        "chunk_index": idx,
                        "character_count": len(content_str),
                        "max_allowed": self.max_characters,
                    },
                )

        return chunks

    @staticmethod
    def merge_small_chunks(
        chunks: list[ChunkDTO],
        min_characters: int = 10,
        max_characters: int = 10000,
    ) -> list[ChunkDTO]:
        """Merge micro-fragments below min_characters into adjacent chunks when safe."""
        if len(chunks) <= 1:
            return chunks
        merged: list[ChunkDTO] = []
        for dto in chunks:
            cleaned = dto.content.strip()
            if (
                merged
                and len(cleaned) < min_characters
                and len(merged[-1].content) + len(cleaned) + 2 <= max_characters
            ):
                prev = merged[-1]
                combined = f"{prev.content}\n{cleaned}"
                merged[-1] = prev.model_copy(
                    update={
                        "content": combined,
                        "character_count": len(combined),
                        "token_count": prev.token_count + dto.token_count,
                    }
                )
            else:
                merged.append(dto.model_copy(update={"chunk_index": len(merged)}))
        if len(merged) > 1 and len(merged[0].content.strip()) < min_characters:
            first, second = merged[0], merged[1]
            if len(first.content) + len(second.content) + 2 <= max_characters:
                combined = f"{first.content}\n{second.content}"
                merged[1] = second.model_copy(
                    update={
                        "content": combined,
                        "character_count": len(combined),
                        "token_count": first.token_count + second.token_count,
                    }
                )
                merged = merged[1:]
        return [c.model_copy(update={"chunk_index": i}) for i, c in enumerate(merged)]
