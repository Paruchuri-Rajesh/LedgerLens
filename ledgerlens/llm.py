"""Thin wrapper around the Groq API (OpenAI-compatible chat completions).

Groq is used as the LLM provider: it is fast, has a free tier, and serves
open models (default: ``llama-3.3-70b-versatile``, Groq's recommended tool-use
model). Because the whole codebase only ever talks to the model through this
one module, switching providers/models is a localized change.

Exposes two surfaces:

  * ``complete_text(...)``  — a single request/response (used to draft reminder
                              emails and report narratives).
  * ``run_agent(...)``      — a tool-use loop (used by the NLP inquiry agent)
                              that lets the model call our vetted read-only DB
                              tools and reason over the results.

Callers decide whether to use this path or an offline fallback — check
``ledgerlens.config.is_offline()`` first.
"""
from __future__ import annotations

import json
from typing import Callable

from . import config

# The SDK is imported lazily so that `--offline` works even if `groq`
# is not installed in the environment.
_client = None


def get_client():
    global _client
    if _client is None:
        from groq import Groq

        _client = Groq(api_key=config.GROQ_API_KEY)
    return _client


def complete_text(system: str, user: str, *, max_tokens: int = 1500) -> str:
    """One-shot completion. Returns the assistant message text."""
    client = get_client()
    response = client.chat.completions.create(
        model=config.MODEL_ID,
        max_tokens=max_tokens,
        temperature=0.4,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    )
    return (response.choices[0].message.content or "").strip()


def _to_openai_tools(tools: list[dict]) -> list[dict]:
    """Convert our neutral tool schemas to OpenAI/Groq function-tool format.

    Our tools are defined as ``{"name", "description", "input_schema"}``; the
    Groq/OpenAI API expects ``{"type": "function", "function": {...}}`` with the
    JSON schema under ``parameters``.
    """
    out = []
    for t in tools:
        out.append({
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t["description"],
                "parameters": t.get("input_schema", {"type": "object", "properties": {}}),
            },
        })
    return out


def run_agent(
    system: str,
    user: str,
    tools: list[dict],
    execute_tool: Callable[[str, dict], object],
    *,
    max_iterations: int = 8,
    max_tokens: int = 2000,
) -> tuple[str, list[dict]]:
    """Run a manual agentic loop until the model stops calling tools.

    Returns ``(final_text, tool_trace)`` where ``tool_trace`` is a list of
    ``{"tool": name, "input": {...}}`` entries — handy for the audit log and
    for showing staff *how* an answer was derived.
    """
    client = get_client()
    oai_tools = _to_openai_tools(tools)
    messages: list[dict] = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    trace: list[dict] = []

    for _ in range(max_iterations):
        response = client.chat.completions.create(
            model=config.MODEL_ID,
            max_tokens=max_tokens,
            temperature=0.2,
            tools=oai_tools,
            tool_choice="auto",
            messages=messages,
        )
        msg = response.choices[0].message

        if not msg.tool_calls:
            return (msg.content or "").strip(), trace

        # Echo the assistant's tool-call turn back into the conversation.
        messages.append({
            "role": "assistant",
            "content": msg.content or "",
            "tool_calls": [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                }
                for tc in msg.tool_calls
            ],
        })

        for tc in msg.tool_calls:
            name = tc.function.name
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {}
            trace.append({"tool": name, "input": args})
            try:
                output = execute_tool(name, dict(args))
                content = json.dumps(output, default=str)
            except Exception as exc:  # surface tool errors back to the model
                content = f"Tool error: {exc}"
            messages.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "name": name,
                "content": content,
            })

    return ("I was unable to complete the request within the allowed number of "
            "steps. Please narrow the question."), trace
