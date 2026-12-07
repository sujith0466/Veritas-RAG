"""WP-PROD-2 targeted tests: Alembic URL normalization, backup retention/locking, and dev worker queues."""

from __future__ import annotations

import ast
from datetime import UTC, datetime, timedelta
import os
from pathlib import Path
from unittest.mock import patch

import pytest

from infrastructure.scripts.maintenance.backup_postgres import (
    _exclusive_lock,
    apply_retention,
    compute_sha256,
    run_backup,
)


def _load_normalize_async_alembic_url():
    """Load normalize_async_alembic_url directly from env.py without running Alembic context."""
    root = Path(__file__).resolve().parents[3]
    env_path = root / "backend/database/migrations/env.py"
    tree = ast.parse(env_path.read_text(encoding="utf-8"), filename=str(env_path))
    func_node = next(
        node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "normalize_async_alembic_url"
    )
    module = ast.Module(body=[func_node], type_ignores=[])
    namespace: dict[str, object] = {}
    exec(compile(module, filename=str(env_path), mode="exec"), namespace)
    return namespace["normalize_async_alembic_url"]


class TestWPPROD2AlembicAndOps:
    def test_alembic_env_source_contains_async_url_normalizer(self):
        normalize = _load_normalize_async_alembic_url()

        assert (
            normalize("postgresql://user:pass@localhost:5432/raguard_db")
            == "postgresql+asyncpg://user:pass@localhost:5432/raguard_db"
        )
        assert (
            normalize("postgres://user:pass@localhost:5432/raguard_db?sslmode=require")
            == "postgresql+asyncpg://user:pass@localhost:5432/raguard_db?sslmode=require"
        )
        assert (
            normalize("POSTGRESQL://User:Pass@localhost:5432/raguard_db")
            == "postgresql+asyncpg://User:Pass@localhost:5432/raguard_db"
        )
        assert (
            normalize("POSTGRESQL+ASYNCPG://User:Pass@localhost:5432/raguard_db")
            == "postgresql+asyncpg://User:Pass@localhost:5432/raguard_db"
        )
        with pytest.raises(ValueError):
            normalize("mysql://localhost/db")

    def test_backup_retention_preserves_keep_min_and_manual_backups(self, tmp_path: Path):
        now = datetime.now(UTC)
        manual = tmp_path / "raguard_db_pre_e4_20261206_112736.dump"
        manual.write_bytes(b"manual")
        old_ts = (now - timedelta(days=30)).timestamp()
        os.utime(manual, (old_ts, old_ts))

        auto_files = []
        for idx in range(7):
            p = tmp_path / f"raguard_db_auto_2026120{idx}_000000.dump"
            p.write_bytes(b"dump")
            p.with_suffix(".dump.sha256").write_text("abc\n", encoding="utf-8")
            t = (now - timedelta(days=20 - idx)).timestamp()
            os.utime(p, (t, t))
            auto_files.append(p)

        removed = apply_retention(tmp_path, prefix="raguard_db_auto_", retention_days=14, keep_min=5, now=now)
        assert manual.exists()
        assert len(removed) == 2
        remaining = list(tmp_path.glob("raguard_db_auto_*.dump"))
        assert len(remaining) == 5

    def test_backup_exclusive_lock_blocks_concurrent_run(self, tmp_path: Path):
        lock = tmp_path / ".backup.lock"
        with _exclusive_lock(lock):
            with pytest.raises(RuntimeError, match="Concurrent backup already in progress"):
                with _exclusive_lock(lock):
                    pass
        assert not lock.exists()

    def test_failed_verification_does_not_leave_corrupt_backup_or_prune_good(self, tmp_path: Path):
        good = tmp_path / "raguard_db_auto_20260101_000000.dump"
        good.write_bytes(b"good")

        def fake_run(cmd, **kwargs):
            if cmd[:2] == ["docker", "cp"]:
                Path(cmd[3]).write_bytes(b"corrupt")
                return None
            if "pg_restore" in cmd:
                raise RuntimeError("corrupt archive")
            return None

        with patch("infrastructure.scripts.maintenance.backup_postgres.subprocess.run", side_effect=fake_run):
            with pytest.raises(RuntimeError, match="corrupt archive"):
                run_backup(backup_dir=tmp_path, min_free_mb=1)

        assert good.exists()
        assert len(list(tmp_path.glob("raguard_db_auto_*.dump"))) == 1
        assert compute_sha256(good)

    def test_docker_compose_override_includes_evaluation_ai_and_dlq_queues(self):
        root = Path(__file__).resolve().parents[3]
        override_txt = (root / "docker-compose.override.yml").read_text(encoding="utf-8")
        for q in ("evaluation", "ai", "jobs.dlq", "-c 1"):
            assert q in override_txt
