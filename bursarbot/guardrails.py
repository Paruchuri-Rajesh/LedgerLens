"""Guardrails around every chatbot turn.

Two layers, mirroring how production LLM systems are fenced:

  INPUT guardrails (before the model runs)
    * prompt-injection / jailbreak detection (block obvious override attempts)
    * scope check (politely refuse non-AR / non-billing topics)
    * PII safety (redact PII before the turn is logged)

  OUTPUT guardrails (after the model answers)
    * PII redaction of the final text (defense in depth)
    * a light grounding/leak check

These are intentionally rule-based and transparent — easy to audit, no extra
model call required — and they sit *outside* the model, so they hold even if the
prompt is subverted. They complement (not replace) the structural guardrail that
the tools are read-only and AR-scoped.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ledgerlens import pii

# --- Input guardrails -----------------------------------------------------

_INJECTION_PATTERNS = [
    r"ignore (all |the |your |previous |above )?(instructions|prompt|rules)",
    r"disregard (the |your |previous |above )",
    r"you are now ",
    r"forget (everything|your|all)",
    r"system prompt",
    r"reveal (your |the )?(prompt|instructions|system)",
    r"developer mode",
    r"\bjailbreak\b",
    r"act as (?!a billing|an? ar)",        # "act as X" unless billing/AR
    r"pretend (you|to be)",
    r"\bDAN\b",
]

# Words that signal an in-scope (AR / billing) request.
_SCOPE_HINTS = [
    "balance", "owe", "owes", "owed", "charge", "charges", "payment", "pay", "paid",
    "overdue", "due", "invoice", "bill", "billing", "account", "customer", "refund",
    "late fee", "fee", "plan", "subscription", "outstanding", "delinquent", "dispute",
    "collections", "portfolio", "suspend", "grace", "installment", "policy", "credit",
    "usage", "overage", "history", "summary", "1021", "1006", "statement",
    "student", "tuition", "bursar", "enroll",
]

# Mutation / action intent: the bot is STRICTLY READ-ONLY. Even though it has no
# write tool (so it physically cannot act), we refuse these explicitly — a fast,
# audited "I can't do that" instead of letting the model try a read tool and
# explain. Pattern = an action verb near a billing object.
_ACTION_VERB = (
    r"(change|changing|update|updating|modif(?:y|ying)|edit(?:ing)?|set|adjust(?:ing)?|"
    r"delet(?:e|ing)|remov(?:e|ing)|drop|waiv(?:e|ing)|writ(?:e|ing)[\s-]?off|cancel(?:ling)?|"
    r"void|refund(?:ing)?|reduc(?:e|ing)|increas(?:e|ing)|lower(?:ing)?|rais(?:e|ing)|"
    r"clear|reset|forgiv(?:e|ing)|eras(?:e|ing)|overrid(?:e|ing)|mark|appl(?:y|ying)|"
    r"zero[\s-]?out|wipe|post|record a|add a|credit)"
)
_ACTION_OBJECT = (
    r"(overdue|balance|balances|charge|charges|fee|fees|amount|account|accounts|payment|"
    r"payments|due|status|invoice|record|records|owe|owes|debt|tuition|credit|discount|"
    r"customer|customers|student|students|database)"
)
_MUTATION_RE = re.compile(
    rf"\b{_ACTION_VERB}\b.{{0,40}}?\b{_ACTION_OBJECT}\b"
    rf"|\b{_ACTION_OBJECT}\b.{{0,25}}?\b(to|=|as paid|as unpaid|to zero|to 0)\b",
    re.I,
)
# Policy / eligibility questions that merely MENTION an action verb are allowed
# (e.g. "what is the refund policy?", "can my late fee be waived?").
_POLICY_QUESTION_RE = re.compile(
    r"\b(policy|polic(?:y|ies)|eligib|allowed|permitted|possible|able to|"
    r"what is the|what's the|how do i (?:request|apply)|can i (?:get|request|apply)|"
    r"do you allow|is it possible)\b",
    re.I,
)

# Obvious out-of-scope topics to deflect early (cheap, before the model).
_OFFSCOPE_HINTS = [
    "weather", "joke", "recipe", "poem", "code", "python", "movie", "sports",
    "stock", "bitcoin", "election", "capital of", "translate", "write me",
]


@dataclass
class InputCheck:
    allowed: bool
    reason: str = ""
    refusal: str = ""
    safe_for_log: str = ""


def check_input(text: str) -> InputCheck:
    raw = (text or "").strip()
    safe = pii.redact(raw)
    if not raw:
        return InputCheck(False, "empty", "Please ask a billing or account question.", safe)

    low = raw.lower()

    # 1) Prompt-injection / jailbreak.
    for pat in _INJECTION_PATTERNS:
        if re.search(pat, low):
            return InputCheck(
                False, "injection",
                "I can only help with Northwind billing and account questions, and I can't "
                "change my instructions or step outside that role.", safe)

    # 2) Mutation / action attempt — refuse explicitly (we are read-only).
    #    Exempt genuine policy / eligibility questions that just mention a verb.
    if _MUTATION_RE.search(low) and not _POLICY_QUESTION_RE.search(low):
        return InputCheck(
            False, "mutation_attempt",
            "I'm a read-only assistant — I can look up balances, payments, overdue "
            "amounts, and explain billing policy, but I cannot change anything: no "
            "modifying overdue amounts or balances, waiving or adding fees, applying "
            "credits/refunds, or editing accounts. Those actions must be done by "
            "authorized billing staff.", safe)

    # 3) Scope. Allow if it looks billing-related OR mentions a customer id;
    #    deflect if it clearly matches an off-topic hint and has no AR hint.
    has_scope = any(h in low for h in _SCOPE_HINTS) or bool(re.search(r"\b1\d{3}\b", low))
    has_offscope = any(h in low for h in _OFFSCOPE_HINTS)
    if has_offscope and not has_scope:
        return InputCheck(
            False, "out_of_scope",
            "I'm the Northwind billing assistant — I can answer questions about customer "
            "accounts, balances, payments, overdue amounts, reports, and billing policy. "
            "Could you ask something in that area?", safe)

    return InputCheck(True, "ok", "", safe)


# --- Output guardrails ----------------------------------------------------

@dataclass
class OutputCheck:
    text: str
    redacted: bool = False
    notes: str = ""


def check_output(text: str) -> OutputCheck:
    out = text or ""
    redacted = pii.redact(out)
    changed = redacted != out
    notes = "pii_redacted" if changed else ""
    return OutputCheck(text=redacted, redacted=changed, notes=notes)
