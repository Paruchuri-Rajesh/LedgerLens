"""Capability 1 — Automated Outreach.

Scan the AR ledger for overdue accounts, draft a personalized reminder email
for each, and dispatch it. Dispatch is **dry-run by default**: messages are
written as ``.eml`` files to ``data/outbox/`` and recorded in the audit log.
Real SMTP sending is gated behind ``LEDGERLENS_SEND_EMAIL=1`` so a demo can
never email a real customer by accident.

The email body is drafted by the LLM (Groq) when an API key is available; otherwise a
deterministic template is used so the pipeline still runs end-to-end offline.
The LLM is given only the *minimum* data needed (first name, amounts, dates) —
a least-privilege prompt.
"""
from __future__ import annotations

import re
from datetime import date
from email.message import EmailMessage
from pathlib import Path

from . import audit, config, ledger, llm, pii

EMAIL_SYSTEM = (
    "You are the billing communications assistant for {org}. You write brief, "
    "warm, professional payment reminders for overdue invoices. Rules: be "
    "respectful and non-threatening; never invent amounts, dates, or policies "
    "beyond what is provided; do not include payment-card numbers or any "
    "sensitive identifiers; sign as 'The Billing Team'. Output only the email "
    "body (no subject line, no markdown)."
)


def find_overdue_accounts(as_of: date | None = None) -> list[dict]:
    return ledger.get_overdue_accounts(as_of)


def _charge_lines(customer_id: int) -> list[dict]:
    ref = config.today()
    return [
        c for c in ledger.get_charges(customer_id)
        if c["outstanding"] > 0 and date.fromisoformat(c["due_date"]) < ref
    ]


def draft_email_body(account: dict, charges: list[dict]) -> str:
    """Return a personalized reminder body — via the LLM, or a template offline."""
    first = account["first_name"]
    total = account["overdue_amount"]
    items = "\n".join(
        f"  - {c['description']} ({c['charge_type']}): ${c['outstanding']:.2f}, "
        f"was due {c['due_date']}"
        for c in charges
    )
    if config.is_offline():
        return _template_body(first, total, items)

    user = (
        f"Draft a payment reminder for {first}.\n"
        f"Total past-due balance: ${total:.2f}.\n"
        f"Itemized overdue charges:\n{items}\n"
        f"Payment portal: https://pay.{config.ORG_NAME.split()[0].lower()}.example.com\n"
        "Keep it under 130 words."
    )
    try:
        return llm.complete_text(
            EMAIL_SYSTEM.format(org=config.ORG_NAME), user, max_tokens=600
        )
    except Exception:
        # Never let an API hiccup stop collections — fall back to the template.
        return _template_body(first, total, items)


def _template_body(first: str, total: float, items: str) -> str:
    return (
        f"Dear {first},\n\n"
        f"This is a friendly reminder from the {config.ORG_NAME} Billing Team "
        f"that your account currently has a past-due balance of ${total:.2f}. "
        f"The following charges are overdue:\n\n"
        f"{items}\n\n"
        f"Please submit payment at your earliest convenience through our "
        f"payment portal, or contact us if you would like to discuss a payment "
        f"plan or believe this is in error.\n\n"
        f"Thank you,\nThe Billing Team"
    )


def build_message(account: dict, body: str) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = config.BILLING_EMAIL
    msg["To"] = account["email"]
    msg["Subject"] = (
        f"Reminder: past-due balance of ${account['overdue_amount']:.2f} "
        f"on your {config.ORG_NAME} account"
    )
    msg.set_content(body)
    return msg


def _write_outbox(account: dict, msg: EmailMessage) -> Path:
    safe = re.sub(r"[^0-9A-Za-z]", "_", account["email"])
    path = config.OUTBOX_DIR / f"{account['customer_id']}_{safe}.eml"
    path.write_text(msg.as_string(), encoding="utf-8")
    return path


def _send_smtp(msg: EmailMessage) -> None:  # pragma: no cover - opt-in path
    import os
    import smtplib

    host = os.environ.get("SMTP_HOST", "localhost")
    port = int(os.environ.get("SMTP_PORT", "25"))
    with smtplib.SMTP(host, port) as s:
        s.send_message(msg)


def run_outreach(limit: int | None = None, *, actor: str = "scheduler") -> list[dict]:
    """Generate + dispatch reminders for all overdue accounts.

    Returns a list of per-customer result dicts (for the CLI / report).
    """
    accounts = find_overdue_accounts()
    if limit is not None:
        accounts = accounts[:limit]

    results: list[dict] = []
    for acct in accounts:
        # Skip customers whose account is closed — a simple policy guardrail.
        if acct["account_status"] == "closed":
            continue
        charges = _charge_lines(acct["customer_id"])
        if not charges:
            continue
        body = draft_email_body(acct, charges)
        msg = build_message(acct, body)

        outbox_path = _write_outbox(acct, msg)
        mode = "dry_run"
        if config.ENABLE_REAL_EMAIL:
            _send_smtp(msg)
            mode = "smtp_sent"

        audit.record(
            "outreach.dispatch",
            actor=actor,
            customer_id=acct["customer_id"],
            detail=f"Reminder for ${acct['overdue_amount']:.2f} via {mode}",
            metadata={
                "to": pii.mask_email(acct["email"]),
                "amount": acct["overdue_amount"],
                "mode": mode,
            },
        )
        results.append({
            "customer_id": acct["customer_id"],
            "name": pii.mask_name(acct["first_name"], acct["last_name"]),
            "to": pii.mask_email(acct["email"]),
            "overdue_amount": acct["overdue_amount"],
            "mode": mode,
            "outbox": str(outbox_path),
            "preview": body[:160].replace("\n", " ") + "…",
        })
    return results
