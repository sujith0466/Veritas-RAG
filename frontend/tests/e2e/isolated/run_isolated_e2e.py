"""Orchestrator for isolated Veritas-RAG Playwright E2E verification.

1. Creates disposable `raguard_db_e2e_verify` (schema cloned from `raguard_db`, zero production data).
2. Seeds synthetic users and workspaces with canonical OWNER/MEMBER roles.
3. Launches isolated FastAPI (127.0.0.1:18000) and Vite preview (127.0.0.1:15173).
4. Runs Playwright E2E suite sequentially (`workers: 1`).
5. Cleans up disposable DB, `raguard_e2e_*` Qdrant collections, Redis DB 15, and temp storage.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[4]
FRONTEND_DIR = REPO_ROOT / "frontend"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _wait_http(url: str, timeout_sec: float = 45.0) -> None:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status < 500:
                    return
        except Exception:
            pass
        time.sleep(0.5)
    raise RuntimeError(f"Timed out waiting for {url}")


def _cleanup_qdrant_e2e() -> None:
    try:
        with urllib.request.urlopen("http://127.0.0.1:6333/collections", timeout=5) as resp:
            cols = [c["name"] for c in json.loads(resp.read())["result"]["collections"]]
        for name in cols:
            if name.startswith("raguard_e2e_"):
                req = urllib.request.Request(
                    f"http://127.0.0.1:6333/collections/{name}",
                    method="DELETE",
                )
                urllib.request.urlopen(req, timeout=5).read()
    except Exception as exc:
        print(f"[E2E-CLEANUP] Qdrant cleanup note: {exc}", flush=True)


def _setup_disposable_db(db_name: str) -> dict[str, str]:
    subprocess.run(
        [
            "docker", "exec", "veritas-rag-postgres-1",
            "psql", "-U", "raguard", "-d", "postgres",
            "-c", f"DROP DATABASE IF EXISTS {db_name} WITH (FORCE);",
        ],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        [
            "docker", "exec", "veritas-rag-postgres-1",
            "psql", "-U", "raguard", "-d", "postgres",
            "-c", f"CREATE DATABASE {db_name} OWNER raguard;",
        ],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        [
            "docker", "exec", "veritas-rag-postgres-1",
            "sh", "-c",
            f"pg_dump -U raguard -d raguard_db --schema-only | psql -U raguard -d {db_name} >/dev/null",
        ],
        check=True,
        capture_output=True,
    )
    # Seed synthetic test users & workspaces
    from backend.core.security.password import get_password_hash

    pw_hash = get_password_hash("E2eTestPassword!123")
    owner_a_id = str(uuid.uuid4())
    member_a_id = str(uuid.uuid4())
    owner_b_id = str(uuid.uuid4())
    ws_a1_id = str(uuid.uuid4())
    ws_a2_id = str(uuid.uuid4())
    ws_b_id = str(uuid.uuid4())

    sql = f"""
    INSERT INTO users (id, email, display_name, hashed_password, is_active, is_verified, is_deleted, role, tenant_id, workspace_settings, created_at, updated_at)
    VALUES
      ('{owner_a_id}', 'e2e_owner_a@example.test', 'E2E Owner Alpha', '{pw_hash}', true, true, false, 'OWNER', '{ws_a1_id}', '{{"onboarding_completed": true}}'::jsonb, NOW(), NOW()),
      ('{member_a_id}', 'e2e_member_a@example.test', 'E2E Member Alpha', '{pw_hash}', true, true, false, 'MEMBER', '{ws_a1_id}', '{{"onboarding_completed": true}}'::jsonb, NOW(), NOW()),
      ('{owner_b_id}', 'e2e_owner_b@example.test', 'E2E Owner Beta', '{pw_hash}', true, true, false, 'OWNER', '{ws_b_id}', '{{"onboarding_completed": true}}'::jsonb, NOW(), NOW());

    INSERT INTO workspaces (id, public_id, name, slug, status, provisioning_status, storage_prefix, qdrant_namespace, is_deleted, created_at, updated_at)
    VALUES
      ('{ws_a1_id}', 'E2E-ALPHA-01', 'E2E Alpha Workspace', 'e2e-alpha-01', 'ACTIVE', 'READY', 'e2e/{ws_a1_id}', 'raguard_e2e_knowledge_{ws_a1_id}', false, NOW(), NOW()),
      ('{ws_a2_id}', 'E2E-ALPHA-02', 'E2E Alpha Secondary', 'e2e-alpha-02', 'ACTIVE', 'READY', 'e2e/{ws_a2_id}', 'raguard_e2e_knowledge_{ws_a2_id}', false, NOW(), NOW()),
      ('{ws_b_id}', 'E2E-BETA-01', 'E2E Beta Workspace', 'e2e-beta-01', 'ACTIVE', 'READY', 'e2e/{ws_b_id}', 'raguard_e2e_knowledge_{ws_b_id}', false, NOW(), NOW());

    INSERT INTO workspace_members (id, workspace_id, user_id, role, status, is_deleted, joined_at, created_at, updated_at)
    VALUES
      ('{uuid.uuid4()}', '{ws_a1_id}', '{owner_a_id}', 'OWNER', 'ACTIVE', false, NOW(), NOW(), NOW()),
      ('{uuid.uuid4()}', '{ws_a2_id}', '{owner_a_id}', 'OWNER', 'ACTIVE', false, NOW(), NOW(), NOW()),
      ('{uuid.uuid4()}', '{ws_a1_id}', '{member_a_id}', 'MEMBER', 'ACTIVE', false, NOW(), NOW(), NOW()),
      ('{uuid.uuid4()}', '{ws_b_id}', '{owner_b_id}', 'OWNER', 'ACTIVE', false, NOW(), NOW(), NOW());
    """
    subprocess.run(
        [
            "docker", "exec", "-i", "veritas-rag-postgres-1",
            "psql", "-v", "ON_ERROR_STOP=1", "-U", "raguard", "-d", db_name,
        ],
        input=sql,
        text=True,
        check=True,
        capture_output=True,
    )
    return {
        "ws_a1_id": ws_a1_id,
        "ws_a2_id": ws_a2_id,
        "ws_b_id": ws_b_id,
        "owner_a_email": "e2e_owner_a@example.test",
        "member_a_email": "e2e_member_a@example.test",
        "owner_b_email": "e2e_owner_b@example.test",
        "password": "E2eTestPassword!123",
    }


def main() -> int:
    db_name = "raguard_db_e2e_verify"
    storage_dir = tempfile.mkdtemp(prefix="veritas_e2e_storage_")
    backend_proc = None
    frontend_proc = None

    try:
        seed_info = _setup_disposable_db(db_name)
        env = os.environ.copy()
        env["E2E_DB_NAME"] = db_name
        env["E2E_STORAGE_DIR"] = storage_dir
        env["VITE_API_PROXY_TARGET"] = "http://127.0.0.1:18000"
        env["E2E_SEED_JSON"] = json.dumps(seed_info)

        backend_proc = subprocess.Popen(
            [sys.executable, str(FRONTEND_DIR / "tests/e2e/isolated/isolated_backend.py")],
            cwd=str(REPO_ROOT),
            env=env,
        )
        _wait_http("http://127.0.0.1:18000/api/v1/health", timeout_sec=60.0)

        frontend_proc = subprocess.Popen(
            ["npx", "vite", "preview", "--host", "127.0.0.1", "--port", "15173", "--strictPort"],
            cwd=str(FRONTEND_DIR),
            env=env,
            shell=(os.name == "nt"),
        )
        _wait_http("http://127.0.0.1:15173/", timeout_sec=45.0)

        pw_res = subprocess.run(
            ["npx", "playwright", "test", "--config=playwright.isolated.config.ts"],
            cwd=str(FRONTEND_DIR),
            env=env,
            shell=(os.name == "nt"),
        )
        return pw_res.returncode
    finally:
        for proc in (frontend_proc, backend_proc):
            if proc is not None and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
        _cleanup_qdrant_e2e()
        subprocess.run(
            ["docker", "exec", "veritas-rag-redis-1", "redis-cli", "-n", "15", "FLUSHDB"],
            check=False,
            capture_output=True,
        )
        subprocess.run(
            [
                "docker", "exec", "veritas-rag-postgres-1",
                "psql", "-U", "raguard", "-d", "postgres",
                "-c", f"DROP DATABASE IF EXISTS {db_name} WITH (FORCE);",
            ],
            check=False,
            capture_output=True,
        )
        shutil.rmtree(storage_dir, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
