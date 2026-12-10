"""PR-07 Wave 3: Add targeted composite/partial indexes, SARGable UUID RLS policies, and role timeouts.

Revision ID: 20261210_pr07_indexes_and_rls_sargable
Revises: 20261207_wp_chk4_hierarchical_chunks
Create Date: 2026-12-10 12:00:00.000000
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "20261210_pr07_indexes_and_rls_sargable"
down_revision: str | None = "20261207_wp_chk4_hierarchical_chunks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


TENANT_UUID_TABLES = [
    "audit_logs",
    "workspace_webhooks",
    "identity_providers",
    "vector_reindex_jobs",
    "workspace_domains",
    "workspace_settings_history",
    "workspace_usages",
    "workspace_user_quotas",
    "workspace_user_usages",
    "evaluation_runs",
    "golden_datasets",
]

WORKSPACE_UUID_TABLES = [
    "folders",
    "notification_outbox",
    "workspace_settings",
    "workspace_invitations",
    "workspace_invitation_redemptions",
    "workspace_join_codes",
    "workspace_join_code_redemptions",
    "workspace_access_requests",
    "workspace_former_owner_departures",
    "workspace_ownership_transfers",
    "workspace_ownership_role_reminders",
    "feature_flag_workspace_rules",
    "feature_flag_history",
    "identity_providers",
    "vector_reindex_jobs",
    "workspace_domains",
    "workspace_settings_history",
    "workspace_usages",
    "workspace_user_quotas",
    "workspace_user_usages",
]

USER_UUID_TABLES = [
    "user_sessions",
    "password_recovery_otps",
    "sso_identities",
]


def upgrade() -> None:
    # 1. PR07-003, PR07-004, PR07-005: Create targeted composite & partial indexes concurrently
    with op.get_context().autocommit_block():
        op.execute(
            sa.text(
                "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_documents_tenant_created_active "
                "ON documents (tenant_id, created_at DESC) WHERE is_deleted IS FALSE;"
            )
        )
        op.execute(
            sa.text(
                "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_audit_logs_tenant_created_desc "
                "ON audit_logs (tenant_id, created_at DESC);"
            )
        )
        op.execute(
            sa.text(
                "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_chat_sessions_tenant_user_updated_active "
                "ON chat_sessions (tenant_id, user_id, updated_at DESC) WHERE archived IS FALSE;"
            )
        )
        op.execute(
            sa.text(
                "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_workspace_invitations_ws_created_active "
                "ON workspace_invitations (workspace_id, created_at DESC) WHERE is_deleted IS FALSE;"
            )
        )
        op.execute(
            sa.text(
                "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_processing_jobs_doc_created_active "
                "ON processing_jobs (document_id, created_at DESC) WHERE is_deleted IS FALSE;"
            )
        )
        op.execute(
            sa.text(
                "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_processing_jobs_active_status_created "
                "ON processing_jobs (status, created_at) "
                "WHERE is_deleted IS FALSE AND status IN ("
                "'PENDING','QUEUED','CLAIMED','DISPATCHED','PROCESSING',"
                "'FETCHING','VALIDATING','EXTRACTING','OCR','MANIFEST_GENERATING'"
                ");"
            )
        )
        op.execute(
            sa.text(
                "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_notifications_user_tenant_unread_created "
                "ON notifications (user_id, tenant_id, created_at DESC) "
                "WHERE is_deleted IS FALSE AND is_read IS FALSE;"
            )
        )

    # 2. PR07-006: Safe STABLE UUID GUC helper so uuid columns compare as uuid = uuid (SARGable)
    op.execute(
        sa.text(
            """
            CREATE OR REPLACE FUNCTION public.rls_uuid_setting(setting_name text)
            RETURNS uuid
            LANGUAGE sql
            STABLE
            AS $$
                SELECT CASE
                    WHEN NULLIF(current_setting(setting_name, true), '')
                        ~* '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
                    THEN current_setting(setting_name, true)::uuid
                    ELSE NULL
                END;
            $$;
            """
        )
    )

    tenant_list_sql = ", ".join(f"'{t}'" for t in sorted(set(TENANT_UUID_TABLES)))
    ws_list_sql = ", ".join(f"'{t}'" for t in sorted(set(WORKSPACE_UUID_TABLES)))
    user_list_sql = ", ".join(f"'{t}'" for t in sorted(set(USER_UUID_TABLES)))

    op.execute(
        sa.text(
            f"""
            DO $$
            DECLARE
                tbl TEXT;
            BEGIN
                -- SARGable UUID RLS for tenant_id tables with data_type = 'uuid'
                FOREACH tbl IN ARRAY ARRAY[{tenant_list_sql}] LOOP
                    IF EXISTS (
                        SELECT 1 FROM information_schema.columns
                        WHERE table_schema = 'public' AND table_name = tbl
                          AND column_name = 'tenant_id' AND data_type = 'uuid'
                    ) AND EXISTS (
                        SELECT 1 FROM pg_policies
                        WHERE schemaname = 'public' AND tablename = tbl AND policyname = 'rls_tenant_isolation'
                    ) THEN
                        EXECUTE format('DROP POLICY IF EXISTS rls_tenant_isolation ON %I;', tbl);
                        EXECUTE format(
                            'CREATE POLICY rls_tenant_isolation ON %I USING ('
                            'current_setting(''app.is_platform_admin'', true) = ''true'' '
                            'OR current_setting(''app.rls_bypass'', true) = ''true'' '
                            'OR tenant_id = public.rls_uuid_setting(''app.current_tenant_id'')'
                            ') WITH CHECK ('
                            'current_setting(''app.is_platform_admin'', true) = ''true'' '
                            'OR current_setting(''app.rls_bypass'', true) = ''true'' '
                            'OR tenant_id = public.rls_uuid_setting(''app.current_tenant_id'')'
                            ');',
                            tbl
                        );
                    END IF;
                END LOOP;

                -- SARGable UUID RLS for workspace_id tables with data_type = 'uuid'
                FOREACH tbl IN ARRAY ARRAY[{ws_list_sql}] LOOP
                    IF EXISTS (
                        SELECT 1 FROM information_schema.columns
                        WHERE table_schema = 'public' AND table_name = tbl
                          AND column_name = 'workspace_id' AND data_type = 'uuid'
                    ) AND EXISTS (
                        SELECT 1 FROM pg_policies
                        WHERE schemaname = 'public' AND tablename = tbl AND policyname = 'rls_workspace_isolation'
                    ) THEN
                        EXECUTE format('DROP POLICY IF EXISTS rls_workspace_isolation ON %I;', tbl);
                        EXECUTE format(
                            'CREATE POLICY rls_workspace_isolation ON %I USING ('
                            'current_setting(''app.is_platform_admin'', true) = ''true'' '
                            'OR current_setting(''app.rls_bypass'', true) = ''true'' '
                            'OR workspace_id = public.rls_uuid_setting(''app.current_tenant_id'')'
                            ') WITH CHECK ('
                            'current_setting(''app.is_platform_admin'', true) = ''true'' '
                            'OR current_setting(''app.rls_bypass'', true) = ''true'' '
                            'OR workspace_id = public.rls_uuid_setting(''app.current_tenant_id'')'
                            ');',
                            tbl
                        );
                    END IF;
                END LOOP;

                -- SARGable UUID RLS for user-owned tables
                FOREACH tbl IN ARRAY ARRAY[{user_list_sql}] LOOP
                    IF EXISTS (
                        SELECT 1 FROM information_schema.columns
                        WHERE table_schema = 'public' AND table_name = tbl
                          AND column_name = 'user_id' AND data_type = 'uuid'
                    ) AND EXISTS (
                        SELECT 1 FROM pg_policies
                        WHERE schemaname = 'public' AND tablename = tbl AND policyname = 'rls_user_owned_isolation'
                    ) THEN
                        EXECUTE format('DROP POLICY IF EXISTS rls_user_owned_isolation ON %I;', tbl);
                        EXECUTE format(
                            'CREATE POLICY rls_user_owned_isolation ON %I USING ('
                            'current_setting(''app.is_platform_admin'', true) = ''true'' '
                            'OR current_setting(''app.rls_bypass'', true) = ''true'' '
                            'OR user_id = public.rls_uuid_setting(''app.current_user_id'')'
                            ') WITH CHECK ('
                            'current_setting(''app.is_platform_admin'', true) = ''true'' '
                            'OR current_setting(''app.rls_bypass'', true) = ''true'' '
                            'OR user_id = public.rls_uuid_setting(''app.current_user_id'')'
                            ');',
                            tbl
                        );
                    END IF;
                END LOOP;

                -- SARGable UUID RLS for workspace_members, workspaces, users
                IF EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'workspace_members' AND policyname = 'rls_workspace_member_isolation') THEN
                    DROP POLICY IF EXISTS rls_workspace_member_isolation ON workspace_members;
                    CREATE POLICY rls_workspace_member_isolation ON workspace_members
                        USING (
                            current_setting('app.is_platform_admin', true) = 'true'
                            OR current_setting('app.rls_bypass', true) = 'true'
                            OR workspace_id = public.rls_uuid_setting('app.current_tenant_id')
                            OR user_id = public.rls_uuid_setting('app.current_user_id')
                        )
                        WITH CHECK (
                            current_setting('app.is_platform_admin', true) = 'true'
                            OR current_setting('app.rls_bypass', true) = 'true'
                            OR workspace_id = public.rls_uuid_setting('app.current_tenant_id')
                        );
                END IF;

                IF EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'workspaces' AND policyname = 'rls_workspaces_isolation') THEN
                    DROP POLICY IF EXISTS rls_workspaces_isolation ON workspaces;
                    CREATE POLICY rls_workspaces_isolation ON workspaces
                        USING (
                            current_setting('app.is_platform_admin', true) = 'true'
                            OR current_setting('app.rls_bypass', true) = 'true'
                            OR id = public.rls_uuid_setting('app.current_tenant_id')
                            OR EXISTS (
                                SELECT 1 FROM workspace_members wm
                                WHERE wm.workspace_id = workspaces.id
                                  AND wm.user_id = public.rls_uuid_setting('app.current_user_id')
                                  AND wm.is_deleted IS FALSE
                            )
                        )
                        WITH CHECK (
                            current_setting('app.is_platform_admin', true) = 'true'
                            OR current_setting('app.rls_bypass', true) = 'true'
                            OR id = public.rls_uuid_setting('app.current_tenant_id')
                        );
                END IF;

                IF EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'users' AND policyname = 'rls_users_self_isolation') THEN
                    DROP POLICY IF EXISTS rls_users_self_isolation ON users;
                    CREATE POLICY rls_users_self_isolation ON users
                        USING (
                            current_setting('app.is_platform_admin', true) = 'true'
                            OR current_setting('app.rls_bypass', true) = 'true'
                            OR id = public.rls_uuid_setting('app.current_user_id')
                        )
                        WITH CHECK (
                            current_setting('app.is_platform_admin', true) = 'true'
                            OR current_setting('app.rls_bypass', true) = 'true'
                            OR id = public.rls_uuid_setting('app.current_user_id')
                        );
                END IF;

                -- PR07-005: Align notifications RLS to allow both tenant-scoped and user-scoped (tenant_id IS NULL) rows
                IF EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'notifications' AND policyname = 'rls_tenant_isolation') THEN
                    DROP POLICY IF EXISTS rls_tenant_isolation ON notifications;
                    CREATE POLICY rls_tenant_isolation ON notifications
                        USING (
                            current_setting('app.is_platform_admin', true) = 'true'
                            OR current_setting('app.rls_bypass', true) = 'true'
                            OR tenant_id = public.rls_uuid_setting('app.current_tenant_id')
                            OR (tenant_id IS NULL AND user_id = public.rls_uuid_setting('app.current_user_id'))
                        )
                        WITH CHECK (
                            current_setting('app.is_platform_admin', true) = 'true'
                            OR current_setting('app.rls_bypass', true) = 'true'
                            OR tenant_id = public.rls_uuid_setting('app.current_tenant_id')
                            OR (tenant_id IS NULL AND user_id = public.rls_uuid_setting('app.current_user_id'))
                        );
                END IF;

                -- PR07-008: Role-level defensive timeouts on restricted application role
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'raguard_app') THEN
                    ALTER ROLE raguard_app SET lock_timeout = '5s';
                    ALTER ROLE raguard_app SET idle_in_transaction_session_timeout = '30s';
                END IF;
            END $$;
            """
        )
    )


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute(sa.text("DROP INDEX CONCURRENTLY IF EXISTS ix_notifications_user_tenant_unread_created;"))
        op.execute(sa.text("DROP INDEX CONCURRENTLY IF EXISTS ix_processing_jobs_active_status_created;"))
        op.execute(sa.text("DROP INDEX CONCURRENTLY IF EXISTS ix_processing_jobs_doc_created_active;"))
        op.execute(sa.text("DROP INDEX CONCURRENTLY IF EXISTS ix_workspace_invitations_ws_created_active;"))
        op.execute(sa.text("DROP INDEX CONCURRENTLY IF EXISTS ix_chat_sessions_tenant_user_updated_active;"))
        op.execute(sa.text("DROP INDEX CONCURRENTLY IF EXISTS ix_audit_logs_tenant_created_desc;"))
        op.execute(sa.text("DROP INDEX CONCURRENTLY IF EXISTS ix_documents_tenant_created_active;"))

    op.execute(
        sa.text(
            """
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'raguard_app') THEN
                    ALTER ROLE raguard_app RESET lock_timeout;
                    ALTER ROLE raguard_app RESET idle_in_transaction_session_timeout;
                END IF;
            END $$;
            """
        )
    )
