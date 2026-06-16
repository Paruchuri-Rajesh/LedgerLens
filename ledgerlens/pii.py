"""PII handling utilities.

Two jobs:
  * mask_*()  — produce display-safe versions of individual fields.
  * redact()  — scrub free text (e.g. an LLM prompt or response) before it is
                written to a log, so PII never lands in plaintext logs.

This is intentionally conservative: when in doubt, mask. The masking is
deterministic (no randomness) so audit entries remain stable.
"""
from __future__ import annotations

import re

# --- Field-level masking --------------------------------------------------

def mask_email(email: str) -> str:
    """ava.patel1021@example.com -> a***1@example.com"""
    if not email or "@" not in email:
        return "***"
    local, _, domain = email.partition("@")
    if len(local) <= 2:
        masked_local = local[0] + "*"
    else:
        masked_local = f"{local[0]}***{local[-1]}"
    return f"{masked_local}@{domain}"


def mask_phone(phone: str | None) -> str:
    if not phone:
        return "***"
    digits = re.sub(r"\D", "", phone)
    if len(digits) < 4:
        return "***"
    return f"***-***-{digits[-4:]}"


def mask_name(first: str, last: str) -> str:
    """'Ava', 'Patel' -> 'Ava P.'  (given name + last initial)."""
    last_initial = (last[:1] + ".") if last else ""
    return f"{first} {last_initial}".strip()


# --- Free-text redaction --------------------------------------------------

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"\+?\d[\d\-\.\s()]{7,}\d")
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
# 16/15-digit card-like sequences (allowing spaces/dashes).
_CARD_RE = re.compile(r"\b(?:\d[ -]*?){15,16}\b")


def _redact_phone(m: "re.Match") -> str:
    # Only treat as a phone number if it actually has enough digits (>= 10).
    # This avoids false-positives on ISO dates (e.g. 2026-06-05 = 8 digits) and
    # money amounts, which would otherwise be mistaken for phone numbers.
    digits = re.sub(r"\D", "", m.group(0))
    return "[REDACTED_PHONE]" if len(digits) >= 10 else m.group(0)


def redact(text: str) -> str:
    """Replace emails, phones, SSNs, and card-like numbers with placeholders."""
    if not text:
        return text
    text = _SSN_RE.sub("[REDACTED_SSN]", text)
    text = _CARD_RE.sub("[REDACTED_CARD]", text)
    text = _EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    text = _PHONE_RE.sub(_redact_phone, text)
    return text
