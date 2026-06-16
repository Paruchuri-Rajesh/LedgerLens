"""Business-logic layer over the SQLite AR ledger.

These are the *only* functions that read customer financial data. Outreach,
reporting, and the inquiry tools all go through here, which gives us one place
to enforce read-only access and consistent balance math.

Every function returns plain dicts/lists (JSON-serializable) so results can be
handed straight to the LLM as tool output or rendered in a report.
"""
from __future__ import annotations

from datetime import date

from . import config
from .database import query


# --- Lookups --------------------------------------------------------------

def get_customer(customer_id: int) -> dict | None:
    rows = query("SELECT * FROM customers WHERE customer_id = ?", (customer_id,))
    return rows[0] if rows else None


def search_customers_by_name(name: str) -> list[dict]:
    like = f"%{name.strip()}%"
    # Match against the first name, the last name, OR the full "first last"
    # string, so a query like "Diego Singh" resolves even though neither column
    # individually contains the whole phrase.
    return query(
        "SELECT customer_id, first_name, last_name, segment, account_status "
        "FROM customers WHERE first_name LIKE ? OR last_name LIKE ? "
        "OR (first_name || ' ' || last_name) LIKE ? "
        "ORDER BY last_name LIMIT 25",
        (like, like, like),
    )


def get_payment_history(customer_id: int) -> list[dict]:
    return query(
        "SELECT p.payment_id, p.amount, p.payment_date, p.method, "
        "       c.charge_type, c.description "
        "FROM payments p JOIN charges c ON c.charge_id = p.charge_id "
        "WHERE p.customer_id = ? ORDER BY p.payment_date DESC",
        (customer_id,),
    )


def get_charges(customer_id: int) -> list[dict]:
    return query(
        "SELECT * FROM charge_balances WHERE customer_id = ? ORDER BY due_date",
        (customer_id,),
    )


def get_account_summary(customer_id: int) -> dict | None:
    """Full picture for one customer: profile + per-charge balances + totals."""
    customer = get_customer(customer_id)
    if not customer:
        return None
    charges = get_charges(customer_id)
    total_charged = round(sum(c["amount"] for c in charges), 2)
    total_paid = round(sum(c["paid"] for c in charges), 2)
    total_outstanding = round(sum(c["outstanding"] for c in charges), 2)
    ref = config.today()
    overdue = [c for c in charges if c["outstanding"] > 0 and _is_past(c["due_date"], ref)]
    return {
        "customer": {
            "customer_id": customer["customer_id"],
            "name": f"{customer['first_name']} {customer['last_name']}",
            "email": customer["email"],
            "segment": customer["segment"],
            "account_status": customer["account_status"],
        },
        "totals": {
            "charged": total_charged,
            "paid": total_paid,
            "outstanding": total_outstanding,
            "overdue_amount": round(sum(c["outstanding"] for c in overdue), 2),
            "overdue_count": len(overdue),
        },
        "charges": charges,
    }


# --- Collections / reporting queries -------------------------------------

def get_overdue_accounts(as_of: date | None = None) -> list[dict]:
    """One row per customer with at least one past-due, unpaid charge."""
    ref = (as_of or config.today()).isoformat()
    return query(
        "SELECT s.customer_id, s.first_name, s.last_name, s.email, s.segment, "
        "       s.account_status, "
        "       ROUND(SUM(cb.outstanding), 2) AS overdue_amount, "
        "       COUNT(*) AS overdue_charges, MIN(cb.due_date) AS oldest_due_date "
        "FROM charge_balances cb JOIN customers s ON s.customer_id = cb.customer_id "
        "WHERE cb.outstanding > 0 AND cb.due_date < ? "
        "GROUP BY s.customer_id ORDER BY overdue_amount DESC",
        (ref,),
    )


def get_balances_due_within(days: int, as_of: date | None = None) -> list[dict]:
    """Charges with an outstanding balance due in [today, today+days]."""
    ref = as_of or config.today()
    upper = ref.fromordinal(ref.toordinal() + days).isoformat()
    lower = ref.isoformat()
    return query(
        "SELECT s.customer_id, s.first_name, s.last_name, s.email, "
        "       cb.charge_type, cb.description, cb.outstanding, cb.due_date "
        "FROM charge_balances cb JOIN customers s ON s.customer_id = cb.customer_id "
        "WHERE cb.outstanding > 0 AND cb.due_date >= ? AND cb.due_date <= ? "
        "ORDER BY cb.due_date, cb.outstanding DESC",
        (lower, upper),
    )


def get_customers_with_charge_type(charge_type: str, *, only_outstanding: bool = True) -> list[dict]:
    """Customers who have a charge of a given type (e.g. 'usage overage').

    By default returns only those with an *outstanding* balance of that type,
    which answers questions like "which customers have outstanding usage
    overage charges?".
    """
    clause = "AND cb.outstanding > 0" if only_outstanding else ""
    return query(
        "SELECT s.customer_id, s.first_name, s.last_name, s.email, "
        "       cb.description, cb.amount, cb.paid, cb.outstanding, cb.due_date "
        f"FROM charge_balances cb JOIN customers s ON s.customer_id = cb.customer_id "
        f"WHERE LOWER(cb.charge_type) = LOWER(?) {clause} "
        "ORDER BY cb.outstanding DESC",
        (charge_type.strip(),),
    )


def portfolio_stats(as_of: date | None = None) -> dict:
    """High-level numbers used in report headers and the demo banner."""
    ref = as_of or config.today()
    total = query("SELECT COUNT(*) AS c FROM customers")[0]["c"]
    out = query(
        "SELECT ROUND(SUM(outstanding),2) AS o, COUNT(*) AS n "
        "FROM charge_balances WHERE outstanding > 0"
    )[0]
    overdue = get_overdue_accounts(ref)
    due_soon = get_balances_due_within(config.DUE_SOON_WINDOW_DAYS, ref)
    return {
        "as_of": ref.isoformat(),
        "customers": total,
        "total_outstanding": out["o"] or 0.0,
        "open_charges": out["n"] or 0,
        "overdue_customers": len(overdue),
        "overdue_amount": round(sum(r["overdue_amount"] for r in overdue), 2),
        "due_soon_charges": len(due_soon),
        "due_soon_amount": round(sum(r["outstanding"] for r in due_soon), 2),
    }


def _is_past(due_date: str, ref: date) -> bool:
    return date.fromisoformat(due_date) < ref
