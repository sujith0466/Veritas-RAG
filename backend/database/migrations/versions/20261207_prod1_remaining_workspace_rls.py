"""WP-PROD-1 (FIND-01): Enable and force RLS on remaining 8 workspace-scoped tables.

Revision ID: 20261207_prod1_remaining_workspace_rls
Revises: 20261206_e4_evaluation_rls_provenance
Create Date: 2026-12-07 07:12:00.000000
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "20261207_prod1_remaining_workspace_rls"
down_revision: str | None = "20261206_e4_evaluation_rls_provenance"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

WORKSPACE_ISOLATED_TABLES = [
    "feature_flag_history",
    "identity_providers",
    "vector_reindex_jobs",
    "workspace_domains",
    "workspace_settings_history",
    "workspace_usages",
    "workspace_user_quotas",
    "workspace_user_usages",
]


def upgrade() -> None:
    ws_list_sql = ", ".join(f"'{t}'" for t in WORKSPACE_ISOLATED_TABLES)
    op.execute(
        sa.text(
            f"""
            DO $$
            DECLARE
                tbl TEXT;
            BEGIN
                FOREACH tbl IN ARRAY ARRAY[{ws_list_sql}] LOOP
                    IF EXISTS (
                        SELECT 1 FROM information_schema.columns
                        WHERE table_schema = 'public' AND table_name = tbl AND column_name = 'workspace_id'
                    ) THEN
                        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY;', tbl);
                        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY;', tbl);
                        EXECUTE format('DROP POLICY IF EXISTS rls_workspace_isolation ON %I;', tbl);
                        EXECUTE format(
                            'CREATE POLICY rls_workspace_isolation ON %I USING ('
                            'current_setting(''app.is_platform_admin'', true) = ''true'' '
                            'OR current_setting(''app.rls_bypass'', true) = ''true'' '
                            'OR workspace_id::text = NULLIF(current_setting(''app.current_tenant_id'', true), '''')'
                            ') WITH CHECK ('
                            'current_setting(''app.is_platform_admin'', true) = ''true'' '
                            'OR current_setting(''app.rls_bypass'', true) = ''true'' '
                            'OR workspace_id::text = NULLIF(current_setting(''app.current_tenant_id'', true), '''')'
                            ');',
                            tbl
                        );
                    END IF;
                END LOOP;
            END $$;
            """
        )
    )


def downgrade() -> None:
    ws_list_sql = ", ".join(f"'{t}'" for t in WORKSPACE_ISOLATED_TABLES)
    op.execute(
        sa.text(
            f"""
            DO $$
            DECLARE
                tbl TEXT;
            BEGIN
                FOREACH tbl IN ARRAY ARRAY[{ws_list_sql}] LOOP
                    IF EXISTS (
                        SELECT 1 FROM information_schema.tables
                        WHERE table_schema = 'public' AND table_name = tbl
                    ) THEN
                        EXECUTE format('DROP POLICY IF EXISTS rls_workspace_isolation ON %I;', tbl);
                        EXECUTE format('ALTER TABLE %I NO FORCE ROW LEVEL SECURITY;', tbl);
                        EXECUTE format('ALTER TABLE %I DISABLE ROW LEVEL SECURITY;', tbl);
                    END IF;
                END LOOP;
            END $$;
            """
        )
    )
