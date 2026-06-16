"""LedgerLens command-line interface.

Subcommands
-----------
  init-db            (re)build the SQLite database with synthetic data
  outreach           scan overdue accounts and draft/dispatch reminders
  ask "<question>"   ask a natural-language AR question
  report [--days N]  generate the balances-due-within-N-days report
  stats              print portfolio-level figures
  audit [--n N]      show the last N audit-log entries
  demo               run all three capabilities end-to-end

Run ``python -m ledgerlens.cli <command> -h`` for per-command help.
"""
from __future__ import annotations

import argparse
import json
import sys

from . import audit, config, database, inquiry, ledger, outreach, reporting


def _mode_banner() -> str:
    return ("OFFLINE (deterministic mock — no API key)" if config.is_offline()
            else f"ONLINE ({config.PROVIDER} · {config.MODEL_ID})")


def cmd_init_db(args: argparse.Namespace) -> int:
    database.init_db(n_customers=args.customers)
    st = ledger.portfolio_stats()
    print(f"Built {config.DB_PATH}")
    print(f"  {st['customers']} customers · ${st['total_outstanding']:,.2f} outstanding "
          f"· {st['overdue_customers']} overdue · {st['due_soon_charges']} due soon")
    return 0


def _ensure_db() -> None:
    if not config.DB_PATH.exists():
        print("No database found — building one first...")
        database.init_db()


def cmd_outreach(args: argparse.Namespace) -> int:
    _ensure_db()
    print(f"[{_mode_banner()}]  Scanning for overdue accounts...\n")
    results = outreach.run_outreach(limit=args.limit)
    if not results:
        print("No overdue accounts requiring outreach.")
        return 0
    total = sum(r["overdue_amount"] for r in results)
    for r in results:
        print(f"  → #{r['customer_id']} {r['name']:<12} {r['to']:<24} "
              f"${r['overdue_amount']:>9.2f}  [{r['mode']}]")
    print(f"\nDrafted/dispatched {len(results)} reminder(s); "
          f"${total:,.2f} past due. Messages in {config.OUTBOX_DIR}")
    if args.show and results:
        sample = sorted(config.OUTBOX_DIR.glob('*.eml'))[0]
        print("\n--- sample message ---\n")
        print(sample.read_text(encoding="utf-8"))
    return 0


def cmd_ask(args: argparse.Namespace) -> int:
    _ensure_db()
    question = " ".join(args.question).strip()
    if not question:
        print("Please provide a question, e.g.:  ask \"payment history for 1021\"")
        return 2
    print(f"[{_mode_banner()}]\nQ: {question}\n")
    res = inquiry.ask(question)
    if args.trace and res["trace"]:
        tools_used = ", ".join(c["tool"] for c in res["trace"])
        print(f"(tools: {tools_used})\n")
    print(res["answer"])
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    _ensure_db()
    print(f"[{_mode_banner()}]  Building due-within-{args.days}-days report...\n")
    out = reporting.write_report(days=args.days)
    rep = out["report"]
    print(reporting.render_markdown(rep))
    print(f"\nWritten:\n  {out['markdown']}\n  {out['csv']}")
    return 0


def cmd_stats(_args: argparse.Namespace) -> int:
    _ensure_db()
    print(json.dumps(ledger.portfolio_stats(), indent=2))
    return 0


def cmd_audit(args: argparse.Namespace) -> int:
    entries = audit.tail(args.n)
    if not entries:
        print("Audit log is empty.")
        return 0
    for e in entries:
        cid = f"#{e['customer_id']}" if e["customer_id"] else "-"
        print(f"{e['ts']}  {e['actor']:<10} {e['action']:<20} {cid:<7} {e['detail']}")
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    print("=" * 70)
    print(f"  LedgerLens end-to-end demo   [{_mode_banner()}]")
    print("=" * 70)
    database.init_db(n_customers=args.customers)
    st = ledger.portfolio_stats()
    print(f"\nSeeded ledger: {st['customers']} customers, "
          f"${st['total_outstanding']:,.2f} outstanding "
          f"(as of {st['as_of']}).\n")

    print("-" * 70)
    print("CAPABILITY 1 — Automated Outreach")
    print("-" * 70)
    results = outreach.run_outreach(limit=args.limit)
    for r in results[:args.limit]:
        print(f"  → #{r['customer_id']} {r['name']:<12} ${r['overdue_amount']:>9.2f} [{r['mode']}]")
    print(f"  ({len(results)} reminder(s) drafted to {config.OUTBOX_DIR})")

    print("\n" + "-" * 70)
    print("CAPABILITY 2 — Account Inquiry (NLP)")
    print("-" * 70)
    for q in ["Provide the payment history for customer #1021",
              "Which customers have outstanding usage overage charges?",
              "How much is overdue across the whole portfolio?"]:
        print(f"\nQ: {q}")
        print(inquiry.ask(q)["answer"])

    print("\n" + "-" * 70)
    print(f"CAPABILITY 3 — Report: balances due within {config.DUE_SOON_WINDOW_DAYS} days")
    print("-" * 70)
    out = reporting.write_report()
    rep = out["report"]
    print(f"  {rep['customer_count']} customers · ${rep['total_due']:,.2f} due in "
          f"{rep['window_days']} days")
    print(f"  Narrative: {reporting.narrative(rep)}")
    print(f"  Files: {out['markdown']}")

    print("\n" + "=" * 70)
    print("  Demo complete. See data/audit.log.jsonl for the audit trail.")
    print("=" * 70)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ledgerlens", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("init-db", help="(re)build the database with synthetic data")
    s.add_argument("--customers", type=int, default=40)
    s.set_defaults(func=cmd_init_db)

    s = sub.add_parser("outreach", help="draft/dispatch overdue reminders")
    s.add_argument("--limit", type=int, default=None, help="max accounts to process")
    s.add_argument("--show", action="store_true", help="print a sample .eml")
    s.set_defaults(func=cmd_outreach)

    s = sub.add_parser("ask", help="ask a natural-language AR question")
    s.add_argument("question", nargs="+")
    s.add_argument("--trace", action="store_true", help="show which tools were used")
    s.set_defaults(func=cmd_ask)

    s = sub.add_parser("report", help="generate the due-within-N-days report")
    s.add_argument("--days", type=int, default=config.DUE_SOON_WINDOW_DAYS)
    s.set_defaults(func=cmd_report)

    s = sub.add_parser("stats", help="print portfolio figures")
    s.set_defaults(func=cmd_stats)

    s = sub.add_parser("audit", help="show recent audit-log entries")
    s.add_argument("--n", type=int, default=20)
    s.set_defaults(func=cmd_audit)

    s = sub.add_parser("demo", help="run all three capabilities end-to-end")
    s.add_argument("--customers", type=int, default=40)
    s.add_argument("--limit", type=int, default=5)
    s.set_defaults(func=cmd_demo)

    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
