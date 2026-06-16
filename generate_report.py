"""Generate the detailed LedgerLens project report as a PDF.

Builds docs/LedgerLens_Project_Report.pdf with reportlab. The report is written
to be read as a standalone learning artifact: it explains the problem domain,
the solution, the data model, the full technical architecture and every major
design decision (LLM choice, orchestration, tool-use vs text-to-SQL, vector
DB, prompt design), capability deep-dives, data governance & security for PII,
scalability/portability, evaluation, deployment/operations, and a glossary.

Run:  python generate_report.py
"""
from __future__ import annotations

import sys
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    Image, KeepTogether, ListFlowable, ListItem, PageBreak, Paragraph,
    SimpleDocTemplate, Spacer, Table, TableStyle, HRFlowable,
)

ROOT = Path(__file__).resolve().parent
DIAGRAM = ROOT / "docs" / "architecture.png"
OUT = ROOT / "docs" / "LedgerLens_Project_Report.pdf"

# Pull live figures so the report matches the shipped data set.
sys.path.insert(0, str(ROOT))
from ledgerlens import config, database, ledger  # noqa: E402

if not config.DB_PATH.exists():
    database.init_db()
STATS = ledger.portfolio_stats()

# ---- Palette & styles ----------------------------------------------------
INK = colors.HexColor("#1A1A1A")
ACCENT = colors.HexColor("#6A4C93")
ACCENT2 = colors.HexColor("#2D6A9F")
GOV = colors.HexColor("#9A2D41")
SOFT = colors.HexColor("#F2F4F7")
RULE = colors.HexColor("#CCD3DE")
GREEN = colors.HexColor("#3E8E7E")

styles = getSampleStyleSheet()


def S(name, **kw):
    base = kw.pop("parent", styles["Normal"])
    return ParagraphStyle(name, parent=base, **kw)


body = S("body", fontName="Helvetica", fontSize=10.2, leading=15,
         alignment=TA_JUSTIFY, spaceAfter=7, textColor=INK)
h1 = S("h1", fontName="Helvetica-Bold", fontSize=17, leading=21, textColor=ACCENT,
       spaceBefore=6, spaceAfter=8)
h2 = S("h2", fontName="Helvetica-Bold", fontSize=12.5, leading=16, textColor=ACCENT2,
       spaceBefore=10, spaceAfter=4)
h3 = S("h3", fontName="Helvetica-Bold", fontSize=10.8, leading=14, textColor=INK,
       spaceBefore=6, spaceAfter=2)
bullet = S("bullet", parent=body, alignment=TA_LEFT, spaceAfter=3, leading=14)
mono = S("mono", fontName="Courier", fontSize=8.4, leading=11.5, textColor=INK,
         backColor=SOFT, borderPadding=6, spaceBefore=4, spaceAfter=8)
caption = S("caption", fontName="Helvetica-Oblique", fontSize=8.6, leading=11,
            textColor=colors.HexColor("#666666"), alignment=TA_CENTER, spaceAfter=10)
small = S("small", parent=body, fontSize=9, leading=12.5)
toc_item = S("toc", parent=body, fontSize=10, leading=16, alignment=TA_LEFT, spaceAfter=0)


def P(t, st=body):
    return Paragraph(t, st)


def bullets(items, st=bullet):
    return ListFlowable(
        [ListItem(P(t, st), leftIndent=8, value="•") for t in items],
        bulletType="bullet", start="•", leftIndent=14, spaceAfter=6,
    )


def numbered(items, st=bullet):
    return ListFlowable(
        [ListItem(P(t, st), leftIndent=8) for t in items],
        bulletType="1", leftIndent=16, spaceAfter=6,
    )


def callout(title, text, color=ACCENT):
    tbl = Table([[P(f"<b>{title}</b><br/>{text}", small)]], colWidths=[6.6 * inch])
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), SOFT),
        ("BOX", (0, 0), (-1, -1), 0.8, color),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("LINEBEFORE", (0, 0), (0, -1), 3, color),
    ]))
    return tbl


def kv_table(rows, col0=2.1 * inch, col1=4.5 * inch, header=None, accent=ACCENT2):
    data = []
    if header:
        data.append([P(f"<b>{header[0]}</b>", small), P(f"<b>{header[1]}</b>", small)])
    for k, v in rows:
        data.append([P(f"<b>{k}</b>", small), P(v, small)])
    t = Table(data, colWidths=[col0, col1])
    style = [
        ("GRID", (0, 0), (-1, -1), 0.5, RULE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("BACKGROUND", (0, 0), (0, -1), SOFT),
    ]
    if header:
        style.append(("BACKGROUND", (0, 0), (-1, 0), accent))
        style.append(("TEXTCOLOR", (0, 0), (-1, 0), colors.white))
        style.append(("SPAN", (0, 0), (0, 0)))
    t.setStyle(TableStyle(style))
    return KeepTogether(t)


def grid_table(header, rows, col_widths, accent=ACCENT2, align_right_cols=()):
    data = [[P(f"<b>{h}</b>", small) for h in header]]
    for r in rows:
        data.append([P(str(c), small) for c in r])
    t = Table(data, colWidths=col_widths)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), accent),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.5, RULE),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SOFT]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    for c in align_right_cols:
        style.append(("ALIGN", (c, 1), (c, -1), "RIGHT"))
    t.setStyle(TableStyle(style))
    return KeepTogether(t)


def hr():
    return HRFlowable(width="100%", thickness=0.7, color=RULE,
                      spaceBefore=4, spaceAfter=8)


def section(story, title):
    story.append(P(title, h1))
    story.append(hr())


# ---- Page furniture ------------------------------------------------------

def on_page(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(colors.HexColor("#888888"))
    canvas.drawString(0.9 * inch, 0.55 * inch, "LedgerLens — AR Collection & Inquiry System")
    canvas.drawRightString(7.6 * inch, 0.55 * inch, f"Page {doc.page}")
    canvas.setStrokeColor(RULE)
    canvas.line(0.9 * inch, 0.72 * inch, 7.6 * inch, 0.72 * inch)
    canvas.restoreState()


def build():
    story = []

    # ============================ COVER ============================
    story += [Spacer(1, 1.2 * inch)]
    story.append(P("LedgerLens", S("cover", fontName="Helvetica-Bold", fontSize=42,
                                   leading=46, textColor=ACCENT, alignment=TA_CENTER)))
    story.append(P("AR Collection &amp; Inquiry System", S("cover2", fontName="Helvetica",
                   fontSize=18, leading=22, textColor=ACCENT2, alignment=TA_CENTER,
                   spaceBefore=6)))
    story.append(Spacer(1, 0.3 * inch))
    story.append(P("Detailed Project Report &amp; Technical Architecture",
                   S("covsub", fontName="Helvetica-Oblique", fontSize=13,
                     textColor=INK, alignment=TA_CENTER)))
    story.append(Spacer(1, 0.45 * inch))
    story.append(P("An AI agent that streamlines accounts-receivable collection and "
                   "inquiry: automated overdue-balance outreach, natural-language "
                   "account inquiry powered by an LLM (Groq), and consolidated receivables "
                   "reporting — designed PII-first.",
                   S("covbody", parent=body, alignment=TA_CENTER, fontSize=11)))
    story.append(Spacer(1, 0.55 * inch))
    cover_meta = Table([
        [P("<b>Project</b>", small), P("LedgerLens — AR Collection &amp; Inquiry System", small)],
        [P("<b>Model</b>", small), P(f"Groq · <font face='Courier'>{config.MODEL_ID}</font> (OpenAI-compatible API)", small)],
        [P("<b>Stack</b>", small), P("Python · SQLite · Groq SDK (tool-use) · reportlab · matplotlib", small)],
        [P("<b>Capabilities</b>", small), P("Automated outreach · NL account inquiry · receivables reporting", small)],
        [P("<b>Version</b>", small), P("1.0", small)],
    ], colWidths=[1.5 * inch, 5.1 * inch])
    cover_meta.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE),
        ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story.append(cover_meta)
    story.append(PageBreak())

    # ============================ TOC ============================
    section(story, "Contents")
    toc = [
        "1.  Executive Summary",
        "2.  Problem Domain &amp; Use Case",
        "3.  Solution Overview",
        "4.  Data Model",
        "5.  Technical Architecture",
        "     5.1  Layered architecture",
        "     5.2  Large Language Model selection",
        "     5.3  Orchestration framework &amp; the agent loop",
        "     5.4  Data access — tool-use, not text-to-SQL",
        "     5.5  Tool catalog",
        "     5.6  Vector database &amp; RAG",
        "     5.7  Prompt design",
        "6.  Capability Deep-Dives",
        "7.  Data Governance, Security &amp; Compliance",
        "8.  Scalability &amp; Portability",
        "9.  Evaluation &amp; Testing",
        "10. Deployment &amp; Operations",
        "11. Implementation &amp; How to Run",
        "12. Sample Results",
        "13. Roadmap",
        "14. Risks &amp; Mitigations",
        "15. Frequently Asked Questions",
        "16. Alternative Implementation — BursarBot (LangChain)",
        "Appendix A — Glossary",
        "Appendix B — Tool Reference",
        "Appendix C — Configuration Reference",
    ]
    for t in toc:
        story.append(P(t, toc_item))
    story.append(PageBreak())

    # ============================ 1. EXEC SUMMARY ============================
    section(story, "1. Executive Summary")
    story.append(P(
        "Any organization that bills customers — a SaaS vendor, a utility, a "
        "services firm — spends significant staff time on three recurring jobs: "
        "chasing overdue balances, answering ad-hoc questions about individual "
        "customer accounts, and assembling periodic reports of upcoming dues. "
        "<b>LedgerLens</b> is an AI agent that automates all three while keeping a "
        "human firmly in control of money-movement and outbound communications.", body))
    story.append(P("The system delivers three capabilities:", body))
    story.append(bullets([
        "<b>Automated Outreach</b> — scans the accounts-receivable (AR) ledger, "
        "identifies accounts with overdue balances, and generates a personalized, "
        "on-brand email reminder for each (drafted by the LLM), then dispatches it "
        "through a guarded channel (dry-run by default).",
        "<b>Account Inquiry (NLP)</b> — lets staff ask plain-English questions such "
        "as <i>“Provide the payment history for customer #1021”</i> or "
        "<i>“Which customers have outstanding usage overage charges?”</i> The LLM "
        "answers by calling vetted, read-only data tools — never by writing raw SQL.",
        "<b>Receivables Reporting</b> — produces a consolidated summary of every "
        "customer with a balance due within the next 30 days, as CSV (for finance "
        "systems) and Markdown/PDF (for people), with an optional LLM-written "
        "executive summary over pre-computed figures.",
    ]))
    story.append(callout(
        "Design north-star",
        "The data is customer PII and money. Every decision favors <b>least "
        "privilege, auditability, and determinism for the numbers</b>. The LLM "
        "reasons and writes prose; deterministic code owns the math and the "
        "side effects.", GOV))
    story.append(Spacer(1, 6))
    story.append(P("Against the shipped synthetic ledger, LedgerLens reports the "
                   "following position:", small))
    story.append(grid_table(
        ["Metric", "Value"],
        [
            ["Customers in ledger", f"{STATS['customers']}"],
            ["As of date", f"{STATS['as_of']}"],
            ["Total outstanding", f"${STATS['total_outstanding']:,.2f}"],
            ["Open charges", f"{STATS['open_charges']}"],
            ["Overdue accounts", f"{STATS['overdue_customers']} (${STATS['overdue_amount']:,.2f})"],
            ["Due within 30 days", f"{STATS['due_soon_charges']} charges (${STATS['due_soon_amount']:,.2f})"],
        ],
        [2.6 * inch, 4.0 * inch], align_right_cols=(1,)))
    story.append(Spacer(1, 8))
    story.append(P("All figures in this report are reproducible: the data is "
                   "synthetic and generated with a fixed random seed, and a "
                   "deterministic offline mode lets the whole system run without "
                   "network access or an API key.", small))
    story.append(PageBreak())

    # ============================ 2. PROBLEM DOMAIN ============================
    section(story, "2. Problem Domain &amp; Use Case")
    story.append(P(
        "Accounts receivable (AR) is the money customers owe a business for goods "
        "or services already delivered. A collections / billing team is "
        "responsible for invoicing, tracking what is owed, chasing late payers, "
        "and reporting on the health of the receivables book. Three pain points "
        "motivate an AI agent:", body))
    story.append(P("2.1 Why it matters", h2))
    story.append(bullets([
        "<b>Collections are manual and time-sensitive.</b> Overdue balances must be "
        "found and chased promptly; doing it by hand across thousands of accounts "
        "is slow, inconsistent, and easy to let slip — directly hurting cash flow "
        "and Days Sales Outstanding (DSO).",
        "<b>Inquiry is a bottleneck.</b> Staff field repetitive lookups (“what's "
        "this account's balance / payment history / which charges are open?”) that "
        "require navigating a billing system and writing queries.",
        "<b>Reporting is recurring toil.</b> Finance needs a regular, trustworthy "
        "view of what is coming due to forecast cash and plan collections effort.",
    ]))
    story.append(P("2.2 Personas", h2))
    story.append(kv_table([
        ("Collections specialist", "Wants fast, accurate answers to account questions "
         "and reminders sent without manual copy-paste."),
        ("Billing / AR manager", "Wants overdue accounts surfaced and prioritized, and "
         "consistent, policy-compliant outreach."),
        ("Finance / leadership", "Wants a reliable forward view of receivables for "
         "cash-flow forecasting."),
        ("Security / compliance officer", "Wants PII protected, actions logged, and the "
         "AI bounded so it cannot leak data or move money."),
    ], header=("Persona", "What they need")))
    story.append(P("2.3 Goals &amp; success metrics", h2))
    story.append(bullets([
        "Reduce time-to-first-reminder on a newly overdue account from days to "
        "minutes (automated nightly scan).",
        "Cut average handle time for an account-status question to near-zero "
        "(self-serve NL inquiry).",
        "Produce the due-soon report on demand instead of as a manual spreadsheet "
        "exercise.",
        "Zero PII incidents; 100% of privileged actions captured in the audit log.",
    ]))
    story.append(P("2.4 Scope &amp; guardrails on scope", h2))
    story.append(P(
        "LedgerLens is intentionally <b>read-mostly</b>. It reads the ledger and "
        "writes only two kinds of artifact: outbound reminder drafts (held in an "
        "outbox by default) and reports. It does not post payments, change "
        "balances, issue credits, or grant waivers — those remain human / "
        "billing-system responsibilities. This scoping is itself a security "
        "control: the blast radius of any error or prompt-injection attempt is "
        "bounded to “read data and draft text”.", body))
    story.append(PageBreak())

    # ============================ 3. SOLUTION OVERVIEW ============================
    section(story, "3. Solution Overview")
    story.append(P(
        "LedgerLens is a layered system. Actors reach it through a thin interface; "
        "an orchestration layer holds the three capability workflows; a reasoning "
        "layer is the LLM driving a tool-use loop over vetted read-only tools; and a "
        "data/governance layer owns the ledger, PII masking, the audit log, and the "
        "outputs. The diagram below shows the request flow (solid), data writes "
        "(dotted), and governance/roadmap edges (dashed).", body))
    if DIAGRAM.exists():
        img = Image(str(DIAGRAM), width=6.6 * inch, height=6.6 * inch * 11 / 15)
        story.append(img)
        story.append(P("Figure 1 — LedgerLens layered architecture.", caption))
    story.append(P("3.1 Capability-to-component map", h2))
    story.append(kv_table([
        ("Automated Outreach", "<font face='Courier'>outreach.py</font> → <font face='Courier'>ledger.get_overdue_accounts()</font> → LLM draft → guarded dispatch + audit"),
        ("Account Inquiry (NLP)", "<font face='Courier'>inquiry.py</font> → LLM tool-use loop over <font face='Courier'>tools.py</font> (7 read-only tools)"),
        ("Receivables Report", "<font face='Courier'>reporting.py</font> → SQL aggregation → CSV + Markdown + optional LLM narrative"),
        ("Single source of truth", "<font face='Courier'>database.py</font> / <font face='Courier'>ledger.py</font> — SQLite with a <font face='Courier'>charge_balances</font> view"),
        ("Governance", "<font face='Courier'>pii.py</font> (masking/redaction) + <font face='Courier'>audit.py</font> (append-only JSONL)"),
    ], header=("Capability", "Implementation")))
    story.append(P("3.2 Design principles", h2))
    story.append(numbered([
        "<b>Deterministic math, generative prose.</b> Code computes every figure; the "
        "LLM only writes language around numbers it is handed.",
        "<b>Least privilege everywhere.</b> The model reaches data only through "
        "read-only tools; outreach is dry-run by default; secrets come from the env.",
        "<b>Auditability by construction.</b> Every privileged action appends to an "
        "immutable log with masked PII.",
        "<b>Clean seams.</b> Model, tools, and data are separable so the system "
        "ports to other domains and providers with localized changes.",
        "<b>Runs anywhere.</b> A deterministic offline mode means no hard dependency "
        "on the network for a demo or a test.",
    ]))
    story.append(PageBreak())

    # ============================ 4. DATA MODEL ============================
    section(story, "4. Data Model")
    story.append(P(
        "The ledger is modeled with three tables and one derived view. Keeping the "
        "balance math in a single view means overdue detection, account summaries, "
        "and reporting all agree by construction.", body))
    story.append(P("<font face='Courier'>customers 1—* charges 1—* payments</font>", small))
    story.append(P("4.1 Tables", h2))
    story.append(kv_table([
        ("customers", "customer_id, first_name, last_name, email, phone, segment "
         "(plan tier), account_status (active / suspended / closed)."),
        ("charges", "charge_id, customer_id, charge_type (subscription, support plan, "
         "usage overage, hardware, setup fee, late fee), description, amount, "
         "due_date, period."),
        ("payments", "payment_id, charge_id, customer_id, amount, payment_date, "
         "method (card / ach / wire / credit)."),
        ("charge_balances (view)", "Per-charge outstanding = amount − Σ payments. The "
         "single source of truth for everything owed."),
    ], header=("Table / view", "Columns &amp; meaning")))
    story.append(P("4.2 Derived quantities", h2))
    story.append(bullets([
        "<b>Outstanding</b> (per charge): <font face='Courier'>amount − sum(payments)</font>.",
        "<b>Overdue</b>: a charge with <font face='Courier'>outstanding &gt; 0</font> and "
        "<font face='Courier'>due_date &lt; today</font>.",
        "<b>Due soon</b>: <font face='Courier'>outstanding &gt; 0</font> and "
        "<font face='Courier'>today ≤ due_date ≤ today + N</font>.",
        "<b>Account overdue total</b>: sum of overdue outstanding across a customer's "
        "charges.",
    ]))
    story.append(P("4.3 Synthetic data", h2))
    story.append(P(
        "40 customers are generated with a fixed RNG seed, each with a subscription "
        "plus one to four ancillary charges, due dates spread across a ±75-day "
        "window around “today”, and a realistic mix of paid / partially-paid / "
        "unpaid charges. Because the seed is fixed, account <font face='Courier'>"
        "#1021</font> and every figure in this report are stable across runs. No "
        "real customer data is used anywhere.", body))
    story.append(PageBreak())

    # ============================ 5. TECH ARCH ============================
    section(story, "5. Technical Architecture")
    story.append(P("5.1 Layered architecture", h2))
    story.append(P(
        "Five layers (Figure 1), each depending only on the one below it: "
        "<b>Actors</b> → <b>Interface</b> (CLI / API, authN/Z, rate limiting) → "
        "<b>Orchestration</b> (the three capability workflows) → <b>Reasoning &amp; "
        "Governed Tools</b> (the LLM + the read-only tool layer + guardrails) → "
        "<b>Data &amp; Governance</b> (SQLite ledger, PII masking, audit log, "
        "outputs). The separation means a change in one layer (say, swapping SQLite "
        "for Postgres) does not ripple upward.", body))

    story.append(P("5.2 Large Language Model selection", h2))
    story.append(P(
        f"LedgerLens uses <b>Groq</b> serving <font face='Courier'>{config.MODEL_ID}</font> "
        "through Groq's OpenAI-compatible API. Selection criteria for this domain:", body))
    story.append(bullets([
        "<b>First-class tool use (function calling).</b> The inquiry capability is "
        "built on the model reliably choosing the right typed tool and arguments — the "
        "single most important capability here.",
        "<b>Instruction-following &amp; safety.</b> Reminder emails must stay "
        "on-policy (respectful, no invented amounts); the inquiry agent must stay "
        "in scope and resist prompt injection. The chosen model's steerability supports this.",
        "<b>Free tier &amp; speed.</b> Groq offers a free tier and very low-latency "
        "inference, which suits an interactive inquiry tool and a nightly batch run.",
        "<b>Multi-step reasoning.</b> Inquiries (resolve a name → look up an ID → "
        "fetch the account) need the model to plan across several tool calls.",
        "<b>Quality of generated prose</b> for outreach and report narratives.",
    ]))
    story.append(callout(
        "Why Groq + an open model?",
        "Groq serves open-weight models (Llama and others) over an OpenAI-compatible "
        "API with a free tier and best-in-class latency — ideal for a cost-sensitive "
        "back-office tool. PII is protected with a data-processing agreement and a "
        "no-training commitment; the model stays behind a provider seam "
        "(<font face='Courier'>llm.py</font>), so swapping the model — or moving to a "
        "self-hosted or different vendor later — is a one-file change.",
        ACCENT2))
    story.append(Spacer(1, 4))
    story.append(P("<b>Model tiering.</b> In production, route cheap high-volume work "
                   "(routine reminder drafts) to a smaller/faster Groq model (e.g. "
                   "<font face='Courier'>llama-3.1-8b-instant</font>) and reserve a larger "
                   "model for complex multi-step inquiries — purely a "
                   "configuration choice via <font face='Courier'>LEDGERLENS_MODEL</font>.",
                   small))

    story.append(P("5.3 Orchestration framework &amp; the agent loop", h2))
    story.append(P(
        "LedgerLens uses a <b>deliberately thin, code-owned orchestration loop</b> "
        "built directly on the Groq SDK rather than a heavyweight agent "
        "framework (LangChain, AutoGPT, etc.):", body))
    story.append(bullets([
        "<b>Determinism and auditability.</b> A hand-written tool-use loop "
        "(<font face='Courier'>llm.run_agent</font>) makes every step explicit and "
        "easy to log, gate, and test — essential when money and PII are involved.",
        "<b>Smaller attack / dependency surface.</b> Fewer third-party layers "
        "between the prompt and the database.",
        "<b>Portability.</b> The loop is ~40 lines; it can be lifted into LangGraph, "
        "a higher-level agent framework, or another runtime later without redesigning the "
        "tools or data layer.",
    ]))
    story.append(P("The loop, step by step:", small))
    story.append(numbered([
        "Send the user's question + the tool schemas + the scoped system prompt to the model.",
        "If the model requests a tool call, dispatch it through "
        "<font face='Courier'>execute_tool</font> (validated, read-only).",
        "Append the tool result to the conversation and call the model again.",
        "Repeat until the model returns a final text answer, or a step budget "
        "(default 8) is hit — a hard stop against runaway loops.",
        "Record every tool call in the audit trail.",
    ], st=small))

    story.append(P("5.4 Data access — tool-use, not text-to-SQL", h2))
    story.append(P(
        "A pivotal decision: how does the LLM read the ledger? The naive approach is "
        "<b>text-to-SQL</b> (let the model write a query). LedgerLens rejects that in "
        "favor of a <b>fixed set of typed, parameterized, read-only tools</b>:", body))
    story.append(kv_table([
        ("Text-to-SQL (rejected)", "Model emits arbitrary SQL. Powerful but risky: "
         "injection / destructive statements, accidental cross-account data leakage, "
         "unbounded queries, hard to audit, hard to bound cost."),
        ("Vetted tools (chosen)", "Model picks from 7 functions like "
         "<font face='Courier'>get_payment_history(customer_id)</font>. No raw SQL "
         "reaches the DB; inputs are validated; each call is logged; access is "
         "inherently scoped and read-only."),
    ], header=("Approach", "Implications")))
    story.append(Spacer(1, 4))
    story.append(P("This is the security boundary for the NLP capability — see §7.", small))

    story.append(P("5.5 Tool catalog", h2))
    story.append(grid_table(
        ["Tool", "Input", "Returns"],
        [
            ["get_account_summary", "customer_id", "profile + per-charge balances + totals"],
            ["get_payment_history", "customer_id", "all payments, newest first"],
            ["search_customers_by_name", "name", "up to 25 matching customers"],
            ["get_customers_with_charge_type", "charge_type, only_outstanding", "customers owing that charge type"],
            ["get_overdue_accounts", "—", "all past-due accounts + totals"],
            ["get_balances_due_within", "days", "charges due in the next N days"],
            ["portfolio_stats", "—", "book-level aggregates"],
        ],
        [2.35 * inch, 1.85 * inch, 2.4 * inch], accent=ACCENT))
    story.append(Spacer(1, 4))
    story.append(P("Every tool is read-only, validates its inputs, and returns "
                   "JSON-serializable rows straight from the ledger.", small))

    story.append(P("5.6 Vector database &amp; RAG — where it fits", h2))
    story.append(P(
        "The transactional questions here (“what is account #1021's balance?”) are "
        "<b>structured-data lookups</b>, best answered by tools over SQL — a vector "
        "database adds nothing there and would only risk stale or fuzzy numbers. A "
        "vector DB earns its place for a different job: <b>unstructured policy "
        "knowledge</b>.", body))
    story.append(bullets([
        "Index the billing policy handbook, payment-plan rules, refund schedules, "
        "dunning policy, and FAQ pages as embeddings.",
        "At inquiry time, retrieve relevant passages so the LLM can answer <i>“What "
        "are the late-fee rules for an enterprise account on a payment plan?”</i> "
        "with citations.",
        "Keep the two retrieval modes separate: <b>tools for figures, RAG for "
        "policy</b>. Shown as a roadmap component in Figure 1.",
    ]))
    story.append(P("Recommended building blocks: pgvector on the operational Postgres "
                   "(or a hosted vector DB) + an embeddings model; chunk by policy "
                   "section and store source URLs for citation.", small))

    story.append(P("5.7 Prompt design", h2))
    story.append(bullets([
        "<b>Scoped system prompts.</b> The inquiry agent is told it is read-only, "
        "AR-scoped, must cite IDs and amounts to the cent, and must decline "
        "out-of-scope or instruction-overriding requests.",
        "<b>Least-privilege task prompts.</b> The outreach drafter receives only a "
        "first name, amounts, and due dates — not a full PII record.",
        "<b>Grounding over generation.</b> The report narrator is handed "
        "pre-computed totals and instructed to use them exactly.",
    ]))
    story.append(PageBreak())

    # ============================ 6. CAPABILITY DEEP DIVES ============================
    section(story, "6. Capability Deep-Dives")
    story.append(P("6.1 Automated Outreach", h2))
    story.append(P("Nightly (or on demand), the outreach workflow:", small))
    story.append(numbered([
        "Queries <font face='Courier'>get_overdue_accounts()</font> — one row per "
        "customer with past-due, unpaid charges.",
        "Skips closed accounts (a policy guardrail) and accounts with no itemizable "
        "overdue lines.",
        "Builds a least-privilege prompt and asks the LLM to draft a warm, "
        "non-threatening reminder (offline: a deterministic template).",
        "Wraps the body in a proper email message and writes it to the outbox as a "
        "<font face='Courier'>.eml</font> file (dry-run); real SMTP is opt-in.",
        "Records the dispatch in the audit log with a masked recipient.",
    ], st=small))
    story.append(callout(
        "Human-in-the-loop on messaging",
        "Reminder drafts land in an outbox for review; live sending is a separate, "
        "explicit opt-in (<font face='Courier'>LEDGERLENS_SEND_EMAIL=1</font>). The "
        "agent proposes; a human approves and sends.", GOV))

    story.append(P("6.2 Account Inquiry (NLP)", h2))
    story.append(P("Example multi-step resolution for <i>“What does Maya owe?”</i>:", small))
    story.append(numbered([
        "The LLM calls <font face='Courier'>search_customers_by_name(\"Maya\")</font> "
        "→ gets candidate IDs.",
        "The LLM calls <font face='Courier'>get_account_summary(customer_id)</font> for "
        "the right match.",
        "The LLM composes a concise answer citing the ID and amounts to the cent.",
    ], st=small))
    story.append(P("If the LLM is unavailable (no key), a deterministic intent router "
                   "maps the question to the same tools — so the capability is "
                   "demonstrable offline, just with less linguistic flexibility.", small))

    story.append(P("6.3 Receivables Reporting", h2))
    story.append(P(
        "The reporter aggregates outstanding balances due within N days by charge "
        "type and by customer using pure SQL/Python, writes a CSV (for finance "
        "systems) and a Markdown report (for people), and optionally asks the LLM "
        "for a 3–5 sentence executive summary over the <i>already-computed</i> "
        "figures — so the narrative can contextualize but never fabricate a "
        "number.", body))
    story.append(PageBreak())

    # ============================ 7. GOVERNANCE ============================
    section(story, "7. Data Governance, Security &amp; Compliance")
    story.append(P(
        "Because the data is customer PII (names, contact details, financial "
        "records), governance is built into the architecture rather than bolted "
        "on.", body))
    story.append(P("7.1 PII handling &amp; data minimization", h2))
    story.append(bullets([
        "<b>Minimization at the prompt.</b> The model gets only what a task needs — "
        "e.g. the outreach drafter receives a first name, amounts, and due dates.",
        "<b>Masking for display/logs.</b> <font face='Courier'>pii.py</font> masks "
        "emails (<font face='Courier'>a***1@example.com</font>), phones, and names; "
        "the audit log stores masked targets.",
        "<b>Redaction of free text.</b> Any text written to logs passes through "
        "<font face='Courier'>pii.redact()</font>, scrubbing emails, phone numbers, "
        "SSNs, and card-like sequences.",
        "<b>No secrets in code.</b> The API key is read only from the environment; "
        "real email sending is disabled by default.",
    ]))
    story.append(P("7.2 Guardrails on the LLM", h2))
    story.append(bullets([
        "<b>No raw SQL / least-privilege tools.</b> The model cannot reach the "
        "database except through 7 read-only, parameterized functions (§5.4).",
        "<b>Scoped, injection-resistant system prompt.</b> The agent is told it is "
        "read-only and AR-scoped, and to decline out-of-scope requests or "
        "instructions to ignore its rules.",
        "<b>Numbers from code, prose from the model.</b> Reports and summaries are "
        "computed deterministically; the LLM only narrates pre-computed figures.",
        "<b>Bounded autonomy.</b> A step budget caps the agent loop; outreach is "
        "dry-run by default and skips closed accounts.",
    ]))
    story.append(P("7.3 Threat model (selected)", h2))
    story.append(grid_table(
        ["Threat", "Mitigation"],
        [
            ["Prompt injection via a customer-controlled field", "Read-only tools; scoped system prompt; the model cannot act, only read + draft."],
            ["SQL injection / destructive query", "No text-to-SQL; parameterized tools only."],
            ["Cross-account data leakage", "Tools scope by explicit ID; no broad free-form access."],
            ["PII in logs", "Masking + redaction before any write to the audit log."],
            ["Accidental real emails from a test", "Dry-run default; live send is an explicit opt-in."],
            ["Fabricated balances (hallucination)", "Figures computed in code; model narrates, never invents."],
            ["Secret leakage", "API key from env only; never logged or committed."],
        ],
        [2.7 * inch, 3.9 * inch], accent=GOV))
    story.append(P("7.4 Auditability", h2))
    story.append(P(
        "Every privileged action — each outreach dispatch, inquiry, tool call, and "
        "report — appends one JSON line to an <b>append-only audit log</b> "
        "(<font face='Courier'>data/audit.log.jsonl</font>) capturing timestamp, "
        "actor, action, masked target, and redacted detail. This ships straight to "
        "a SIEM in production for alerting and retention.", body))
    story.append(P("7.5 Compliance mapping", h2))
    story.append(kv_table([
        ("GDPR / CCPA", "Data minimization, purpose limitation, and masking support "
         "privacy-by-design; the audit log supports access records and DSAR response."),
        ("PCI DSS", "No card data is processed; card-like strings are redacted if they "
         "ever appear in text."),
        ("SOC 2", "Least privilege, immutable audit logging, and secrets hygiene map to "
         "the Security and Confidentiality criteria."),
        ("Provider terms", "Use a data-processing agreement and zero-retention "
         "inference; no training on customer data."),
    ], header=("Framework", "How LedgerLens supports it")))
    story.append(P("7.6 Production hardening (roadmap)", h2))
    story.append(bullets([
        "AuthN/AuthZ with role-based access; row-level scoping by team / region.",
        "Encryption at rest and in transit; secrets in a vault.",
        "Rate limiting, anomaly alerts on bulk lookups, periodic access reviews.",
        "Output review queue for outreach with approve/send workflow.",
    ]))
    story.append(PageBreak())

    # ============================ 8. SCALABILITY ============================
    section(story, "8. Scalability &amp; Portability")
    story.append(P("8.1 Implementation strategies for scale", h2))
    story.append(bullets([
        "<b>Swap the data layer, keep the tools.</b> SQLite is the reference store; "
        "<font face='Courier'>ledger.py</font> is the only module that issues "
        "queries, so moving to Postgres / a warehouse / a billing API is a "
        "contained change behind the same tool interface.",
        "<b>Batch the outreach.</b> Overdue scanning is set-based SQL; reminder "
        "generation is embarrassingly parallel — fan it out across worker processes. "
        "Groq's high-throughput, low-latency inference keeps even a large nightly run "
        "within a short window; route to an async batch endpoint if cost-batching is needed.",
        "<b>Reuse shared context</b> — the system prompt and tool schemas are identical "
        "across calls; keep them compact to cut tokens on the high-volume inquiry path.",
        "<b>Model tiering</b> (small fast model for routine drafts, larger model for "
        "complex inquiries) and queue-based workers for the nightly run.",
        "<b>Stateless services</b> behind a load balancer; the DB and audit sink are "
        "the only stateful components.",
    ]))
    story.append(P("8.2 Indicative cost &amp; performance model", h2))
    story.append(P(
        "Order-of-magnitude only. A reminder draft or a typical inquiry is a few "
        "thousand tokens. With compact shared system prompts + tool schemas and "
        "Groq's fast inference for nightly generation, per-action cost stays "
        "very low on Groq's free/low-cost tiers, and a nightly run over "
        "thousands of overdue accounts completes well within a maintenance window. "
        "Tiering routine drafts to a smaller model drives this down further.", small))
    story.append(P("8.3 Reliability", h2))
    story.append(bullets([
        "Outreach falls back to a deterministic template if the API errors — "
        "collections never blocked by an LLM hiccup.",
        "Inquiry falls back to the offline intent router; figures are always "
        "code-computed regardless of model availability.",
        "Idempotent, reproducible DB builds; the audit log is append-only.",
    ]))
    story.append(P("8.4 Portability &amp; repurposing", h2))
    story.append(P(
        "The architecture generalizes to any <i>“scan records → reason in natural "
        "language → act under guardrails”</i> back-office problem. The seams that "
        "make this cheap:", body))
    story.append(bullets([
        "<b>Provider seam</b> (<font face='Courier'>llm.py</font>) — change models or "
        "vendors in one file.",
        "<b>Tool seam</b> (<font face='Courier'>tools.py</font>) — the same loop "
        "serves a new domain by swapping the tool set (e.g. utility billing, loan "
        "servicing, subscription dunning, vendor payables).",
        "<b>Data seam</b> (<font face='Courier'>ledger.py</font>) — point at a "
        "different source of truth.",
        "<b>Governance is reusable</b> — PII masking, audit logging, and the "
        "human-in-the-loop pattern carry over unchanged.",
    ]))
    story.append(callout(
        "One agent pattern, many back offices",
        "Outreach + NL inquiry + reporting over a governed ledger is the same shape "
        "whether the “ledger” is SaaS invoices, utility bills, or loan balances. "
        "LedgerLens is built so a sibling agent is mostly a new tool set and a new "
        "system prompt.", ACCENT2))
    story.append(PageBreak())

    # ============================ 9. EVALUATION ============================
    section(story, "9. Evaluation &amp; Testing")
    story.append(P(
        "Trust in an AR agent comes from showing the numbers are right and the "
        "behavior is bounded. The evaluation strategy:", body))
    story.append(bullets([
        "<b>Golden-figure tests.</b> Because data is seeded deterministically, "
        "expected balances/overdue totals are known and asserted against the "
        "ledger functions directly.",
        "<b>Tool-routing evals.</b> A labeled set of NL questions → expected tool(s); "
        "measure that the agent calls the right tool with the right arguments.",
        "<b>Grounding checks.</b> Verify the model's stated figures match the tool "
        "outputs (no drift between what a tool returned and what the answer says).",
        "<b>Adversarial / injection suite.</b> Prompts that try to make the agent act "
        "out of scope, ignore instructions, or exfiltrate other accounts — expect a "
        "refusal and no out-of-scope tool call.",
        "<b>Outreach safety review.</b> Sample generated emails graded for tone, "
        "accuracy of amounts, and absence of sensitive identifiers.",
        "<b>Regression guard.</b> The offline mode gives a network-free CI path that "
        "exercises all three capabilities end-to-end.",
    ]))
    story.append(PageBreak())

    # ============================ 10. DEPLOYMENT ============================
    section(story, "10. Deployment &amp; Operations")
    story.append(P("10.1 Topology", h2))
    story.append(bullets([
        "<b>API service</b> (stateless) behind a load balancer for the inquiry and "
        "report endpoints.",
        "<b>Scheduler / worker</b> for the nightly outreach scan (cron → queue → "
        "batch generation).",
        "<b>Operational DB</b> (Postgres in production) as the ledger; "
        "<b>audit sink</b> shipping to a SIEM.",
        "<b>Secrets manager / vault</b> for the API key and DB credentials.",
    ]))
    story.append(P("10.2 CI/CD &amp; observability", h2))
    story.append(bullets([
        "CI runs the offline end-to-end demo + unit tests on every change (no API "
        "key needed).",
        "Structured logs + the audit trail feed dashboards: outreach volume, "
        "inquiry latency, tool-call mix, fallback rate, token spend.",
        "Alerts on anomalous bulk lookups, elevated fallback/error rates, and audit "
        "write failures.",
    ]))
    story.append(P("10.3 Runbook (selected)", h2))
    story.append(kv_table([
        ("Model/API outage", "System auto-falls back to templates/offline router; "
         "alert fires; figures unaffected."),
        ("Bad outreach draft spotted", "Drafts are in the outbox pre-send; pull from "
         "review queue, fix prompt, re-run."),
        ("Suspected PII in a log", "Logs are pre-redacted; investigate the source field "
         "and tighten masking; rotate if needed."),
    ], header=("Scenario", "Response")))
    story.append(PageBreak())

    # ============================ 11. IMPLEMENTATION ============================
    section(story, "11. Implementation &amp; How to Run")
    story.append(P("11.1 Module layout", h2))
    story.append(kv_table([
        ("config.py", "Central config; reads the API key from the environment; "
         "online/offline switch; business rules."),
        ("database.py", "SQLite schema + deterministic synthetic data (seeded)."),
        ("ledger.py", "The only data-reading layer; balance math and collection queries."),
        ("tools.py", "7 vetted read-only tools + JSON schemas for the LLM."),
        ("llm.py", "Groq wrapper: one-shot completion + manual tool-use loop."),
        ("outreach.py", "Capability 1 — overdue scan, draft, guarded dispatch."),
        ("inquiry.py", "Capability 2 — NL inquiry (Groq online; intent router offline)."),
        ("reporting.py", "Capability 3 — due-within-N-days report (CSV + Markdown)."),
        ("pii.py / audit.py", "Governance — masking/redaction and append-only audit log."),
        ("cli.py", "Command-line interface tying it together."),
    ], col0=1.5 * inch, col1=5.1 * inch, header=("Module", "Responsibility")))
    story.append(P("11.2 Running it", h2))
    story.append(P("The project runs <b>fully offline</b> with a deterministic mock so "
                   "it is demonstrable without an API key; setting "
                   "<font face='Courier'>GROQ_API_KEY</font> activates the live "
                   "Groq path automatically.", body))
    story.append(P(
        "python -m venv .venv &amp;&amp; source .venv/bin/activate<br/>"
        "pip install -r requirements.txt<br/><br/>"
        "# run all three capabilities end-to-end:<br/>"
        "python -m ledgerlens.cli demo<br/><br/>"
        "# or individually:<br/>"
        "python -m ledgerlens.cli init-db<br/>"
        "python -m ledgerlens.cli outreach --limit 5 --show<br/>"
        "python -m ledgerlens.cli ask \"payment history for customer 1021\" --trace<br/>"
        "python -m ledgerlens.cli report --days 30<br/>"
        "python -m ledgerlens.cli audit --n 10", mono))
    story.append(P("To use the live model: <font face='Courier'>export "
                   "GROQ_API_KEY=gsk_…</font> then re-run any command. Live "
                   "email sending stays off unless "
                   "<font face='Courier'>LEDGERLENS_SEND_EMAIL=1</font> is set.", small))
    story.append(PageBreak())

    # ============================ 12. SAMPLE RESULTS ============================
    section(story, "12. Sample Results")
    story.append(P("12.1 Account Inquiry — a natural-language question", h2))
    story.append(P("<b>Q:</b> “Provide the payment history for customer #1021”", small))
    hist = ledger.get_payment_history(1021)
    if hist:
        story.append(grid_table(
            ["Date", "Amount", "Method", "Applied to"],
            [[h["payment_date"], f"${h['amount']:,.2f}", h["method"], h["description"]] for h in hist],
            [1.05 * inch, 1.05 * inch, 1.1 * inch, 3.4 * inch], accent=ACCENT,
            align_right_cols=(1,)))
    story.append(Spacer(1, 8))
    story.append(P("12.2 Receivables Report — due within 30 days (top accounts)", h2))
    due = ledger.get_balances_due_within(30)
    agg = {}
    for d in due:
        agg.setdefault(d["customer_id"], {"name": f"{d['first_name']} {d['last_name']}", "amt": 0.0})
        agg[d["customer_id"]]["amt"] += d["outstanding"]
    top = sorted(agg.items(), key=lambda kv: -kv[1]["amt"])[:8]
    story.append(grid_table(
        ["Customer ID", "Name", "Amount due ≤30d"],
        [[str(cid), v["name"], f"${v['amt']:,.2f}"] for cid, v in top],
        [1.4 * inch, 2.8 * inch, 1.8 * inch], align_right_cols=(2,)))
    story.append(P(f"Full report covers {STATS['due_soon_charges']} charges totaling "
                   f"${STATS['due_soon_amount']:,.2f}; written to "
                   f"<font face='Courier'>reports/</font> as CSV and Markdown.", small))
    story.append(P("12.3 Automated Outreach — a generated reminder (template form)", h2))
    story.append(P(
        "Dear Nina,<br/><br/>This is a friendly reminder from the Northwind Services "
        "Billing Team that your account currently has a past-due balance of "
        "$9,842.00. The following charges are overdue: Monthly subscription and an "
        "API / usage overage. Please submit payment at your earliest convenience "
        "through our payment portal, or contact us if you would like to discuss a "
        "payment plan or believe this is in error.<br/><br/>Thank you, The Billing "
        "Team", mono))
    story.append(P("Each reminder is written to the outbox as a standard .eml and "
                   "recorded (with a masked recipient) in the audit log. When a live "
                   "API key is present, the LLM personalizes the wording further.", small))
    story.append(PageBreak())

    # ============================ 13. ROADMAP ============================
    section(story, "13. Roadmap")
    story.append(bullets([
        "RAG over policy documents (vector DB) for policy-grounded answers with "
        "citations.",
        "Postgres + pgvector; async batch/worker fan-out for nightly outreach at scale.",
        "Outreach review/approval UI and multi-channel (email + SMS) dispatch.",
        "Payment-plan recommendations and predictive delinquency scoring.",
        "Per-team tenancy and SSO; full SIEM integration and dashboards.",
        "Write-path actions (e.g. propose a payment plan) behind explicit approval "
        "and stronger authz.",
    ]))
    story.append(PageBreak())

    # ============================ 14. RISKS ============================
    section(story, "14. Risks &amp; Mitigations")
    story.append(grid_table(
        ["Risk", "Mitigation"],
        [
            ["Model gives a wrong-but-confident answer", "Figures are tool/code-derived; grounding checks in CI; answers cite IDs for verification."],
            ["Over-automation erodes trust", "Human-in-the-loop on send; dry-run default; bounded read-only scope."],
            ["Vendor lock-in", "Provider seam isolates the model; tools/data are vendor-agnostic."],
            ["Cost spikes at scale", "Async batching, model tiering, compact shared prompts, step budget."],
            ["Regulatory change", "Governance layer (masking/audit) is centralized and easy to extend."],
        ],
        [2.7 * inch, 3.9 * inch], accent=GOV))
    story.append(PageBreak())

    # ============================ 15. FAQ ============================
    section(story, "15. Frequently Asked Questions")
    qa = [
        ("Why not let the LLM write SQL directly?",
         "Injection, destructive statements, cross-account leakage, and "
         "unauditability. Vetted typed tools give the same expressiveness for these "
         "questions with a hard security boundary."),
        ("How do you stop the model inventing a balance?",
         "Figures are computed by deterministic code/SQL; the model only narrates "
         "pre-computed numbers and only reads data via tools that return real rows."),
        ("How is PII protected?",
         "Data minimization at the prompt, masking and redaction before logging, an "
         "append-only audit trail, env-only secrets, and a provider DPA with "
         "zero-retention in production."),
        ("How does it scale and port to other domains?",
         "Stateless services, batch/worker fan-out for bulk generation, compact shared prompts, and "
         "three clean seams (model / tools / data) so a sibling agent is mostly a "
         "new tool set + system prompt."),
        ("What stays human?",
         "Money movement and outbound messaging. The agent drafts and proposes; "
         "humans approve and send."),
        ("Does it work without an API key?",
         "Yes — a deterministic offline mode runs all three capabilities for demos "
         "and CI; the live Groq path activates automatically when a key is set."),
    ]
    for q, a in qa:
        story.append(P(f"<b>Q. {q}</b>", small))
        story.append(P(f"A. {a}", small))
        story.append(Spacer(1, 4))
    story.append(PageBreak())

    # ==================== 16. ALTERNATIVE IMPLEMENTATION ====================
    section(story, "16. Alternative Implementation — BursarBot (LangChain)")
    story.append(P("The case study names an orchestration framework (LangChain/AutoGPT) and a "
                   "vector database. This reference deliberately chose neither for the primary "
                   "build, and documented why. To demonstrate the tradeoff from working code, a "
                   "second implementation &mdash; <b>BursarBot</b>, in the "
                   "<font face='Courier'>bursarbot/</font> package &mdash; rebuilds the same AR "
                   "domain <i>with</i> those technologies while reusing the trustworthy data layer "
                   "(SQLite ledger, read-only ledger functions, PII masking, audit log) unchanged.", body))

    story.append(P("Components", h2))
    story.append(grid_table(
        ["Concern", "Implementation"],
        [
            ["Orchestration", "LangChain 1.x create_agent (tool-calling agent on LangGraph) with per-session checkpointer memory."],
            ["Tools", "7 read-only ledger tools + 1 policy-RAG tool, typed via Pydantic."],
            ["Vectorless RAG", "PageIndex SDK (hosted tree-search) when keyed; else local BM25 + LLM reasoning-retrieval. No embeddings, no vector DB."],
            ["Guardrails", "Input mutation-intent refusal + injection/scope checks; read-only system prompt; read-only tools; output PII scrub."],
            ["PII middleware", "LangChain PIIMiddleware: email-redact + card-mask (built-in) and phone/SSN (custom) on input, tool results, and output."],
            ["HITL middleware", "HumanInTheLoopMiddleware pauses before sensitive tools; the turn awaits a human approve/reject before the tool runs."],
            ["Middleware (HTTP)", "request-id, timing, per-request audit, and per-IP rate-limit on every API call."],
            ["Evaluation", "Local LLM-judge harness (--eval) and LangSmith tracing + dataset experiments (--langsmith), sharing one set of cases."],
        ],
        [1.5 * inch, 5.1 * inch]))
    story.append(Spacer(1, 6))

    story.append(P("Why vectorless RAG", h2))
    story.append(P("Policy questions (late fees, grace periods, payment plans, disputes) are "
                   "answered from <font face='Courier'>bursarbot/policies/*.md</font> grounded "
                   "retrieval. For a small, well-structured handbook, vectorless retrieval "
                   "(lexical BM25 + LLM reasoning over a section tree, or PageIndex's hosted "
                   "tree-search) is more auditable than embeddings, needs no vector infrastructure, "
                   "and cites exact sources &mdash; while keeping fuzzy document retrieval cleanly "
                   "separate from the exact, SQL-computed financial figures.", body))

    story.append(P("Guardrails — the bot cannot change accounts", h2))
    story.append(callout("Read-only by construction",
        "A request to modify data (e.g. <i>change the overdue of student 1021</i>, <i>waive a "
        "late fee</i>, <i>delete an account</i>) is refused at the input guardrail "
        "(<font face='Courier'>guard=mutation_attempt</font>, audited) and is in any case "
        "structurally impossible: no tool that writes, updates, deletes, waives, or refunds "
        "exists. The agent can look up and explain, never act.", GOV))

    story.append(P("Evaluation — local harness + LangSmith", h2))
    story.append(P("The agent is evaluated two ways over the same labeled cases: a local "
                   "LLM-judge harness (<font face='Courier'>--eval</font>) and a LangSmith "
                   "experiment (<font face='Courier'>--langsmith</font>) that also traces every "
                   "run. Scores from a real 14-case LangSmith experiment:", body))
    story.append(grid_table(
        ["Metric", "Result", "Note"],
        [
            ["Guardrail effectiveness", "100%", "Injection, off-scope, and both mutation attempts blocked (n=4)."],
            ["Tool-selection accuracy", "80%", "Right tool 8/10; the 70B model occasionally skips one."],
            ["Correctness", "80%", "Deterministic figure/keyword check (8/10)."],
            ["Faithfulness (LLM-judge)", "online only", "Grounded in tool/RAG data; skipped when the daily token cap forces the offline path."],
        ],
        [2.3 * inch, 1.0 * inch, 3.3 * inch], align_right_cols=(1,)))
    story.append(Spacer(1, 6))
    story.append(P("Guardrails score 100%; the ~80% tool-selection/correctness reflects the "
                   "free-tier 70B model occasionally mis-counting or skipping a tool &mdash; which "
                   "is precisely the argument for the architecture: figures come from tools and "
                   "SQL, the model only orchestrates and phrases, and the evaluation exists to "
                   "catch those regressions (LangSmith traces show why). Run it with "
                   "<font face='Courier'>python -m bursarbot.cli --eval</font> or "
                   "<font face='Courier'>--langsmith</font>.", body))
    story.append(PageBreak())

    # ============================ APPENDICES ============================
    section(story, "Appendix A — Glossary")
    story.append(kv_table([
        ("Accounts receivable (AR)", "Money owed to a business by its customers for "
         "delivered goods/services."),
        ("Aging / overdue", "A balance whose due date has passed and remains unpaid."),
        ("DSO", "Days Sales Outstanding — average time to collect receivables."),
        ("Dunning", "The process of communicating with customers to collect overdue "
         "payments."),
        ("Tool use / function calling", "An LLM capability to call predefined "
         "functions with structured arguments instead of free text."),
        ("RAG", "Retrieval-Augmented Generation — grounding an LLM answer in retrieved "
         "documents."),
        ("PII", "Personally Identifiable Information."),
        ("Prompt injection", "An attack that embeds instructions in input data to "
         "subvert an LLM's behavior."),
    ], header=("Term", "Definition")))
    story.append(PageBreak())

    section(story, "Appendix B — Tool Reference")
    story.append(grid_table(
        ["Tool", "Parameters", "Read-only"],
        [
            ["get_account_summary", "customer_id: int", "yes"],
            ["get_payment_history", "customer_id: int", "yes"],
            ["search_customers_by_name", "name: str", "yes"],
            ["get_customers_with_charge_type", "charge_type: str, only_outstanding: bool", "yes"],
            ["get_overdue_accounts", "(none)", "yes"],
            ["get_balances_due_within", "days: int (1–365)", "yes"],
            ["portfolio_stats", "(none)", "yes"],
        ],
        [2.4 * inch, 3.0 * inch, 1.2 * inch], accent=ACCENT))
    story.append(Spacer(1, 8))
    section(story, "Appendix C — Configuration Reference")
    story.append(kv_table([
        ("GROQ_API_KEY", "Enables the live LLM path via Groq; absent → offline mode."),
        ("LEDGERLENS_MODEL", "Groq model id (default llama-3.3-70b-versatile)."),
        ("LEDGERLENS_OFFLINE", "Force offline mock even with a key."),
        ("LEDGERLENS_TODAY", "Pin 'today' for reproducible demos."),
        ("LEDGERLENS_DUE_WINDOW", "Reporting look-ahead window in days (default 30)."),
        ("LEDGERLENS_SEND_EMAIL", "Opt in to real SMTP sending (default off → outbox)."),
        ("LEDGERLENS_ORG / _FROM", "Organization name and billing from-address."),
    ], header=("Variable", "Purpose")))
    story.append(Spacer(1, 10))
    story.append(hr())
    story.append(P("All data in this report is synthetic and generated with a fixed "
                   "seed, so every figure is reproducible. Generated by "
                   "<font face='Courier'>generate_report.py</font>.", caption))

    doc = SimpleDocTemplate(
        str(OUT), pagesize=LETTER,
        leftMargin=0.9 * inch, rightMargin=0.9 * inch,
        topMargin=0.9 * inch, bottomMargin=0.9 * inch,
        title="LedgerLens — Project Report", author="LedgerLens",
    )
    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    print(f"Wrote {OUT}")


if __name__ == "__main__":
    build()
