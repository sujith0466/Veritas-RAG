"""Enterprise-3: Grant default DML privileges on future public tables/sequences to raguard_app.

Revision ID: 20261206_e3_default_privileges
Revises: 20261205_p1_6_canonical_role_validation
Create Date: 2026-12-06 08:35:00.000000

Security Rationale:
    Verifies that `raguard_app` exists as NOLOGIN/NOSUPERUSER/NOBYPASSRLS and
    binds `ALTER DEFAULT PRIVILEGES FOR ROLE <current_user> IN SCHEMA public`
    for minimal DML (`SELECT, INSERT, UPDATE, DELETE` on tables and
    `USAGE, SELECT` on sequences). Does NOT grant TRUNCATE/REFERENCES/TRIGGER
    or DDL privileges, and preserves PostgreSQL Row-Level Security enforcement.
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "20261206_e3_default_privileges"
down_revision: str | None = "20261205_p1_6_canonical_role_validation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        sa.text(
            """
            DO $$
            BEGIN
                IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'raguard_app') THEN
                    CREATE ROLE raguard_app NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
                END IF;
                EXECUTE format(
                    'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO raguard_app',
                    current_user
                );
                EXECUTE format(
                    'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO raguard_app',
                    current_user
                );
            END $$;
            """
        )
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            """
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'raguard_app') THEN
                    EXECUTE format(
                        'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLES FROM raguard_app',
                        current_user
                    );
                    EXECUTE format(
                        'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public REVOKE USAGE, SELECT ON SEQUENCES FROM raguard_app',
                        current_user
                    );
                END IF;
            END $$;
            """
        )
    )
