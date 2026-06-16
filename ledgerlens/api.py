"""LedgerLens REST API + web frontend host (FastAPI).

This realizes the "REST API on the roadmap" box from the architecture: a thin
HTTP layer over the *same* orchestration modules the CLI uses. It adds no new
business logic and no new data access — every endpoint delegates to ledger /
inquiry / outreach / reporting / audit, preserving the read-only, audited,
PII-governed design.

The database browser endpoint is deliberately allowlisted (no arbitrary SQL)
to keep the no-injection guarantee that the rest of the system relies on.

Run:  python -m ledgerlens.api      (or: uvicorn ledgerlens.api:app --reload)
Then open http://127.0.0.1:8000
"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import audit, config, database, ledger, inquiry, outreach, reporting

WEBAPP_DIR = Path(__file__).resolve().parent.parent / "webapp"

app = FastAPI(
    title="LedgerLens API",
    description="REST surface for the AR Collection & Inquiry agent.",
    version="1.0.0",
)


def _ensure_db() -> None:
    if not config.DB_PATH.exists():
        database.init_db()


@app.on_event("startup")
def _startup() -> None:
    _ensure_db()


# --- Meta -----------------------------------------------------------------

@app.get("/api/mode")
def get_mode() -> dict:
    """Tell the UI whether the live LLM is active or the offline mock is in use."""
    offline = config.is_offline()
    return {
        "offline": offline,
        "label": "OFFLINE (deterministic mock)" if offline
        else f"ONLINE — {config.PROVIDER} · {config.MODEL_ID}",
        "provider": config.PROVIDER,
        "model": config.MODEL_ID,
        "org": config.ORG_NAME,
        "today": config.today().isoformat(),
        "real_email": config.ENABLE_REAL_EMAIL,
    }


@app.get("/api/stats")
def get_stats() -> dict:
    _ensure_db()
    return ledger.portfolio_stats()


# --- Database browser (read-only, allowlisted tables) ---------------------

_BROWSABLE = {
    "customers": "SELECT * FROM customers ORDER BY customer_id",
    "charges": "SELECT * FROM charges ORDER BY charge_id",
    "payments": "SELECT * FROM payments ORDER BY payment_id",
    "charge_balances": "SELECT * FROM charge_balances ORDER BY customer_id, due_date",
}


@app.get("/api/db/tables")
def db_tables() -> dict:
    _ensure_db()
    counts = {}
    for name in _BROWSABLE:
        rows = database.query(f"SELECT COUNT(*) AS c FROM {name}")
        counts[name] = rows[0]["c"]
    return {"tables": list(_BROWSABLE), "counts": counts}


@app.get("/api/db/{table}")
def db_table(table: str, limit: int = Query(500, ge=1, le=2000)) -> dict:
    """Return rows of an allowlisted table. No arbitrary SQL is ever accepted."""
    _ensure_db()
    if table not in _BROWSABLE:
        raise HTTPException(status_code=404, detail=f"Unknown/forbidden table: {table}")
    rows = database.query(_BROWSABLE[table] + f" LIMIT {int(limit)}")
    columns = list(rows[0].keys()) if rows else []
    return {"table": table, "columns": columns, "rows": rows, "count": len(rows)}


# --- Capability 2: NL inquiry ---------------------------------------------

class AskBody(BaseModel):
    question: str


@app.post("/api/ask")
def ask(body: AskBody) -> dict:
    _ensure_db()
    q = (body.question or "").strip()
    if not q:
        raise HTTPException(status_code=400, detail="Question must not be empty.")
    return inquiry.ask(q, actor="web")


@app.get("/api/customers/{customer_id}")
def customer_summary(customer_id: int) -> dict:
    _ensure_db()
    summ = ledger.get_account_summary(customer_id)
    if not summ:
        raise HTTPException(status_code=404, detail="No such customer.")
    return summ


# --- Capability 1: outreach (dry-run dispatch) ----------------------------

@app.post("/api/outreach")
def run_outreach(limit: int = Query(5, ge=1, le=40)) -> dict:
    _ensure_db()
    results = outreach.run_outreach(limit=limit, actor="web")
    total = round(sum(r["overdue_amount"] for r in results), 2)
    return {"count": len(results), "total_overdue": total, "results": results,
            "real_email": config.ENABLE_REAL_EMAIL}


@app.get("/api/overdue")
def overdue() -> dict:
    _ensure_db()
    rows = ledger.get_overdue_accounts()
    return {"count": len(rows), "total": round(sum(r["overdue_amount"] for r in rows), 2),
            "rows": rows}


# --- Capability 3: reporting ----------------------------------------------

@app.get("/api/report")
def report(days: int = Query(config.DUE_SOON_WINDOW_DAYS, ge=1, le=365),
           narrative: bool = Query(True)) -> dict:
    _ensure_db()
    rep = reporting.build_due_within_report(days, actor="web")
    out = {"report": rep}
    if narrative:
        out["narrative"] = reporting.narrative(rep)
    return out


# --- Audit ----------------------------------------------------------------

@app.get("/api/audit")
def get_audit(n: int = Query(25, ge=1, le=500)) -> dict:
    return {"entries": list(reversed(audit.tail(n)))}


# --- Frontend -------------------------------------------------------------

@app.get("/")
def index() -> FileResponse:
    return FileResponse(str(WEBAPP_DIR / "index.html"))


# Serve any other static assets (none needed today; index is self-contained).
if WEBAPP_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(WEBAPP_DIR)), name="static")


def main() -> None:
    import uvicorn
    uvicorn.run("ledgerlens.api:app", host="127.0.0.1", port=8000, reload=False)


if __name__ == "__main__":
    main()
