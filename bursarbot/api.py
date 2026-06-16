"""BursarBot chat API + web UI host (FastAPI).

A conversational front end over the LangChain agent. The HTTP middleware stack
(request-id, rate-limit, audit) wraps every call; the agent itself adds its own
guardrails and agent-middleware. Endpoints:

    GET  /                 -> the chat web UI
    GET  /api/mode         -> online/offline + provider + RAG backend
    POST /api/chat         -> {message, session_id} -> {answer, tools, sources, mode}
    POST /api/reset        -> clear a conversation thread
    GET  /api/policies     -> list the policy docs powering the RAG
    GET  /api/audit        -> recent audit entries

Run:  python -m bursarbot.api   (serves http://127.0.0.1:8100)
"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from pydantic import BaseModel

from ledgerlens import audit

from . import agent, config, middleware, pageindex_rag, rag

WEBAPP = Path(__file__).resolve().parent.parent / "webapp" / "chat.html"

app = FastAPI(title="BursarBot", description="LangChain AR chatbot", version="1.0.0")
middleware.install(app)


class ChatBody(BaseModel):
    message: str
    session_id: str = "default"


class ApproveBody(BaseModel):
    session_id: str = "default"
    approve: bool = True


def _rag_backend() -> str:
    if pageindex_rag.available():
        return "PageIndex SDK (hosted tree-search)"
    if not config.is_offline():
        return "Vectorless: BM25 + LLM reasoning-retrieval"
    return "Vectorless: BM25 lexical (offline)"


@app.get("/api/mode")
def mode() -> dict:
    offline = config.is_offline()
    return {
        "offline": offline,
        "label": "OFFLINE (deterministic)" if offline
        else f"ONLINE — {config.PROVIDER} · {config.MODEL_ID}",
        "orchestration": "LangChain create_agent + agent middleware",
        "rag": _rag_backend(),
        "guardrails": "PII middleware (in/out/tools) · injection/scope/mutation · read-only",
        "hitl": config.HITL_TOOLS,
        "backup": (f"Ollama · {config.OLLAMA_MODEL}" if config.OLLAMA_FALLBACK else "deterministic router"),
        "org": config.ORG_NAME,
    }


@app.post("/api/chat")
def chat(body: ChatBody) -> dict:
    return agent.chat(body.message, session_id=body.session_id, actor="web")


@app.post("/api/approve")
def approve(body: ApproveBody) -> dict:
    """Resume a turn paused by the human-in-the-loop middleware."""
    return agent.approve(body.session_id, decision=body.approve)


@app.post("/api/reset")
def reset(body: ChatBody) -> dict:
    agent.reset(body.session_id)
    return {"ok": True}


@app.get("/api/policies")
def policies() -> dict:
    secs = rag.load_sections()
    docs: dict[str, list[str]] = {}
    for s in secs:
        docs.setdefault(s.doc, []).append(s.title)
    return {"documents": docs, "section_count": len(secs)}


@app.get("/api/audit")
def get_audit(n: int = 30) -> dict:
    return {"entries": list(reversed(audit.tail(n)))}


@app.get("/")
def index() -> FileResponse:
    return FileResponse(str(WEBAPP))


def main() -> None:
    import uvicorn
    uvicorn.run("bursarbot.api:app", host="127.0.0.1", port=8100, reload=False)


if __name__ == "__main__":
    main()
