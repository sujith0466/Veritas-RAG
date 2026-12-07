"""WP-CHK-4: Add hierarchical parent-child chunk_role and is_indexable columns to document_chunks.

Revision ID: 20261207_wp_chk4_hierarchical_chunks
Revises: 20261207_prod1_remaining_workspace_rls
Create Date: 2026-12-07 17:32:00.000000
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "20261207_wp_chk4_hierarchical_chunks"
down_revision: str | None = "20261207_prod1_remaining_workspace_rls"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "document_chunks",
        sa.Column(
            "chunk_role",
            sa.String(length=20),
            nullable=False,
            server_default="flat",
        ),
    )
    op.add_column(
        "document_chunks",
        sa.Column(
            "is_indexable",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
    )
    op.create_index(
        "ix_document_chunks_is_indexable",
        "document_chunks",
        ["is_indexable"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_document_chunks_is_indexable", table_name="document_chunks")
    op.drop_column("document_chunks", "is_indexable")
    op.drop_column("document_chunks", "chunk_role")
