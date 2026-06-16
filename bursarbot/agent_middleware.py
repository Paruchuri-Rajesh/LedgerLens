"""LangChain *agent* middleware (distinct from the FastAPI HTTP middleware).

LangChain 1.x lets you wrap an agent's model/tool calls with middleware. We use:

  * ``PIIMiddleware`` (built-in) — detects and redacts PII in the user input, the
    tool results the model sees, AND the final answer. Built-in ``email`` (redact)
    and ``credit_card`` (mask), plus CUSTOM ``phone`` and ``ssn`` detectors. This
    moves PII handling INTO the agent pipeline as a first-class guardrail (rather
    than only as a post-processing step), so customer emails never even reach the
    model in tool results.
  * ``ToolAuditMiddleware`` — a custom AgentMiddleware that audits every tool the
    model invokes (name + redacted args) via ``wrap_tool_call``.
  * ``ModelCallLimitMiddleware`` (built-in) — caps how many model calls a single
    turn may make, a hard stop against runaway tool loops.

Keeping PII/audit/limits as middleware (rather than scattered through the agent
body) mirrors how production agents layer cross-cutting concerns.
"""
from __future__ import annotations

import re

from langchain.agents.middleware import (
    AgentMiddleware, HumanInTheLoopMiddleware, InterruptOnConfig,
    ModelCallLimitMiddleware, PIIMiddleware,
)
from langchain.agents.middleware.pii import PIIMatch

from ledgerlens import audit, pii

from . import config

# --- Custom PII detectors (the built-ins cover email/credit_card/ip/mac/url) --

_PHONE_RE = re.compile(r"\+?\d[\d\-\.\s()]{7,}\d")
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")


def _detect_phone(text: str) -> list[PIIMatch]:
    """Phone detector that ignores ISO dates / money (requires >= 10 digits)."""
    out: list[PIIMatch] = []
    for m in _PHONE_RE.finditer(text):
        if len(re.sub(r"\D", "", m.group(0))) >= 10:
            out.append(PIIMatch(type="phone", value=m.group(0), start=m.start(), end=m.end()))
    return out


def _detect_ssn(text: str) -> list[PIIMatch]:
    return [PIIMatch(type="ssn", value=m.group(0), start=m.start(), end=m.end())
            for m in _SSN_RE.finditer(text)]


def build_pii_middleware() -> list[AgentMiddleware]:
    """PII guardrail middleware applied to input, tool results, and output."""
    everywhere = dict(apply_to_input=True, apply_to_output=True, apply_to_tool_results=True)
    return [
        PIIMiddleware("email", strategy="redact", **everywhere),
        PIIMiddleware("credit_card", strategy="mask", **everywhere),
        PIIMiddleware("phone", strategy="redact", detector=_detect_phone, **everywhere),
        PIIMiddleware("ssn", strategy="redact", detector=_detect_ssn, **everywhere),
    ]


class ToolAuditMiddleware(AgentMiddleware):
    """Audit each tool call the agent makes (cross-cutting accountability)."""

    name = "tool_audit"

    def __init__(self, *, session_getter=None):
        super().__init__()
        self._session_getter = session_getter or (lambda: "default")

    def wrap_tool_call(self, request, handler):
        tc = getattr(request, "tool_call", {}) or {}
        name = tc.get("name", "unknown")
        args = tc.get("args", {}) or {}
        # Redact any free-text args before they touch the log.
        safe_args = {k: (pii.redact(v) if isinstance(v, str) else v) for k, v in args.items()}
        audit.record("bursarbot.tool", actor="bursarbot",
                     detail=name, metadata={"args": str(safe_args)[:200],
                                            "session": self._session_getter()})
        return handler(request)


def build_hitl_middleware() -> list[AgentMiddleware]:
    """Human-in-the-loop: pause for approval before sensitive tools run.

    Configured via config.HITL_TOOLS. Each gated tool interrupts the agent; the
    caller must approve or reject before it executes. Returns [] when disabled.
    """
    if not config.HITL_TOOLS:
        return []
    interrupt_on = {
        tool: InterruptOnConfig(
            allowed_decisions=["approve", "reject"],
            description=f"Approval required before running '{tool}'.",
        )
        for tool in config.HITL_TOOLS
    }
    return [HumanInTheLoopMiddleware(
        interrupt_on=interrupt_on,
        description_prefix="BursarBot needs staff approval to run a sensitive action",
    )]


def build_middleware(session_getter=None) -> list[AgentMiddleware]:
    return [
        # PII guardrail FIRST: redact in input + tool results + output.
        *build_pii_middleware(),
        # Human-in-the-loop approval gate for sensitive tools.
        *build_hitl_middleware(),
        ToolAuditMiddleware(session_getter=session_getter),
        # Bound the number of model calls per turn (runaway-loop backstop).
        ModelCallLimitMiddleware(run_limit=config.MAX_TOOL_ITERATIONS, exit_behavior="end"),
    ]
