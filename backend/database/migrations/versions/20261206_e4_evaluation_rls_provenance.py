"""Enterprise-4: Ensure evaluation tables exist with tenant_id, provenance, and RLS enforcement.

Revision ID: 20261206_e4_evaluation_rls_provenance
Revises: 20261206_e3_default_privileges
Create Date: 2026-12-06 09:35:00.000000
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "20261206_e4_evaluation_rls_provenance"
down_revision: str | None = "20261206_e3_default_privileges"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _table_exists(bind, table_name: str) -> bool:
    insp = sa.inspect(bind)
    return table_name in insp.get_table_names(schema="public")


def _column_exists(bind, table_name: str, column_name: str) -> bool:
    insp = sa.inspect(bind)
    return any(c["name"] == column_name for c in insp.get_columns(table_name, schema="public"))


def upgrade() -> None:
    bind = op.get_bind()

    if not _table_exists(bind, "golden_datasets"):
        op.create_table(
            "golden_datasets",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("tenant_id", sa.String(length=64), nullable=False),
            sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=True),
            sa.Column("name", sa.String(length=128), nullable=False),
            sa.Column("version", sa.String(length=64), nullable=False, server_default="1.0.0"),
            sa.Column("description", sa.String(length=512), nullable=True),
            sa.Column("examples", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        )
        op.create_index("ix_golden_datasets_tenant_id", "golden_datasets", ["tenant_id"])
        op.create_index("ix_golden_datasets_workspace_id", "golden_datasets", ["workspace_id"])
    else:
        if not _column_exists(bind, "golden_datasets", "workspace_id"):
            op.add_column("golden_datasets", sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=True))
            op.create_index("ix_golden_datasets_workspace_id", "golden_datasets", ["workspace_id"])
        if not _column_exists(bind, "golden_datasets", "version"):
            op.add_column(
                "golden_datasets",
                sa.Column("version", sa.String(length=64), nullable=False, server_default="1.0.0"),
            )
        if not _column_exists(bind, "golden_datasets", "description"):
            op.add_column("golden_datasets", sa.Column("description", sa.String(length=512), nullable=True))

    if not _table_exists(bind, "evaluation_runs"):
        op.create_table(
            "evaluation_runs",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("tenant_id", sa.String(length=64), nullable=False),
            sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=True),
            sa.Column("dataset_id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("status", sa.String(length=32), nullable=False, server_default="completed"),
            sa.Column("is_baseline", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            sa.Column("dataset_version", sa.String(length=64), nullable=True),
            sa.Column("prompt_version", sa.String(length=64), nullable=True),
            sa.Column("precision", sa.Float(), nullable=False),
            sa.Column("recall", sa.Float(), nullable=False),
            sa.Column("f1_score", sa.Float(), nullable=False),
            sa.Column("average_reliability_score", sa.Float(), nullable=False),
            sa.Column("total_examples", sa.Integer(), nullable=False),
            sa.Column("metrics_json", sa.JSON(), nullable=True),
            sa.Column("config_snapshot_json", sa.JSON(), nullable=True),
            sa.Column("error_message", sa.String(length=1024), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_evaluation_runs_tenant_id", "evaluation_runs", ["tenant_id"])
        op.create_index("ix_evaluation_runs_workspace_id", "evaluation_runs", ["workspace_id"])
        op.create_index("ix_evaluation_runs_dataset_id", "evaluation_runs", ["dataset_id"])
    else:
        if not _column_exists(bind, "evaluation_runs", "tenant_id"):
            op.add_column("evaluation_runs", sa.Column("tenant_id", sa.String(length=64), nullable=True))
        if not _column_exists(bind, "evaluation_runs", "workspace_id"):
            op.add_column("evaluation_runs", sa.Column("workspace_id", postgresql.UUID(as_uuid=True), nullable=True))
            op.create_index("ix_evaluation_runs_workspace_id", "evaluation_runs", ["workspace_id"])
        if not _column_exists(bind, "evaluation_runs", "status"):
            op.add_column(
                "evaluation_runs",
                sa.Column("status", sa.String(length=32), nullable=False, server_default="completed"),
            )
        if not _column_exists(bind, "evaluation_runs", "is_baseline"):
            op.add_column(
                "evaluation_runs",
                sa.Column("is_baseline", sa.Boolean(), nullable=False, server_default=sa.text("false")),
            )
        for col_name, col_type in (
            ("dataset_version", sa.String(length=64)),
            ("prompt_version", sa.String(length=64)),
            ("metrics_json", sa.JSON()),
            ("config_snapshot_json", sa.JSON()),
            ("error_message", sa.String(length=1024)),
            ("completed_at", sa.DateTime(timezone=True)),
        ):
            if not _column_exists(bind, "evaluation_runs", col_name):
                op.add_column("evaluation_runs", sa.Column(col_name, col_type, nullable=True))

        op.execute(
            sa.text(
                """
                UPDATE evaluation_runs er
                SET tenant_id = gd.tenant_id,
                    workspace_id = COALESCE(er.workspace_id, gd.workspace_id)
                FROM golden_datasets gd
                WHERE er.dataset_id = gd.id AND er.tenant_id IS NULL;
                """
            )
        )
        op.execute(sa.text("UPDATE evaluation_runs SET tenant_id = 'unknown' WHERE tenant_id IS NULL;"))
        op.alter_column("evaluation_runs", "tenant_id", nullable=False)
        op.execute(
            sa.text(
                "CREATE INDEX IF NOT EXISTS ix_evaluation_runs_tenant_id ON evaluation_runs (tenant_id);"
            )
        )

    for tbl in ("golden_datasets", "evaluation_runs"):
        op.execute(sa.text(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE {tbl} FORCE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"DROP POLICY IF EXISTS rls_tenant_isolation ON {tbl}"))
        op.execute(
            sa.text(
                f"""
                CREATE POLICY rls_tenant_isolation ON {tbl} USING (
                    current_setting('app.is_platform_admin', true) = 'true'
                    OR current_setting('app.rls_bypass', true) = 'true'
                    OR tenant_id::text = NULLIF(current_setting('app.current_tenant_id', true), '')
                )
                """
            )
        )


def downgrade() -> None:
    for tbl in ("evaluation_runs", "golden_datasets"):
        op.execute(sa.text(f"DROP POLICY IF EXISTS rls_tenant_isolation ON {tbl}"))
        op.execute(sa.text(f"ALTER TABLE {tbl} NO FORCE ROW LEVEL SECURITY"))
        op.execute(sa.text(f"ALTER TABLE {tbl} DISABLE ROW LEVEL SECURITY"))
