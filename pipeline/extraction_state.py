"""Persistent extraction watermark and run-state helpers."""
from __future__ import annotations

import json
import os
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise ValueError(f"watermark state must be a JSON object: {path}")
    return payload


def load_watermark(path: Path, table: str, column: str) -> str | None:
    """Return the last successful watermark for a table/column pair."""
    payload = _read(path)
    return payload.get("tables", {}).get(table, {}).get(column)


def save_watermark(path: Path, table: str, column: str, value: str, run_id: str) -> None:
    """Persist a successful extraction watermark atomically."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with watermark_lock(path):
        payload = _read(path)
        payload.setdefault("version", 1)
        payload.setdefault("tables", {})
        payload["tables"].setdefault(table, {})[column] = value
        payload["last_successful_run_id"] = run_id
        payload["updated_at"] = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        temporary.replace(path)


@contextmanager
def watermark_lock(path: Path, timeout_seconds: float = 10.0):
    """Prevent concurrent watermark writers using an atomic lock file."""
    lock = path.with_suffix(path.suffix + ".lock")
    deadline = time.monotonic() + timeout_seconds
    handle = None
    while handle is None:
        try:
            handle = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(handle, str(os.getpid()).encode("ascii"))
        except FileExistsError:
            if time.monotonic() >= deadline:
                raise TimeoutError(f"timed out waiting for watermark lock: {lock}")
            time.sleep(0.05)
    try:
        yield
    finally:
        os.close(handle)
        lock.unlink(missing_ok=True)
