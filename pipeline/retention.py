"""Controlled local retention checks for pipeline logs and quarantine artifacts."""
from __future__ import annotations

import json
import os
import time
import shutil
import fnmatch
from dataclasses import dataclass
from pathlib import Path


DEFAULT_POLICY_PATH = Path("documentation/load/retention-policy.json")
RETENTION_DIRECTORIES = (
    Path("documentation/logs"),
    Path("documentation/transformation/logs"),
    Path("documentation/load/logs"),
    Path("pipeline/transformed"),
)


@dataclass(frozen=True)
class RetentionCandidate:
    path: str
    age_days: float
    action: str = "DELETE_AFTER_RETENTION"


def load_policy(path: Path = DEFAULT_POLICY_PATH) -> dict[str, object]:
    """Load the versioned retention and operator-access policy."""
    with path.open(encoding="utf-8") as handle:
        policy = json.load(handle)
    for key in ("log_retention_days", "audit_retention_days", "authorized_operators"):
        if key not in policy:
            raise ValueError(f"retention policy missing {key}")
    if int(policy["log_retention_days"]) < 1 or int(policy["audit_retention_days"]) < 1:
        raise ValueError("retention policy days must be greater than zero")
    if not isinstance(policy["authorized_operators"], list) or not policy["authorized_operators"]:
        raise ValueError("retention policy must define authorized_operators")
    return policy


def authorize_operator(operator: str | None, policy: dict[str, object]) -> str:
    """Require an explicitly named operator present in the policy allowlist."""
    actual = operator or os.getenv("VISTABALAYAN_RETENTION_OPERATOR")
    allowed = {str(item) for item in policy["authorized_operators"]}
    if not actual or actual not in allowed:
        raise PermissionError("operator is not authorized by the retention policy")
    return actual


def find_expired(root: Path, retention_days: int, now: float | None = None, directories: tuple[Path, ...] = RETENTION_DIRECTORIES) -> list[RetentionCandidate]:
    if retention_days < 1:
        raise ValueError("retention_days must be greater than zero")
    current = time.time() if now is None else now
    cutoff = current - retention_days * 86400
    candidates: list[RetentionCandidate] = []
    for relative_dir in directories:
        directory = root / relative_dir
        if not directory.exists():
            continue
        for path in directory.iterdir():
            if not path.is_file() or path.name == ".gitkeep":
                continue
            modified = path.stat().st_mtime
            if modified < cutoff:
                candidates.append(RetentionCandidate(str(path), round((current - modified) / 86400, 3)))
    return sorted(candidates, key=lambda item: item.path)


def apply_retention(root: Path, retention_days: int | None = None, apply: bool = False, archive_dir: Path | None = None, policy_path: Path = DEFAULT_POLICY_PATH, operator: str | None = None) -> dict[str, object]:
    policy = load_policy(policy_path)
    explicit_days = retention_days is not None
    days = int(retention_days or policy["log_retention_days"])
    authorized_operator = authorize_operator(operator, policy) if apply else None
    if apply and bool(policy.get("archive_before_delete", True)) and archive_dir is None:
        archive_dir = root / "documentation" / "archive" / "retention"
    if explicit_days:
        candidates = find_expired(root, days)
    else:
        log_dirs = (Path("documentation/logs"), Path("documentation/transformation/logs"))
        load_dirs = (Path("documentation/load/logs"), Path("pipeline/transformed"))
        candidates = find_expired(root, int(policy["log_retention_days"]), directories=log_dirs)
        candidates.extend(find_expired(root, int(policy.get("load_retention_days", policy["log_retention_days"])), directories=load_dirs))
        candidates.sort(key=lambda item: item.path)
    hold_patterns = [str(item) for item in policy.get("investigation_hold_paths", [])]
    held = [candidate for candidate in candidates if any(fnmatch.fnmatch(str(Path(candidate.path).relative_to(root)), pattern) for pattern in hold_patterns)]
    candidates = [candidate for candidate in candidates if candidate not in held]
    deleted: list[str] = []
    if apply:
        for candidate in candidates:
            path = Path(candidate.path)
            if path.exists():
                if archive_dir is not None:
                    relative = path.relative_to(root)
                    archive_path = archive_dir / relative
                    archive_path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(path, archive_path)
                path.unlink()
                deleted.append(candidate.path)
    return {
        "status": "SUCCESS",
        "retention_days": days,
        "policy_path": str(policy_path),
        "authorized_operator": authorized_operator,
        "dry_run": not apply,
        "archive_dir": str(archive_dir) if archive_dir else None,
        "candidates": [candidate.__dict__ for candidate in candidates],
        "deleted": deleted,
        "held": [candidate.__dict__ for candidate in held],
    }
