"""Append-only audit logging.

Every privileged action (outreach dispatch, inquiry, tool call, report
generation) writes one JSON line here. The log is the accountability backbone
of the system: who did what, when, against which (masked) target.

Design choices:
  * Append-only JSONL — easy to ship to a SIEM, hard to silently rewrite.
  * Free-text fields are run through pii.redact() before they are stored.
  * Targets are stored masked (e.g. customer id is fine; email is masked).
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import config, pii


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def record(
    action: str,
    *,
    actor: str = "system",
    customer_id: int | None = None,
    detail: str = "",
    metadata: dict[str, Any] | None = None,
    log_path: Path | None = None,
) -> dict:
    """Write a single audit entry and return it.

    Parameters
    ----------
    action : machine-readable verb, e.g. "outreach.dispatch", "inquiry.ask".
    actor  : who initiated it (a staff username in a real deployment).
    customer_id : subject of the action, if any.
    detail : human-readable note (redacted before storage).
    metadata : extra structured context (redacted recursively for strings).
    """
    entry = {
        "ts": _now(),
        "actor": actor,
        "action": action,
        "customer_id": customer_id,
        "detail": pii.redact(detail) if detail else "",
        "metadata": _redact_metadata(metadata or {}),
    }
    path = log_path or config.AUDIT_LOG_PATH
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")
    return entry


def _redact_metadata(md: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in md.items():
        out[k] = pii.redact(v) if isinstance(v, str) else v
    return out


def tail(n: int = 20, log_path: Path | None = None) -> list[dict]:
    """Return the last n audit entries (for the CLI `audit` command)."""
    path = log_path or config.AUDIT_LOG_PATH
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines[-n:]]
