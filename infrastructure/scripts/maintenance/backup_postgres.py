"""Safe automated PostgreSQL custom-format backup, verification, and retention utility."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
from typing import Iterator


def _log(event: str, **fields: object) -> None:
    payload = {"ts": datetime.now(UTC).isoformat(), "event": event, **fields}
    print(json.dumps(payload, default=str))


@contextmanager
def _exclusive_lock(lock_path: Path) -> Iterator[None]:
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError as exc:
        raise RuntimeError(f"Concurrent backup already in progress (lock exists: {lock_path}).") from exc
    try:
        try:
            os.write(fd, str(os.getpid()).encode("ascii"))
        finally:
            os.close(fd)
        yield
    finally:
        try:
            lock_path.unlink(missing_ok=True)
        except OSError:
            pass


def compute_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def apply_retention(
    backup_dir: Path,
    *,
    prefix: str = "raguard_db_auto_",
    retention_days: int = 14,
    keep_min: int = 5,
    now: datetime | None = None,
) -> list[Path]:
    """Delete expired automated backups while always preserving at least keep_min latest."""
    current_time = now or datetime.now(UTC)
    cutoff = current_time - timedelta(days=retention_days)
    candidates = sorted(
        backup_dir.glob(f"{prefix}*.dump"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    removed: list[Path] = []
    for idx, dump_path in enumerate(candidates):
        if idx < keep_min:
            continue
        mtime = datetime.fromtimestamp(dump_path.stat().st_mtime, tz=UTC)
        if mtime < cutoff:
            sha_path = dump_path.with_suffix(".dump.sha256")
            dump_path.unlink(missing_ok=True)
            sha_path.unlink(missing_ok=True)
            removed.append(dump_path)
    return removed


def run_backup(
    *,
    container: str = "veritas-rag-postgres-1",
    db_user: str = "raguard",
    database: str = "raguard_db",
    backup_dir: Path = Path(r"D:\RAGuard\backups"),
    retention_days: int = 14,
    keep_min: int = 5,
    min_free_mb: int = 500,
) -> Path:
    backup_dir.mkdir(parents=True, exist_ok=True)
    free_mb = shutil.disk_usage(backup_dir).free // (1024 * 1024)
    if free_mb < min_free_mb:
        raise RuntimeError(
            f"Insufficient free disk space in {backup_dir}: {free_mb} MiB < {min_free_mb} MiB."
        )

    lock_path = backup_dir / ".backup.lock"
    with _exclusive_lock(lock_path):
        ts = datetime.now(UTC).strftime("%Y%m%d_%H%M%S")
        target_dump = backup_dir / f"{database}_auto_{ts}.dump"
        if target_dump.exists():
            raise FileExistsError(f"Refusing to overwrite existing backup: {target_dump}")

        tmp_container_path = f"/tmp/{database}_auto_{ts}.dump"
        _log("backup_started", database=database, container=container, target=str(target_dump))
        subprocess.run(
            ["docker", "exec", container, "pg_dump", "-U", db_user, "-d", database, "-Fc", "-f", tmp_container_path],
            check=True,
        )
        try:
            subprocess.run(["docker", "cp", f"{container}:{tmp_container_path}", str(target_dump)], check=True)
            with target_dump.open("rb") as dump_fh:
                list_res = subprocess.run(
                    ["docker", "exec", "-i", container, "pg_restore", "--list"],
                    stdin=dump_fh,
                    check=True,
                    capture_output=True,
                )
            toc_entries = len(list_res.stdout.splitlines())
        except Exception:
            if target_dump.exists():
                target_dump.unlink(missing_ok=True)
            raise
        finally:
            subprocess.run(["docker", "exec", container, "rm", "-f", tmp_container_path], check=False)

        sha = compute_sha256(target_dump)
        sha_file = target_dump.with_suffix(".dump.sha256")
        sha_file.write_text(f"{sha}  {target_dump.name}\n", encoding="utf-8")

        removed = apply_retention(
            backup_dir,
            prefix=f"{database}_auto_",
            retention_days=retention_days,
            keep_min=keep_min,
        )
        _log(
            "backup_completed",
            database=database,
            file=str(target_dump),
            size_bytes=target_dump.stat().st_size,
            sha256=sha,
            toc_entries=toc_entries,
            pruned_count=len(removed),
        )
        return target_dump


def main() -> None:
    parser = argparse.ArgumentParser(description="Automated PostgreSQL custom-format backup & retention")
    parser.add_argument("--container", default="veritas-rag-postgres-1")
    parser.add_argument("--user", default="raguard")
    parser.add_argument("--database", default="raguard_db")
    parser.add_argument("--backup-dir", default=r"D:\RAGuard\backups")
    parser.add_argument("--retention-days", type=int, default=14)
    parser.add_argument("--keep-min", type=int, default=5)
    args = parser.parse_args()
    run_backup(
        container=args.container,
        db_user=args.user,
        database=args.database,
        backup_dir=Path(args.backup_dir),
        retention_days=args.retention_days,
        keep_min=args.keep_min,
    )


if __name__ == "__main__":
    main()
