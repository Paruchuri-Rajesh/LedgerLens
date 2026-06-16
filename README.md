# LedgerLens — AR Collection & Inquiry System

An AI agent that streamlines **accounts-receivable (AR) collection** and **inquiry**. It scans a
billing ledger for overdue balances and drafts personalized reminders, answers natural-language
questions about customer accounts, and produces consolidated receivables reports — designed
**PII-first** (least privilege, auditability, deterministic math).

| Capability | What it does |
| --- | --- |
| **1. Automated Outreach** | Scans the AR ledger for overdue balances and generates a personalized email reminder for each (drafted by the LLM), then dispatches it through a guarded channel (dry-run by default). |
| **2. Account Inquiry (NLP)** | Staff ask plain-English questions (e.g. *"payment history for customer #1021"*, *"which customers have outstanding usage overage charges?"*). The LLM answers via **vetted, read-only tools** — never raw SQL. |
| **3. Receivables Reporting** | Consolidated report of all customers with a balance due within the next 30 days → CSV + Markdown, with an optional LLM executive summary over pre-computed figures. |

📄 **Read the full write-up:** [`docs/LedgerLens_Project_Report.pdf`](docs/LedgerLens_Project_Report.pdf)
🗺️ **Architecture:** [`docs/architecture.png`](docs/architecture.png)

---

## Quick start

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Run all three capabilities end-to-end:
python -m ledgerlens.cli demo
```

The project runs **fully offline** with a deterministic mock, so the demo works with no API
key. To use the live LLM (Groq — free tier), set a key and re-run any command:

```bash
export GROQ_API_KEY=gsk_...
python -m ledgerlens.cli demo
```

> The provider is **Groq** (OpenAI-compatible), defaulting to `llama-3.3-70b-versatile` —
> Groq's recommended tool-use model. Get a free key at https://console.groq.com/keys . Live
> email sending stays **off** unless you set `LEDGERLENS_SEND_EMAIL=1` — reminders are written
> to `data/outbox/` instead.

## Commands

```bash
python -m ledgerlens.cli init-db                       # (re)build the synthetic ledger
python -m ledgerlens.cli outreach --limit 5 --show     # scan overdue + draft reminders
python -m ledgerlens.cli ask "payment history for customer 1021" --trace
python -m ledgerlens.cli ask "which customers have outstanding usage overage charges?"
python -m ledgerlens.cli report --days 30              # balances due within N days
python -m ledgerlens.cli stats                          # portfolio figures
python -m ledgerlens.cli audit --n 10                   # recent audit-log entries
```

## Regenerate the deliverables

```bash
python scripts/generate_architecture_diagram.py   # -> docs/architecture.png
python generate_report.py                          # -> docs/LedgerLens_Project_Report.pdf
```

## Project layout

```
ledgerlens/
  config.py      central config; API key from env; online/offline switch
  database.py    SQLite schema + deterministic synthetic data (seeded)
  ledger.py      the ONLY data-reading layer; balance math + collection queries
  tools.py       7 vetted read-only tools + JSON schemas for the LLM
  llm.py         Groq wrapper: one-shot completion + manual tool-use loop
  outreach.py    Capability 1 — overdue scan, draft, guarded dispatch
  inquiry.py     Capability 2 — NL inquiry (Groq online; intent router offline)
  reporting.py   Capability 3 — due-within-N-days report (CSV + Markdown)
  pii.py         PII masking + free-text redaction
  audit.py       append-only JSONL audit log
  cli.py         command-line interface
scripts/generate_architecture_diagram.py
generate_report.py
docs/            architecture.png, LedgerLens_Project_Report.pdf
data/            ledger.db, audit.log.jsonl, outbox/   (generated)
reports/         generated CSV + Markdown reports
```

## Key design decisions (see the report for full detail)

- **LLM:** **Groq** serving `llama-3.3-70b-versatile` (OpenAI-compatible API) — chosen for a
  free tier, very fast inference, and solid tool-use/function-calling. Hidden behind a one-file
  provider seam (`llm.py`), so the model/vendor swaps without touching the rest of the code.
- **Orchestration:** a thin, code-owned tool-use loop (not a heavyweight framework) for
  determinism and auditability.
- **Data access:** **tool-use, not text-to-SQL** — the model picks from typed, parameterized,
  read-only functions, so there's no injection surface and every call is logged.
- **Vector DB:** reserved for *policy* RAG (billing handbook, payment-plan rules), kept separate
  from the structured figure lookups. Shown as a roadmap component.
- **Governance:** data minimization at the prompt, PII masking/redaction, append-only audit
  log, human-in-the-loop on money and outbound messaging.

## Notes

All data is **synthetic** and generated with a fixed seed, so figures are reproducible (account
`#1021` exists in the seeded data). No real customer information is used.

## License

MIT — see [LICENSE](LICENSE).
