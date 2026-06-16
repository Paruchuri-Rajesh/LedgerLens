"""LedgerLens MCP server — expose the governed AR tools to any MCP client.

This turns the project into a Model Context Protocol (MCP) server so it can be
attached to Claude Desktop (or any MCP client). The client's model becomes the
orchestrator; this server provides the SAME read-only, typed, audited tools the
in-app agent uses — the data layer (SQLite ledger via `ledger`) plus vectorless
policy RAG. There is no write/SQL tool, so the boundary holds no matter which
model drives it.

Run (stdio transport, what Claude Desktop uses):
    python -m bursarbot.mcp_server

Register in Claude Desktop's claude_desktop_config.json (see README).
"""
from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from ledgerlens import audit, ledger
from . import rag

mcp = FastMCP("ledgerlens-ar")


# --- Structured-data tools (read-only, over the SQLite ledger) -------------

@mcp.tool()
def get_account_summary(customer_id: int) -> dict:
    """Full financial summary for ONE customer by numeric ID: profile, every
    charge with its outstanding balance, and totals (charged, paid, outstanding,
    overdue). Use for questions about a specific customer's account or balance."""
    audit.record("mcp.tool", actor="mcp", customer_id=customer_id, detail="get_account_summary")
    return ledger.get_account_summary(int(customer_id)) or {"error": "No such customer."}


@mcp.tool()
def get_payment_history(customer_id: int) -> list[dict]:
    """List all payments a specific customer has made, newest first, with amount,
    date, method, and which charge the payment was applied to."""
    audit.record("mcp.tool", actor="mcp", customer_id=customer_id, detail="get_payment_history")
    return ledger.get_payment_history(int(customer_id))


@mcp.tool()
def search_customers_by_name(name: str) -> list[dict]:
    """Find customers whose first or last name (or full name) matches a query
    string. Use to resolve a name to a customer ID. Returns up to 25 matches."""
    audit.record("mcp.tool", actor="mcp", detail="search_customers_by_name")
    return ledger.search_customers_by_name(str(name).strip()[:80])


@mcp.tool()
def get_customers_with_charge_type(charge_type: str, only_outstanding: bool = True) -> list[dict]:
    """List customers who have a charge of a given type (subscription, support
    plan, usage overage, hardware, setup fee, late fee). Defaults to only those
    with an OUTSTANDING balance of that type."""
    audit.record("mcp.tool", actor="mcp", detail="get_customers_with_charge_type")
    return ledger.get_customers_with_charge_type(str(charge_type), only_outstanding=bool(only_outstanding))


@mcp.tool()
def get_overdue_accounts() -> list[dict]:
    """List every customer with at least one past-due, unpaid charge as of today,
    with their total overdue amount. Use for collections / delinquency questions."""
    audit.record("mcp.tool", actor="mcp", detail="get_overdue_accounts")
    return ledger.get_overdue_accounts()


@mcp.tool()
def get_balances_due_within(days: int) -> list[dict]:
    """List charges with an outstanding balance coming due within the next N days
    (1..365). Use for upcoming-due / cash-flow questions."""
    days = int(days)
    if not (0 < days <= 365):
        return [{"error": "days must be between 1 and 365"}]
    audit.record("mcp.tool", actor="mcp", detail=f"get_balances_due_within({days})")
    return ledger.get_balances_due_within(days)


@mcp.tool()
def portfolio_stats() -> dict:
    """High-level totals across the whole customer base: counts, total
    outstanding, overdue and due-soon aggregates. Use for 'how much is
    outstanding overall?' style questions. Figures are pre-computed (exact)."""
    audit.record("mcp.tool", actor="mcp", detail="portfolio_stats")
    return ledger.portfolio_stats()


# --- Policy knowledge (vectorless RAG, BM25 — deterministic, no API key) ----

@mcp.tool()
def lookup_billing_policy(question: str) -> str:
    """Look up BILLING POLICY / rules / FAQ (late fees, grace period, payment
    plans, disputes, suspension, refunds) from the official policy handbook.
    Returns grounded policy text with sources — use this instead of guessing."""
    audit.record("mcp.tool", actor="mcp", detail="lookup_billing_policy")
    return rag.format_context(rag.retrieve(str(question), use_llm=False))


# --- Resources: the raw policy documents ----------------------------------

@mcp.resource("policy://{doc}")
def policy_doc(doc: str) -> str:
    """Return the full text of a billing policy document by name
    (billing_policy, payment_plans, collections_faq)."""
    from . import config
    path = config.POLICIES_DIR / f"{doc}.md"
    return path.read_text(encoding="utf-8") if path.exists() else f"No such policy doc: {doc}"


def main() -> None:
    mcp.run()  # stdio transport (Claude Desktop)


if __name__ == "__main__":
    main()
