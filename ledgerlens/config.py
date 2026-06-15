"""Central configuration for LedgerLens.

All tunables live here so the rest of the codebase never reaches into the
environment directly. Secrets (the Anthropic API key) are read from the
environment only — never hard-coded, never logged.
"""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv()  # load a local .env if present (never commit it)
except Exception:  # pragma: no cover - dotenv is optional
    pass

# --- Paths ----------------------------------------------------------------
ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
DB_PATH = DATA_DIR / "ledger.db"
OUTBOX_DIR = DATA_DIR / "outbox"          # where dry-run reminder emails land
AUDIT_LOG_PATH = DATA_DIR / "audit.log.jsonl"
REPORTS_DIR = ROOT_DIR / "reports"
DOCS_DIR = ROOT_DIR / "docs"

for _d in (DATA_DIR, OUTBOX_DIR, REPORTS_DIR, DOCS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# --- Model ----------------------------------------------------------------
# Default to the latest, most capable Claude model. The exact ID can be
# overridden via env without touching code.
MODEL_ID = os.environ.get("LEDGERLENS_MODEL", "claude-opus-4-8")

# --- Runtime mode ---------------------------------------------------------
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY")

# Force the deterministic, no-network mock path even if a key is present.
FORCE_OFFLINE = os.environ.get("LEDGERLENS_OFFLINE", "").lower() in {"1", "true", "yes"}

# Real email dispatch is OFF by default. Outreach writes .eml files to the
# outbox and logs them — a hard guardrail against accidentally emailing real
# customers from a demo/test run.
ENABLE_REAL_EMAIL = os.environ.get("LEDGERLENS_SEND_EMAIL", "").lower() in {"1", "true", "yes"}

# --- Business rules -------------------------------------------------------
# "Today" can be pinned for reproducible demos; defaults to the real date.
_TODAY_OVERRIDE = os.environ.get("LEDGERLENS_TODAY")  # e.g. "2026-06-13"
DUE_SOON_WINDOW_DAYS = int(os.environ.get("LEDGERLENS_DUE_WINDOW", "30"))
ORG_NAME = os.environ.get("LEDGERLENS_ORG", "Northwind Services")
BILLING_EMAIL = os.environ.get("LEDGERLENS_FROM", "billing@northwind.example.com")


def today() -> date:
    """Return the reference 'today'. Pinned via LEDGERLENS_TODAY for demos."""
    if _TODAY_OVERRIDE:
        return date.fromisoformat(_TODAY_OVERRIDE)
    return date.today()


def is_offline() -> bool:
    """True when we should use the deterministic mock instead of the API."""
    return FORCE_OFFLINE or not ANTHROPIC_API_KEY
