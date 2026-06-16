"""BursarBot — a LangChain chatbot for AR collection & inquiry.

A second, conversational front end for the same accounts-receivable domain as
LedgerLens, rebuilt around the technologies named in the case study:

  * Orchestration  — LangChain tool-calling agent (AgentExecutor) + memory.
  * Knowledge       — VECTORLESS RAG over policy documents (BM25 lexical
                      retrieval + optional LLM reasoning-retrieval; no embeddings).
  * Guardrails      — input (PII / injection / scope) and output (PII redaction,
                      grounding) checks around every turn.
  * Middleware      — FastAPI middleware: request-id, timing, audit, rate-limit.
  * Evaluation      — an LLM-as-judge + deterministic eval harness.

It reuses LedgerLens's trustworthy data layer (the SQLite ledger, the read-only
ledger functions, PII masking, and the audit log) so the figures stay exact and
governed — the chatbot only adds a conversational, policy-aware surface.
"""

__version__ = "1.0.0"
