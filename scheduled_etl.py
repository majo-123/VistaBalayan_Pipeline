"""One gated ETL run for a Windows Task Scheduler daily 04:00 Asia/Manila job.

Installation is separate: scripts/install_schedule.ps1. This process never
changes the operational source; it publishes a local SQLite snapshot only after
all ETL gates and the reporting-target read-back pass.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager, closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
TABLES = ("establishments", "visitor_reports", "accommodation_reports", "room_occupancy_details")
PUBLISHED_RELATIVE = Path("pipeline/loaded/vistabalayan_reporting.sqlite")


def source_environment(env_file: Path, inherited: dict[str, str] | None = None) -> dict[str, str]:
    """Require a local low-privilege source configuration, not inherited keys.

    The ETL's dotenv loader does not overwrite environment variables and prefers
    SERVICE_ROLE_KEY. Remove inherited Supabase settings so it reads only this
    explicitly selected .env; never log or return credential contents.
    """
    values: dict[str, str] = {}
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        values[name.strip()] = value.strip().strip('"').strip("'")
    if "SUPABASE_SERVICE_ROLE_KEY" in values or "SUPABASE_KEY" in values:
        raise ValueError("Scheduled ETL refuses service-role and generic Supabase keys in its .env")
    if not values.get("SUPABASE_URL") or not (values.get("SUPABASE_ANON_KEY") or values.get("SUPABASE_PUBLISHABLE_KEY")):
        raise ValueError("Scheduled ETL requires local SUPABASE_URL and anon/publishable key")
    environment = dict(os.environ if inherited is None else inherited)
    for name in tuple(environment):
        if name.startswith("SUPABASE_") or name == "BATCH_SIZE":
            environment.pop(name)
    return environment


@contextmanager
def single_instance(path: Path):
    """Use an OS-managed lock; a crashed run cannot leave a stale lock."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        handle.seek(0)
        handle.write(b"\0")
        handle.flush()
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            handle.seek(0)
            if os.name == "nt":
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def verify_snapshot(target: Path, handover_path: Path, result: dict) -> dict:
    handover = json.loads(handover_path.read_text(encoding="utf-8"))
    if handover.get("status") != "APPROVED" or handover.get("acceptance_decision") != "APPROVED":
        raise ValueError("Transformation handover is not approved")
    batch_id = handover.get("batch_id")
    if not batch_id or result.get("stage") != "complete" or result.get("overall_status") != "PASS":
        raise ValueError("ETL did not complete with an approved batch")
    uri = "file:" + target.resolve().as_posix() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Reporting SQLite integrity check failed")
        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Reporting SQLite foreign key check failed")
        counts = {table: db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in TABLES}
        load = db.execute("SELECT batch_id, status, transformation_run_id FROM load_log ORDER BY rowid DESC LIMIT 1").fetchone()
    if not load or load != (batch_id, "SUCCESS", handover.get("transformation_run_id")):
        raise ValueError("Reporting target load audit does not match the handover")
    if counts != handover.get("record_counts"):
        raise ValueError("Reporting target counts do not match the approved handover")
    return {"batch_id": batch_id, "transformation_run_id": load[2], "table_rows": counts}


def publish_snapshot(candidate: Path, published: Path, backup: Path) -> None:
    published.parent.mkdir(parents=True, exist_ok=True)
    if published.exists():
        with closing(sqlite3.connect("file:" + published.resolve().as_posix() + "?mode=ro", uri=True)) as source:
            with closing(sqlite3.connect(backup)) as destination:
                source.backup(destination)
    if any(Path(str(candidate) + suffix).exists() for suffix in ("-wal", "-shm", "-journal")):
        raise ValueError("Candidate database has an active SQLite sidecar; not safe to publish")
    # Both files are under the same checkout/volume. On Windows this fails safely
    # if another process holds the published file open; the old target remains.
    os.replace(candidate, published)


def run_once(root: Path = ROOT, env_path: Path | None = None, timeout: int = 3600) -> dict:
    root = root.resolve()
    env_file = (env_path or root / ".env").resolve()
    if not (root / "main.py").is_file() or not env_file.is_file():
        raise FileNotFoundError("Application main.py or local .env is missing; scheduled run not started")
    child_env = source_environment(env_file)
    runs = root / ".verification_run" / "scheduled"
    with single_instance(runs / ".lock"):
        run_dir = runs / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:8])
        run_dir.mkdir(parents=True, exist_ok=False)
        argv = [sys.executable, str(root / "main.py"), "all", "--env", str(env_file),
                "--source-schema", str(root / "documentation" / "source_schema.csv"),
                "--source-constraints", str(root / "documentation" / "source_constraints.csv"),
                "--raw-dir", str(run_dir / "raw"), "--sqlite-output", str(run_dir / "staging.sqlite"),
                "--log-dir", str(run_dir / "logs"), "--transform-output", str(run_dir / "transformed"),
                "--load-target", str(run_dir / "loaded.sqlite"), "--load-log-dir", str(run_dir / "load_logs")]
        summary = {"status": "FAILED", "run_directory": str(run_dir), "published_target": str(root / PUBLISHED_RELATIVE),
                   "started_at_utc": datetime.now(timezone.utc).isoformat()}
        try:
            proc = subprocess.run(argv, cwd=root, env=child_env, capture_output=True, text=True, timeout=timeout, check=False)
            # Full CLI output is local-only and may contain source diagnostics.
            (run_dir / "etl-result.json").write_text(proc.stdout, encoding="utf-8")
            if proc.stderr:
                (run_dir / "etl-stderr.txt").write_text(proc.stderr, encoding="utf-8")
            try:
                result = json.loads(proc.stdout)
            except json.JSONDecodeError:
                result = {}
            if isinstance(result, dict):
                summary["stage"] = result.get("stage")
                extraction = result.get("extraction") or {}
                transformation = result.get("transformation") or {}
                if isinstance(extraction, dict):
                    summary["extraction_decision"] = extraction.get("acceptance_decision")
                if isinstance(transformation, dict):
                    summary["transformation_decision"] = transformation.get("acceptance_decision")
                    summary["quarantine_count"] = transformation.get("quarantine_count")
            else:
                result = {}
            if proc.returncode != 0:
                raise RuntimeError(f"ETL approval gate or process failed (exit {proc.returncode})")
            verified = verify_snapshot(run_dir / "loaded.sqlite", run_dir / "transformed" / "handover.json", result)
            publish_snapshot(run_dir / "loaded.sqlite", root / PUBLISHED_RELATIVE, run_dir / "previous_snapshot.sqlite")
            summary.update(status="SUCCESS", **verified)
        except (OSError, ValueError, RuntimeError, sqlite3.Error, subprocess.TimeoutExpired) as exc:
            # Do not print source exception text or secret-bearing stderr in the task log.
            summary["error_type"] = type(exc).__name__
        summary["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
        (run_dir / "schedule-result.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="One gated ETL run for the daily Windows Task Scheduler job")
    parser.add_argument("--run", action="store_true", help="Execute once; without this flag, show the plan only")
    parser.add_argument("--env", type=Path, help="Local untracked source .env; default: this checkout's .env")
    args = parser.parse_args()
    if not args.run:
        print(json.dumps({"mode": "preview", "schedule": "daily 04:00 Asia/Manila (installed separately)",
                          "source": "configured PostgREST credential (must be read-only)", "target": str(ROOT / PUBLISHED_RELATIVE),
                          "env_present": (args.env or ROOT / ".env").is_file(),
                          "task_registered_by_this_command": False}, indent=2))
        return 0
    try:
        result = run_once(env_path=args.env)
    except (OSError, ValueError) as exc:
        print(json.dumps({"status": "FAILED", "error_type": type(exc).__name__}))
        return 1
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "SUCCESS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
