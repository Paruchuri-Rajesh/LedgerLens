"""LangChain tools for BursarBot.

Each tool is a thin, typed, read-only wrapper. The structured-data tools delegate
to LedgerLens's ``ledger`` module (the single source of financial truth); the
policy tool delegates to the vectorless RAG retriever. The model can ONLY act
through these tools — there is no SQL, no write path, and no way to leave the
AR / billing scope.

Pydantic argument schemas give LangChain typed validation for free, which is our
first input guardrail at the tool boundary.
"""
from __future__ import annotations

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from ledgerlens import ledger

from . import rag

# --- Argument schemas (typed validation) ----------------------------------

class CustomerId(BaseModel):
    customer_id: int = Field(..., description="Numeric customer ID, e.g. 1021")


class NameQuery(BaseModel):
    name: str = Field(..., description="Full or partial customer name", max_length=80)


class ChargeTypeQuery(BaseModel):
    charge_type: str = Field(..., description="e.g. 'usage overage', 'support plan', 'late fee'")
    only_outstanding: bool = Field(True, description="If true (default), only customers still owing.")


class DaysQuery(BaseModel):
    days: int = Field(..., ge=1, le=365, description="Look-ahead window in days, 1..365")


class PolicyQuery(BaseModel):
    question: str = Field(..., description="A billing/collections POLICY question, e.g. 'what is the late fee grace period?'")


# --- Tool implementations -------------------------------------------------

def _account_summary(customer_id: int) -> dict:
    return ledger.get_account_summary(customer_id) or {"error": "No such customer."}


def _payment_history(customer_id: int) -> list[dict]:
    return ledger.get_payment_history(customer_id)


def _search_by_name(name: str) -> list[dict]:
    return ledger.search_customers_by_name(name.strip()[:80])


def _charge_type(charge_type: str, only_outstanding: bool = True) -> list[dict]:
    return ledger.get_customers_with_charge_type(charge_type, only_outstanding=only_outstanding)


def _overdue() -> list[dict]:
    return ledger.get_overdue_accounts()


def _due_within(days: int) -> list[dict]:
    return ledger.get_balances_due_within(int(days))


def _portfolio() -> dict:
    return ledger.portfolio_stats()


def _policy_lookup(question: str) -> str:
    """Vectorless RAG: retrieve grounded policy text to answer a policy question."""
    sections = rag.retrieve(question)
    return rag.format_context(sections)


def build_tools() -> list[StructuredTool]:
    return [
        StructuredTool.from_function(
            func=_account_summary, name="get_account_summary", args_schema=CustomerId,
            description="Full financial summary for ONE customer by numeric ID: profile, every "
                        "charge with its outstanding balance, and totals (charged/paid/outstanding/overdue)."),
        StructuredTool.from_function(
            func=_payment_history, name="get_payment_history", args_schema=CustomerId,
            description="List all payments a specific customer made, newest first, with amount, "
                        "date, method, and which charge it was applied to."),
        StructuredTool.from_function(
            func=_search_by_name, name="search_customers_by_name", args_schema=NameQuery,
            description="Resolve a full or partial customer name to customer IDs (up to 25 matches). "
                        "Use before looking up an account when given a name."),
        StructuredTool.from_function(
            func=_charge_type, name="get_customers_with_charge_type", args_schema=ChargeTypeQuery,
            description="List customers who have a charge of a given type (subscription, support plan, "
                        "usage overage, hardware, setup fee, late fee). Defaults to only those still owing."),
        StructuredTool.from_function(
            func=_overdue, name="get_overdue_accounts",
            description="List every customer with at least one past-due unpaid charge, with their "
                        "total overdue amount. Use for collections/delinquency questions."),
        StructuredTool.from_function(
            func=_due_within, name="get_balances_due_within", args_schema=DaysQuery,
            description="List charges with an outstanding balance coming due within the next N days. "
                        "Use for upcoming-due / cash-flow questions."),
        StructuredTool.from_function(
            func=_portfolio, name="portfolio_stats",
            description="High-level totals across the whole customer base: counts, total outstanding, "
                        "overdue and due-soon aggregates."),
        StructuredTool.from_function(
            func=_policy_lookup, name="lookup_billing_policy", args_schema=PolicyQuery,
            description="Look up BILLING POLICY / rules / FAQ (late fees, grace period, payment plans, "
                        "disputes, suspension, refunds) from the official policy handbook. Use this for "
                        "any 'how does X work' / 'what is the rule for X' question rather than guessing. "
                        "Returns grounded policy text with sources."),
    ]


# Convenience for eval / introspection.
TOOL_NAMES = [
    "get_account_summary", "get_payment_history", "search_customers_by_name",
    "get_customers_with_charge_type", "get_overdue_accounts", "get_balances_due_within",
    "portfolio_stats", "lookup_billing_policy",
]
