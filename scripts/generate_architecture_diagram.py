"""Render the LedgerLens architecture diagram to docs/architecture.png.

Pure matplotlib (no graphviz dependency) so it runs anywhere the rest of the
project does. Run:  python scripts/generate_architecture_diagram.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.patches as mpatches
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "architecture.png"
OUT.parent.mkdir(parents=True, exist_ok=True)

# Palette
C_USER = "#2D6A9F"
C_IF = "#3E8E7E"
C_ORCH = "#B5651D"
C_LLM = "#6A4C93"
C_GOV = "#9A2D41"
C_DATA = "#445566"
C_BG = "#FFFFFF"
C_LANE = "#F2F4F7"
WHITE = "#FFFFFF"


def box(ax, x, y, w, h, text, color, *, fc=None, fontsize=10, text_color=WHITE, lw=1.5):
    fc = fc or color
    p = FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.08",
                       linewidth=lw, edgecolor=color, facecolor=fc, zorder=3)
    ax.add_patch(p)
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center",
            fontsize=fontsize, color=text_color, zorder=4, wrap=True)
    return (x + w / 2, y + h / 2, x, y, w, h)


def lane(ax, y, h, label, color):
    ax.add_patch(mpatches.Rectangle((0.2, y), 15.6, h, facecolor=C_LANE,
                                    edgecolor="none", zorder=1))
    ax.text(0.4, y + h - 0.18, label, ha="left", va="top", fontsize=9,
            color=color, fontweight="bold", style="italic", zorder=2)


def arrow(ax, p1, p2, color="#333333", style="-|>", lw=1.6, ls="-"):
    a = FancyArrowPatch(p1, p2, arrowstyle=style, mutation_scale=14,
                        linewidth=lw, color=color, zorder=5, linestyle=ls,
                        shrinkA=2, shrinkB=2)
    ax.add_patch(a)


def main() -> int:
    fig, ax = plt.subplots(figsize=(15, 11))
    ax.set_xlim(0, 16)
    ax.set_ylim(0, 22)
    ax.axis("off")

    ax.text(8, 21.4, "LedgerLens — AR Collection & Inquiry System",
            ha="center", fontsize=20, fontweight="bold", color="#1A1A1A")
    ax.text(8, 20.85, "AI agent architecture for accounts-receivable collection, NLP inquiry, and reporting",
            ha="center", fontsize=11, color="#555555")

    # --- Lanes (bottom to top in y) ---
    lane(ax, 17.6, 2.4, "ACTORS", C_USER)
    lane(ax, 14.4, 2.7, "INTERFACE", C_IF)
    lane(ax, 10.4, 3.5, "ORCHESTRATION  (LedgerLens core)", C_ORCH)
    lane(ax, 6.9, 3.0, "REASONING  &  GOVERNED TOOLS", C_LLM)
    lane(ax, 2.6, 3.9, "DATA  &  GOVERNANCE", C_DATA)

    # --- Actors ---
    staff = box(ax, 2.0, 18.2, 4.0, 1.2, "Collections / Billing Staff\n(natural-language questions)", C_USER, fontsize=9.5)
    sched = box(ax, 7.2, 18.2, 3.6, 1.2, "Scheduler / Cron\n(nightly outreach)", C_USER, fontsize=10)
    fin = box(ax, 11.6, 18.2, 3.4, 1.2, "Finance / Leadership\n(reports)", C_USER, fontsize=10)

    # --- Interface ---
    cli = box(ax, 3.0, 15.0, 4.2, 1.5, "CLI  /  REST API\n(role-based access, authN/Z)", C_IF, fontsize=10)
    api = box(ax, 9.0, 15.0, 4.4, 1.5, "Request handler\n(rate limiting, validation)", C_IF, fontsize=10)

    # --- Orchestration: three capabilities ---
    cap1 = box(ax, 1.0, 11.1, 4.3, 2.3,
               "Capability 1\nAutomated Outreach\n\n• scan overdue\n• draft reminder (LLM)\n• dispatch (dry-run/SMTP)",
               C_ORCH, fontsize=9)
    cap2 = box(ax, 5.85, 11.1, 4.3, 2.3,
               "Capability 2\nAccount Inquiry (NLP)\n\n• NL → tool calls\n• reason over results\n• cite IDs & amounts",
               C_ORCH, fontsize=9)
    cap3 = box(ax, 10.7, 11.1, 4.3, 2.3,
               "Capability 3\nReceivables Report\n\n• balances due ≤ 30d\n• by type / by customer\n• CSV + Markdown",
               C_ORCH, fontsize=9)

    # --- Reasoning & tools ---
    claude = box(ax, 1.0, 7.4, 4.6, 2.0,
                 "Claude  (claude-opus-4-8)\nAnthropic Messages API\n\nadaptive thinking · tool-use loop",
                 C_LLM, fontsize=9.5)
    toolbox = box(ax, 6.1, 7.4, 4.7, 2.0,
                  "Vetted read-only tools\n(function calling)\n\naccount_summary · payment_history\noverdue · due_within · charge_type",
                  C_LLM, fontsize=8.6)
    guard = box(ax, 11.3, 7.4, 3.9, 2.0,
                "Guardrails\n\n• no raw SQL\n• scope + injection defense\n• least-privilege prompts",
                C_GOV, fontsize=9)

    # --- Data & governance ---
    box(ax, 1.0, 3.0, 4.3, 2.9,
        "SQLite Ledger\n(single source of truth)\n\ncustomers\ncharges\npayments\n+ charge_balances view",
        C_DATA, fontsize=9)
    gov = box(ax, 5.85, 4.3, 4.3, 1.6,
              "PII masking  ·  Audit log\n(append-only JSONL)",
              C_GOV, fontsize=9.5)
    outbox = box(ax, 5.85, 3.0, 4.3, 1.0, "Email Outbox (.eml)", C_DATA, fontsize=9.5)
    vec = box(ax, 10.7, 4.3, 4.3, 1.6,
              "Vector DB (RAG) — roadmap\npolicies · FAQs · payment-plan rules",
              C_DATA, fc="#FFFFFF", text_color=C_DATA, fontsize=8.8, lw=1.4)
    reports = box(ax, 10.7, 3.0, 4.3, 1.0, "Report store (CSV / MD / PDF)", C_DATA, fontsize=9.2)

    # --- Arrows: actors -> interface ---
    arrow(ax, (staff[0], 18.2), (cli[0], 16.5), C_USER)
    arrow(ax, (sched[0], 18.2), (api[0] - 1.0, 16.5), C_USER)
    arrow(ax, (fin[0], 18.2), (api[0] + 0.8, 16.5), C_USER)

    # interface -> orchestration
    arrow(ax, (cli[0], 15.0), (cap2[0], 13.4), C_IF)
    arrow(ax, (api[0] - 1.2, 15.0), (cap1[0], 13.4), C_IF)
    arrow(ax, (api[0] + 1.2, 15.0), (cap3[0], 13.4), C_IF)

    # orchestration -> reasoning
    arrow(ax, (cap1[0], 11.1), (claude[0], 9.4), C_ORCH)
    arrow(ax, (cap2[0], 11.1), (claude[0] + 0.6, 9.4), C_ORCH)
    arrow(ax, (cap3[0], 11.1), (claude[0] + 1.2, 9.4), C_ORCH, ls="--")

    # claude <-> tools (loop)
    arrow(ax, (5.6, 8.6), (6.1, 8.6), C_LLM)
    arrow(ax, (6.1, 8.1), (5.6, 8.1), C_LLM)
    ax.text(5.85, 8.95, "tool_use ⟲ tool_result", ha="center", fontsize=7.5,
            color=C_LLM, style="italic")
    # tools governed by guardrails
    arrow(ax, (10.8, 8.4), (11.3, 8.4), C_GOV)

    # tools -> data
    arrow(ax, (toolbox[0], 7.4), (3.2 + 1.2, 5.9), C_LLM)
    # outreach -> outbox
    arrow(ax, (cap1[0] - 0.5, 11.1), (3.4, 5.9), C_ORCH, ls=":")
    arrow(ax, (claude[0], 7.4), (3.2, 5.9), C_LLM, ls=":")
    arrow(ax, (7.0, 7.4), (outbox[0], 4.0), C_ORCH, ls=":")

    # everything -> audit/PII
    arrow(ax, (claude[0] + 2.0, 7.4), (gov[0] - 1.0, 5.9), C_GOV, ls="--")
    arrow(ax, (cap3[0], 11.0), (reports[0], 4.0), C_ORCH, ls=":")
    # optional RAG
    arrow(ax, (guard[0], 7.4), (vec[0], 5.9), C_DATA, ls="--")

    # legend
    handles = [
        mpatches.Patch(color=C_USER, label="Actors"),
        mpatches.Patch(color=C_IF, label="Interface"),
        mpatches.Patch(color=C_ORCH, label="Orchestration"),
        mpatches.Patch(color=C_LLM, label="Reasoning / Tools"),
        mpatches.Patch(color=C_GOV, label="Governance / Guardrails"),
        mpatches.Patch(color=C_DATA, label="Data"),
    ]
    ax.legend(handles=handles, loc="lower center", ncol=6, fontsize=9,
              frameon=False, bbox_to_anchor=(0.5, -0.02))

    ax.text(15.8, 0.2, "solid = request flow   ·   dotted = data write   ·   dashed = governance / roadmap",
            ha="right", fontsize=8, color="#777777", style="italic")

    fig.savefig(OUT, dpi=150, bbox_inches="tight", facecolor=C_BG)
    print(f"Wrote {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
