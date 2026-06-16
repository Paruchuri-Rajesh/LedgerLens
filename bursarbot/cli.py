"""BursarBot terminal chat — a simple REPL over the LangChain agent.

Usage:
    python -m bursarbot.cli                 # interactive chat
    python -m bursarbot.cli "how much does customer 1021 owe?"   # one-shot
    python -m bursarbot.cli --eval          # run the evaluation harness
"""
from __future__ import annotations

import sys

from . import agent, config


def _banner() -> str:
    mode = "OFFLINE (deterministic)" if config.is_offline() else f"ONLINE · {config.MODEL_ID}"
    return (f"BursarBot — {config.ORG_NAME} billing assistant  [{mode}]\n"
            "LangChain agent · vectorless RAG · guardrails. Type 'exit' to quit, "
            "'reset' to clear memory.\n")


def _show(res: dict) -> None:
    meta = f"[{res['mode']}"
    if res.get("tools"):
        meta += " · tools: " + ", ".join(res["tools"])
    if res.get("sources"):
        meta += " · sources: " + ", ".join(res["sources"])
    meta += "]"
    print(f"\nBursarBot {meta}\n{res['answer']}\n")


def repl() -> int:
    print(_banner())
    session = "cli"
    while True:
        try:
            msg = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye.")
            return 0
        if not msg:
            continue
        if msg.lower() in {"exit", "quit"}:
            return 0
        if msg.lower() == "reset":
            agent.reset(session)
            print("(memory cleared)\n")
            continue
        res = agent.chat(msg, session_id=session)
        _show(res)
        # Human-in-the-loop: if the agent paused for approval, ask the operator.
        while res.get("requires_approval"):
            try:
                ans = input("  Approve this action? [y/N]: ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                ans = "n"
            res = agent.approve(session, decision=ans in {"y", "yes"})
            _show(res)


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if argv and argv[0] == "--eval":
        from . import evaluation
        return evaluation.main(argv[1:])
    if argv and argv[0] == "--langsmith":
        from . import langsmith_eval
        return langsmith_eval.main(argv[1:])
    if argv:
        _show(agent.chat(" ".join(argv), session_id="oneshot"))
        return 0
    return repl()


if __name__ == "__main__":
    sys.exit(main())
