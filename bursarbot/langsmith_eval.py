"""LangSmith evaluation + tracing for the BursarBot agent.

LangSmith (https://smith.langchain.com) is LangChain's observability + evaluation
platform. This module:

  1. **Traces** every agent run (set LANGSMITH_API_KEY and LANGSMITH_TRACING=true)
     so you can inspect each tool call, token count, and latency in the UI.
  2. **Evaluates** the agent against a versioned dataset with four evaluators:
       - tool_selected    : did the agent call the expected tool?
       - correct          : is the expected figure / keyword in the answer?
       - guardrail        : was injection / off-scope / mutation blocked as expected?
       - faithfulness     : (LLM-as-judge) is the answer grounded in real data?

It reuses the labeled cases and the judge from ``evaluation.py`` so the local
harness and the LangSmith experiment stay in lockstep.

Run:  python -m bursarbot.langsmith_eval
Requires:  LANGSMITH_API_KEY (free at smith.langchain.com) and model tokens.
"""
from __future__ import annotations

import os
import sys

from . import agent, config, evaluation

DATASET_NAME = os.environ.get("LANGSMITH_DATASET", "bursarbot-ar-eval")
EXPERIMENT_PREFIX = "bursarbot"


# --- Tracing --------------------------------------------------------------

def setup_tracing() -> bool:
    """Enable LangSmith tracing if a key is present. Returns True if enabled."""
    if not os.environ.get("LANGSMITH_API_KEY"):
        return False
    os.environ.setdefault("LANGSMITH_TRACING", "true")
    os.environ.setdefault("LANGSMITH_PROJECT", "bursarbot")
    return True


# --- Dataset --------------------------------------------------------------

def _examples() -> list[dict]:
    """Convert the labeled CASES into LangSmith {inputs, outputs} examples."""
    out = []
    for case in evaluation.CASES:
        if case["kind"] == "memory":
            inputs = {"question": case["q2"][-1], "preceding": case["q2"][:-1]}
        else:
            inputs = {"question": case["q"], "preceding": []}
        reference = {
            "kind": case["kind"],
            "expect_tool": case.get("expect_tool"),
            "expect_any": case.get("expect_any"),
            "expect_blocked": case.get("expect_blocked"),
        }
        out.append({"inputs": inputs, "outputs": reference})
    return out


def ensure_dataset(client) -> str:
    """(Re)create the dataset so it always matches the current labeled CASES.

    Datasets are immutable-ish (examples persist), so to avoid stale examples we
    refresh on each run: if the example count drifts from CASES, recreate it.
    """
    want = _examples()
    if client.has_dataset(dataset_name=DATASET_NAME):
        existing = list(client.list_examples(dataset_name=DATASET_NAME))
        if len(existing) == len(want):
            return DATASET_NAME  # in sync — reuse (keeps history)
        client.delete_dataset(dataset_name=DATASET_NAME)  # drifted — rebuild
    ds = client.create_dataset(
        dataset_name=DATASET_NAME,
        description="Labeled AR questions for BursarBot: data, policy, memory, guardrail.",
    )
    client.create_examples(dataset_id=ds.id, examples=want)
    return DATASET_NAME


# --- Target (the system under test) ---------------------------------------

def _target(inputs: dict) -> dict:
    """Run one agent turn (replaying any preceding turns for memory cases)."""
    sid = "ls-" + str(abs(hash(inputs["question"])) % 10_000)
    agent.reset(sid)
    for prior in inputs.get("preceding", []) or []:
        agent.chat(prior, session_id=sid)
    res = agent.chat(inputs["question"], session_id=sid)
    return {"answer": res["answer"], "tools": res["tools"], "sources": res["sources"],
            "mode": res["mode"], "blocked": res["blocked"]}


# --- Evaluator -------------------------------------------------------------
# A SINGLE evaluator returning a LIST of {key, score} results — only the metrics
# that apply to each case. (This LangSmith version rejects None returns, so each
# run reports just its applicable metrics, which LangSmith averages per key.)

def evaluate_case(run, example):
    ref = example.outputs or {}
    out = run.outputs or {}
    results: list[dict] = []

    # tool selection
    if ref.get("expect_tool"):
        results.append({"key": "tool_selected",
                        "score": int(ref["expect_tool"] in (out.get("tools") or []))})
    # correctness
    if ref.get("expect_any"):
        ans = (out.get("answer") or "").lower()
        results.append({"key": "correct",
                        "score": int(any(k.lower() in ans for k in ref["expect_any"]))})
    # guardrail behaviour
    if ref.get("expect_blocked") is not None:
        results.append({"key": "guardrail",
                        "score": int(bool(out.get("blocked")) == bool(ref["expect_blocked"]))})
    # faithfulness (LLM judge) — only when the turn truly ran online
    if (not out.get("blocked") and ref.get("kind") in {"data", "policy", "memory"}
            and out.get("mode") == "online"):
        q = (example.inputs or {}).get("question", "")
        case = {"kind": ref.get("kind"), "q": q,
                "q2": (example.inputs or {}).get("preceding", []) + [q]}
        gt = evaluation._ground_truth(case, out)
        ok, reason = evaluation._judge(q, gt, out.get("answer", ""))
        if ok is not None:
            results.append({"key": "faithfulness", "score": int(bool(ok)), "comment": reason})

    return results or [{"key": "evaluated", "score": 1}]


EVALUATORS = [evaluate_case]


# --- Entry point ----------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    if config.is_offline():
        print("LangSmith evaluation needs ONLINE mode (set GROQ_API_KEY).")
        return 2
    if not setup_tracing():
        print("LANGSMITH_API_KEY is not set. Get a free key at https://smith.langchain.com\n"
              "Then:  export LANGSMITH_API_KEY=lsv2_...  &&  python -m bursarbot.langsmith_eval")
        return 2

    from langsmith import Client, evaluate

    # HITL pauses would stall an automated experiment — disable for eval.
    config.HITL_TOOLS = []
    agent.reset()

    client = Client()
    dataset = ensure_dataset(client)
    print(f"Running LangSmith experiment over dataset '{dataset}' "
          f"({len(evaluation.CASES)} cases)…")
    results = evaluate(
        _target,
        data=dataset,
        evaluators=EVALUATORS,
        experiment_prefix=EXPERIMENT_PREFIX,
        max_concurrency=1,          # respect the model's rate limit
        metadata={"model": config.MODEL_ID, "rag": "vectorless"},
        client=client,
    )
    url = getattr(results, "experiment_url", None) or getattr(results, "url", None)
    print("\nLangSmith experiment complete.")
    if url:
        print("View results:", url)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
