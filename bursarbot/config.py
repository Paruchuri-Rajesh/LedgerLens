"""BursarBot configuration — layered on top of LedgerLens config.

Reuses LedgerLens's paths, model id, API key, and offline switch so the two
front ends never disagree about the environment. Adds chatbot-specific knobs.
"""
from __future__ import annotations

import os
from pathlib import Path

from ledgerlens import config as _ll

# Re-export the shared bits so bursarbot code imports from one place.
PROVIDER = _ll.PROVIDER
MODEL_ID = _ll.MODEL_ID
GROQ_API_KEY = _ll.GROQ_API_KEY
ORG_NAME = _ll.ORG_NAME
today = _ll.today
is_offline = _ll.is_offline

# --- Paths ----------------------------------------------------------------
PKG_DIR = Path(__file__).resolve().parent
POLICIES_DIR = PKG_DIR / "policies"

# --- Agent knobs ----------------------------------------------------------
TEMPERATURE = float(os.environ.get("BURSARBOT_TEMPERATURE", "0.2"))
MAX_TOOL_ITERATIONS = int(os.environ.get("BURSARBOT_MAX_ITERS", "6"))
RAG_TOP_K = int(os.environ.get("BURSARBOT_RAG_K", "3"))

# Reasoning-retrieval (LLM picks sections) when online; BM25-only when offline
# or when explicitly disabled.
USE_LLM_RETRIEVAL = os.environ.get("BURSARBOT_LLM_RETRIEVAL", "1").lower() in {"1", "true", "yes"}

# --- Rate limiting (middleware) -------------------------------------------
RATE_LIMIT_PER_MIN = int(os.environ.get("BURSARBOT_RATE_LIMIT", "60"))

# --- Local Ollama fallback model ------------------------------------------
# When the primary (Groq) is unavailable/rate-limited, fall back to a LOCAL
# Ollama model before resorting to the deterministic router. Free, no limits.
OLLAMA_FALLBACK = os.environ.get("BURSARBOT_OLLAMA_FALLBACK", "1").lower() in {"1", "true", "yes"}
OLLAMA_MODEL = os.environ.get("BURSARBOT_OLLAMA_MODEL", "llama3.1:8b")
OLLAMA_BASE_URL = os.environ.get("OLLAMA_HOST", "http://localhost:11434")

# --- LangSmith tracing ----------------------------------------------------
# If a LangSmith key is present, auto-enable tracing so every agent run (chat,
# API, eval) is recorded in the LangSmith UI. Get a free key at smith.langchain.com.
if os.environ.get("LANGSMITH_API_KEY"):
    os.environ.setdefault("LANGSMITH_TRACING", "true")
    os.environ.setdefault("LANGSMITH_PROJECT", "bursarbot")

# --- Human-in-the-loop (middleware) ---------------------------------------
# Comma-separated tool names that require human approval before they run. The
# agent pauses (interrupt) and the caller must approve/reject. Default gates the
# full-account-dossier read; set BURSARBOT_HITL_TOOLS="" to disable.
HITL_TOOLS = [
    t.strip() for t in os.environ.get("BURSARBOT_HITL_TOOLS", "get_account_summary").split(",")
    if t.strip()
]
