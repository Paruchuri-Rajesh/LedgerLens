"""SQLite data layer: schema, deterministic synthetic seed data, and a thin
query helper.

The schema models a simplified accounts-receivable (AR) ledger:

    customers  1───*  charges  1───*  payments

A *charge* is a billed line item the customer owes (subscription, setup fee,
usage overage, support plan, hardware, late fee). A *payment* is money applied
against a specific charge. The outstanding amount on a charge is
``amount - sum(payments)``. Everything downstream (overdue detection, balances,
reporting) derives from these three tables, so there is a single source of
truth.

All synthetic data is generated with a fixed RNG seed so demos, tests, and the
project report all reference identical numbers (e.g. account "#1021").
"""
from __future__ import annotations

import random
import sqlite3
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Iterator

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (
    customer_id    INTEGER PRIMARY KEY,
    first_name     TEXT NOT NULL,
    last_name      TEXT NOT NULL,
    email          TEXT NOT NULL,
    phone          TEXT,
    segment        TEXT NOT NULL,          -- plan tier
    account_status TEXT NOT NULL           -- active | suspended | closed
);

CREATE TABLE IF NOT EXISTS charges (
    charge_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id INTEGER NOT NULL REFERENCES customers(customer_id),
    charge_type TEXT NOT NULL,             -- subscription | setup fee | usage overage | support plan | hardware | late fee
    description TEXT NOT NULL,
    amount      REAL NOT NULL,
    due_date    TEXT NOT NULL,             -- ISO date
    period      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS payments (
    payment_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    charge_id    INTEGER NOT NULL REFERENCES charges(charge_id),
    customer_id  INTEGER NOT NULL REFERENCES customers(customer_id),
    amount       REAL NOT NULL,
    payment_date TEXT NOT NULL,            -- ISO date
    method       TEXT NOT NULL             -- card | ach | wire | credit
);

CREATE INDEX IF NOT EXISTS idx_charges_customer ON charges(customer_id);
CREATE INDEX IF NOT EXISTS idx_payments_charge ON payments(charge_id);
CREATE INDEX IF NOT EXISTS idx_payments_customer ON payments(customer_id);
"""

# A view that computes per-charge outstanding balance — the heart of the model.
OUTSTANDING_VIEW = """
DROP VIEW IF EXISTS charge_balances;
CREATE VIEW charge_balances AS
SELECT
    c.charge_id,
    c.customer_id,
    c.charge_type,
    c.description,
    c.amount,
    c.due_date,
    c.period,
    COALESCE((SELECT SUM(p.amount) FROM payments p WHERE p.charge_id = c.charge_id), 0) AS paid,
    ROUND(c.amount - COALESCE(
        (SELECT SUM(p.amount) FROM payments p WHERE p.charge_id = c.charge_id), 0), 2) AS outstanding
FROM charges c;
"""

_FIRST = ["Ava", "Liam", "Maya", "Noah", "Zoe", "Ethan", "Priya", "Diego",
          "Sofia", "Kenji", "Amara", "Lucas", "Nina", "Omar", "Grace",
          "Wei", "Isla", "Mateo", "Hana", "Caleb"]
_LAST = ["Patel", "Nguyen", "Garcia", "Johnson", "Kim", "Okafor", "Rossi",
         "Singh", "Murphy", "Hassan", "Chen", "Lopez", "Brown", "Ahmed",
         "Williams", "Costa", "Tanaka", "Silva", "Cohen", "Adams"]
_SEGMENTS = ["Starter plan", "Pro plan", "Business plan", "Enterprise plan"]
# (charge_type, description, (min, max) amount)
_CHARGE_TYPES = [
    ("subscription", "Monthly subscription", (4200, 9800)),
    ("support plan", "Premium support plan", (2800, 5200)),
    ("usage overage", "API / usage overage", (180, 650)),
    ("hardware", "Hardware / device fee", (90, 240)),
    ("setup fee", "One-time setup & onboarding", (120, 380)),
    ("late fee", "Late payment fee", (60, 160)),
]


@contextmanager
def connect(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Yield a SQLite connection with row access by column name."""
    conn = sqlite3.connect(db_path or config.DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db(db_path: Path | None = None, *, seed: bool = True, n_customers: int = 40) -> None:
    """Create the schema and (optionally) load deterministic synthetic data."""
    path = db_path or config.DB_PATH
    if path.exists():
        path.unlink()  # fresh, reproducible build every time
    with connect(path) as conn:
        conn.executescript(SCHEMA)
        conn.executescript(OUTSTANDING_VIEW)
        if seed:
            _seed(conn, n_customers)


def _seed(conn: sqlite3.Connection, n_customers: int) -> None:
    rng = random.Random(1021)  # fixed seed -> reproducible account "#1021" etc.
    ref = config.today()
    base_id = 1000

    customers = []
    for i in range(n_customers):
        cid = base_id + i + 1            # 1001, 1002, ... (1021 exists)
        first = rng.choice(_FIRST)
        last = rng.choice(_LAST)
        email = f"{first.lower()}.{last.lower()}{cid}@example.com"
        phone = f"+1-555-{rng.randint(200, 999)}-{rng.randint(1000, 9999)}"
        segment = rng.choice(_SEGMENTS)
        status = rng.choices(["active", "suspended", "closed"], weights=[88, 7, 5])[0]
        customers.append((cid, first, last, email, phone, segment, status))
    conn.executemany(
        "INSERT INTO customers VALUES (?,?,?,?,?,?,?)", customers
    )

    for (cid, *_rest) in customers:
        # Every customer has a subscription; most have a few ancillary charges.
        chosen = [_CHARGE_TYPES[0]] + rng.sample(_CHARGE_TYPES[1:], k=rng.randint(1, 4))
        for charge_type, desc, (lo, hi) in chosen:
            amount = float(rng.randint(lo, hi))
            # Spread due dates across a window straddling 'today' so we get a
            # realistic mix of overdue, due-soon, and future charges.
            offset = rng.randint(-75, 75)
            due = ref + timedelta(days=offset)
            cur = conn.execute(
                "INSERT INTO charges (customer_id, charge_type, description, amount, due_date, period)"
                " VALUES (?,?,?,?,?,?)",
                (cid, charge_type, desc, amount, due.isoformat(), "2026-Q3"),
            )
            charge_id = cur.lastrowid

            # Decide how much (if any) the customer has paid on this charge.
            roll = rng.random()
            if roll < 0.45:
                paid_fraction = 1.0           # fully paid
            elif roll < 0.65:
                paid_fraction = rng.uniform(0.2, 0.8)  # partial
            else:
                paid_fraction = 0.0           # nothing paid
            if paid_fraction > 0:
                pay_amount = round(amount * paid_fraction, 2)
                pay_date = due - timedelta(days=rng.randint(0, 40))
                if pay_date > ref:
                    pay_date = ref - timedelta(days=rng.randint(1, 20))
                method = rng.choice(["card", "ach", "wire", "credit"])
                conn.execute(
                    "INSERT INTO payments (charge_id, customer_id, amount, payment_date, method)"
                    " VALUES (?,?,?,?,?)",
                    (charge_id, cid, pay_amount, pay_date.isoformat(), method),
                )


def query(sql: str, params: tuple = (), db_path: Path | None = None) -> list[dict]:
    """Run a read-only query and return a list of plain dicts."""
    with connect(db_path) as conn:
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]


if __name__ == "__main__":  # quick manual build
    init_db()
    n = query("SELECT COUNT(*) AS c FROM customers")[0]["c"]
    print(f"Seeded {n} customers at {config.DB_PATH}")
