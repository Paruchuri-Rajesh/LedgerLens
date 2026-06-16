"""Vetted, read-only tools exposed to the inquiry LLM.

Design principle: **the model never writes SQL.** Instead it chooses from a
small set of typed, parameterized functions that we control. This is the core
security boundary for the NLP capability:

  * No free-form query => no SQL injection, no destructive statements.
  * Every tool is read-only and scoped to AR / billing data.
  * Inputs are validated (ints coerced, strings bounded) before they touch
    the database.

``TOOL_SCHEMAS`` is the neutral tool schema (converted to the provider's
format in ``llm.py``); ``execute_tool`` is the
dispatcher the agent loop calls. The two are kept in lockstep.
"""
from __future__ import annotations

from . import ledger

TOOL_SCHEMAS: list[dict] = [
    {
        "name": "get_account_summary",
        "description": (
            "Get a full financial summary for ONE customer by their numeric "
            "customer ID: profile, every charge with its outstanding balance, "
            "and totals (charged, paid, outstanding, overdue). Use this for "
            "questions about a specific customer's account or balance."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "customer_id": {"type": "integer", "description": "Numeric customer ID, e.g. 1021"}
            },
            "required": ["customer_id"],
        },
    },
    {
        "name": "get_payment_history",
        "description": (
            "List all payments a specific customer has made, newest first, with "
            "amount, date, method, and which charge the payment was applied to."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "customer_id": {"type": "integer", "description": "Numeric customer ID"}
            },
            "required": ["customer_id"],
        },
    },
    {
        "name": "search_customers_by_name",
        "description": (
            "Find customers whose first or last name matches a query string. "
            "Use this to resolve a name to a customer ID before looking up an "
            "account. Returns up to 25 matches."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Full or partial name"}
            },
            "required": ["name"],
        },
    },
    {
        "name": "get_customers_with_charge_type",
        "description": (
            "List customers who have a charge of a given type. Charge types: "
            "subscription, support plan, usage overage, hardware, setup fee, "
            "late fee. By default returns only customers with an OUTSTANDING "
            "balance of that type — answers questions like 'which customers "
            "have outstanding usage overage charges?'."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "charge_type": {"type": "string", "description": "e.g. 'usage overage'"},
                "only_outstanding": {
                    "type": "boolean",
                    "description": "If true (default), only those still owing.",
                },
            },
            "required": ["charge_type"],
        },
    },
    {
        "name": "get_overdue_accounts",
        "description": (
            "List every customer with at least one past-due, unpaid charge as of "
            "today, with their total overdue amount. Use for collection/"
            "delinquency questions."
        ),
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_balances_due_within",
        "description": (
            "List charges with an outstanding balance coming due within the next "
            "N days (from today). Use for upcoming-due / cash-flow questions."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "days": {"type": "integer", "description": "Look-ahead window, e.g. 30"}
            },
            "required": ["days"],
        },
    },
    {
        "name": "portfolio_stats",
        "description": (
            "High-level totals across the whole customer base: counts, total "
            "outstanding, overdue and due-soon aggregates. Use for "
            "'how much is outstanding overall?' style questions."
        ),
        "input_schema": {"type": "object", "properties": {}},
    },
]

TOOL_NAMES = {t["name"] for t in TOOL_SCHEMAS}


def execute_tool(name: str, args: dict) -> object:
    """Validate + dispatch a tool call. Raises on unknown tool or bad input."""
    if name not in TOOL_NAMES:
        raise ValueError(f"Unknown tool: {name}")

    if name == "get_account_summary":
        result = ledger.get_account_summary(_as_int(args, "customer_id"))
        return result or {"error": "No such customer."}

    if name == "get_payment_history":
        return ledger.get_payment_history(_as_int(args, "customer_id"))

    if name == "search_customers_by_name":
        return ledger.search_customers_by_name(_as_str(args, "name"))

    if name == "get_customers_with_charge_type":
        only = bool(args.get("only_outstanding", True))
        return ledger.get_customers_with_charge_type(_as_str(args, "charge_type"), only_outstanding=only)

    if name == "get_overdue_accounts":
        return ledger.get_overdue_accounts()

    if name == "get_balances_due_within":
        days = _as_int(args, "days")
        if not (0 < days <= 365):
            raise ValueError("days must be between 1 and 365")
        return ledger.get_balances_due_within(days)

    if name == "portfolio_stats":
        return ledger.portfolio_stats()

    raise ValueError(f"Unhandled tool: {name}")  # pragma: no cover


def _as_int(args: dict, key: str) -> int:
    try:
        return int(args[key])
    except (KeyError, TypeError, ValueError):
        raise ValueError(f"'{key}' must be an integer")


def _as_str(args: dict, key: str) -> str:
    val = args.get(key)
    if not isinstance(val, str) or not val.strip():
        raise ValueError(f"'{key}' must be a non-empty string")
    return val.strip()[:80]  # bound length defensively
