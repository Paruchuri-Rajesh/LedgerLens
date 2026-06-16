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

## Web frontend (REST API + UI)

LedgerLens ships a thin **FastAPI** layer (`ledgerlens/api.py`) over the same orchestration
modules the CLI uses — no new business logic, no new data access — plus a single-page web UI
(`webapp/index.html`, no build step). This realizes the "REST API on the roadmap" box from the
architecture.

```bash
python -m ledgerlens.api          # serves http://127.0.0.1:8000
# (or: uvicorn ledgerlens.api:app --reload)
```

Open http://127.0.0.1:8000. Tabs: **Dashboard** (portfolio + overdue), **Database** (read-only,
allowlisted-table browser — never raw SQL), **Inquiry (NLP)**, **Outreach** (dry-run), **Report**,
and the **Audit log**. The UI honors offline/online mode automatically. Key endpoints:
`/api/stats`, `/api/db/{table}`, `POST /api/ask`, `POST /api/outreach`, `/api/report`, `/api/audit`.

## BursarBot — the LangChain chatbot rebuild (`bursarbot/`)

A second, conversational front end that rebuilds the same AR domain around the
case-study's named technologies. It **reuses LedgerLens's trustworthy data layer**
(SQLite ledger, read-only ledger functions, PII masking, audit log) and adds:

| Concern | Implementation |
| --- | --- |
| **Orchestration** | **LangChain** `create_agent` (1.x) + tool-calling agent with conversation **memory** (langgraph checkpointer) |
| **Model fallback** | Primary **Groq** (Llama 3.3 70B) → **local Ollama** (`llama3.1:8b`, no rate limits) → deterministic router. Memory carries across providers; the response `mode` shows which served the turn. |
| **Tools** | 7 read-only ledger tools + 1 **policy RAG** tool (typed via Pydantic) |
| **Vectorless RAG** | **PageIndex SDK** (hosted tree-search) when `PAGEINDEX_API_KEY` is set; otherwise a local PageIndex-style retriever (BM25 + LLM reasoning-retrieval over a header tree). **No embeddings, no vector DB.** |
| **Guardrails** | input (prompt-injection / scope / **mutation-intent** refusal) + output PII scrub. A request to *change* an account (overdue, fees, balance) is refused — and there is **no write tool**, so it's structurally impossible. |
| **PII middleware** | LangChain `PIIMiddleware` — email-redact + card-mask (built-in) and phone/SSN (custom detectors) on **input, tool results, and output** (so customer emails never reach the model) |
| **HITL middleware** | `HumanInTheLoopMiddleware` pauses before sensitive tools (default `get_account_summary`); the turn awaits a human **approve/reject** (API `/api/approve`, CLI prompt, UI buttons). Configure via `BURSARBOT_HITL_TOOLS`. |
| **Agent middleware** | `ToolAuditMiddleware` (audits every tool call) + `ModelCallLimitMiddleware` (loop backstop) |
| **HTTP middleware** | request-id, timing, audit, and rate-limit on every API call |
| **Evaluation** | local LLM-judge harness (`--eval`) **and LangSmith** tracing + dataset experiments (`--langsmith`), sharing one set of cases |

```bash
# Terminal chat:
python -m bursarbot.cli
python -m bursarbot.cli "what is the late fee grace period?"   # one-shot

# Web chat UI (FastAPI + chat.html):
python -m bursarbot.api            # http://127.0.0.1:8100

# Run the evaluation scorecard (needs online mode):
python -m bursarbot.cli --eval         # local harness -> reports/bursarbot_eval.json

# Run the evaluation as a LangSmith experiment (needs LANGSMITH_API_KEY):
export LANGSMITH_API_KEY=lsv2_...
python -m bursarbot.cli --langsmith    # uploads dataset + experiment, returns a UI link
```

**LangSmith** (`bursarbot/langsmith_eval.py`): when `LANGSMITH_API_KEY` is set, every
agent run is **traced** (tool calls, tokens, latency) and `--langsmith` runs a dataset
**experiment** with four evaluators (tool-selection, correctness, guardrail, faithfulness)
over the same labeled cases as the local harness. Get a free key at https://smith.langchain.com .

The policy knowledge base lives in `bursarbot/policies/*.md` (billing handbook,
payment-plan rules, collections FAQ). To use the hosted PageIndex tree-search,
set `PAGEINDEX_API_KEY` (free at https://pageindex.ai); without it the local
vectorless retriever runs automatically.

## MCP server (attach to Claude Desktop)

`bursarbot/mcp_server.py` exposes the governed, **read-only** AR tools (the 7 ledger
tools + vectorless `lookup_billing_policy`) and the policy docs (as resources) over the
**Model Context Protocol**, so any MCP client — e.g. **Claude Desktop** — can drive them.
The client's model becomes the orchestrator; the read-only/no-SQL boundary holds
regardless. No API key needed (the policy tool uses deterministic BM25).

```bash
python -m bursarbot.mcp_server      # stdio transport
```

Register in Claude Desktop (`~/Library/Application Support/Claude/claude_desktop_config.json`),
then fully restart Claude Desktop:

```json
{
  "mcpServers": {
    "ledgerlens-ar": {
      "command": "<project>/.venv/bin/python",
      "args": ["-m", "bursarbot.mcp_server"],
      "env": { "PYTHONPATH": "<project>" }
    }
  }
}
```

Then ask Claude Desktop things like *"how much is overdue across the portfolio?"* or
*"what's the late-fee grace period?"* — it will call the MCP tools.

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
