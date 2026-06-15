"""Thin wrapper around the Anthropic Claude API.

Exposes two surfaces used by the rest of LedgerLens:

  * ``complete_text(...)``  — a single request/response (used to draft reminder
                              emails and report narratives).
  * ``run_agent(...)``      — a manual tool-use loop (used by the NLP inquiry
                              agent) that lets Claude call our vetted read-only
                              DB tools and reason over the results.

Both default to ``claude-opus-4-8`` with adaptive thinking and streaming
(streaming protects against HTTP timeouts on longer generations). Callers are
responsible for deciding whether to use this path or an offline fallback —
check ``ledgerlens.config.is_offline()`` first.
"""
from __future__ import annotations

from typing import Callable

from . import config

# The SDK is imported lazily so that `--offline` works even if `anthropic`
# is not installed in the environment.
_client = None


def get_client():
    global _client
    if _client is None:
        import anthropic

        _client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    return _client


def complete_text(system: str, user: str, *, max_tokens: int = 1500) -> str:
    """One-shot completion. Returns the concatenated text blocks."""
    client = get_client()
    parts: list[str] = []
    # Stream so large generations never hit the request timeout; collect the
    # final message at the end.
    with client.messages.stream(
        model=config.MODEL_ID,
        max_tokens=max_tokens,
        thinking={"type": "adaptive"},
        system=system,
        messages=[{"role": "user", "content": user}],
    ) as stream:
        final = stream.get_final_message()
    for block in final.content:
        if block.type == "text":
            parts.append(block.text)
    return "".join(parts).strip()


def run_agent(
    system: str,
    user: str,
    tools: list[dict],
    execute_tool: Callable[[str, dict], object],
    *,
    max_iterations: int = 8,
    max_tokens: int = 2000,
) -> tuple[str, list[dict]]:
    """Run a manual agentic loop until Claude stops calling tools.

    Returns ``(final_text, tool_trace)`` where ``tool_trace`` is a list of
    ``{"tool": name, "input": {...}}`` entries — handy for the audit log and
    for showing staff *how* an answer was derived.
    """
    import json

    client = get_client()
    messages: list[dict] = [{"role": "user", "content": user}]
    trace: list[dict] = []

    for _ in range(max_iterations):
        response = client.messages.create(
            model=config.MODEL_ID,
            max_tokens=max_tokens,
            thinking={"type": "adaptive"},
            system=system,
            tools=tools,
            messages=messages,
        )

        if response.stop_reason != "tool_use":
            text = next((b.text for b in response.content if b.type == "text"), "")
            return text.strip(), trace

        messages.append({"role": "assistant", "content": response.content})
        results = []
        for block in response.content:
            if block.type != "tool_use":
                continue
            trace.append({"tool": block.name, "input": block.input})
            try:
                output = execute_tool(block.name, dict(block.input))
                content = json.dumps(output, default=str)
                is_error = False
            except Exception as exc:  # surface tool errors back to the model
                content = f"Tool error: {exc}"
                is_error = True
            results.append({
                "type": "tool_result",
                "tool_use_id": block.id,
                "content": content,
                "is_error": is_error,
            })
        messages.append({"role": "user", "content": results})

    return ("I was unable to complete the request within the allowed number of "
            "steps. Please narrow the question."), trace
