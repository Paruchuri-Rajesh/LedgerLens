"""Vectorless RAG via PageIndex — reasoning-based retrieval over a document TREE.

PageIndex (https://pageindex.ai) is a *vectorless* retrieval approach: instead of
embedding chunks into vectors and doing similarity search, it builds a hierarchical
**tree index** of a document (like a smart table of contents with per-node
summaries) and an LLM **reasons over the tree** to pick the relevant nodes. No
embeddings, no vector DB.

This module integrates the official ``pageindex`` SDK (the hosted PageIndex API)
when a ``PAGEINDEX_API_KEY`` is configured:

    submit_document(policies.pdf) -> doc_id
    is_retrieval_ready(doc_id)    -> poll until the tree is built
    submit_query(doc_id, query)   -> retrieval_id   (tree-search / reasoning)
    get_retrieval(retrieval_id)   -> relevant nodes (grounded text)

When no PageIndex key is present, it transparently falls back to a *local*
PageIndex-style retriever (``rag.py``): a header tree + LLM node selection
(online) or BM25 (offline) — same idea, no hosted dependency — so the chatbot
always works.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass

from . import config

# Reuse the Section dataclass shape from the local retriever for a uniform return.
from .rag import Section, load_sections

_INDEX_CACHE = config.PKG_DIR.parent / "data" / "pageindex_index.json"
_POLICY_PDF = config.PKG_DIR.parent / "data" / "policies.pdf"


def api_key() -> str | None:
    return os.environ.get("PAGEINDEX_API_KEY") or None


def available() -> bool:
    """True only when the PageIndex SDK can actually be used (key present)."""
    return bool(api_key())


# --- Build a PDF of the policy corpus (PageIndex ingests documents) --------

def _policies_fingerprint() -> str:
    import hashlib
    h = hashlib.sha256()
    for p in sorted(config.POLICIES_DIR.glob("*.md")):
        h.update(p.read_bytes())
    return h.hexdigest()[:16]


def _build_policy_pdf() -> str:
    """Render all policy markdown into one PDF for submission. Returns the path."""
    from reportlab.lib.pagesizes import LETTER
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, PageBreak

    styles = getSampleStyleSheet()
    story = []
    for p in sorted(config.POLICIES_DIR.glob("*.md")):
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.rstrip()
            if not line:
                story.append(Spacer(1, 6)); continue
            if line.startswith("# "):
                story.append(Paragraph(line[2:], styles["Title"]))
            elif line.startswith("## "):
                story.append(Paragraph(line[3:], styles["Heading2"]))
            else:
                story.append(Paragraph(line, styles["BodyText"]))
        story.append(PageBreak())
    _POLICY_PDF.parent.mkdir(parents=True, exist_ok=True)
    SimpleDocTemplate(str(_POLICY_PDF), pagesize=LETTER).build(story)
    return str(_POLICY_PDF)


# --- Hosted SDK: ensure the document is indexed (cached by fingerprint) ----

def _load_cache() -> dict:
    if _INDEX_CACHE.exists():
        try:
            return json.loads(_INDEX_CACHE.read_text())
        except Exception:
            return {}
    return {}


def _save_cache(d: dict) -> None:
    _INDEX_CACHE.parent.mkdir(parents=True, exist_ok=True)
    _INDEX_CACHE.write_text(json.dumps(d, indent=2))


def ensure_indexed(*, timeout: float = 120.0) -> str | None:
    """Submit the policy PDF to PageIndex (once) and return a ready doc_id."""
    if not available():
        return None
    from pageindex import PageIndexClient

    client = PageIndexClient(api_key=api_key())
    fp = _policies_fingerprint()
    cache = _load_cache()
    doc_id = cache.get("doc_id") if cache.get("fingerprint") == fp else None

    if not doc_id:
        pdf = _build_policy_pdf()
        resp = client.submit_document(pdf)
        doc_id = resp.get("doc_id") or resp.get("id") or resp.get("document_id")
        _save_cache({"fingerprint": fp, "doc_id": doc_id})

    # Poll until the tree is built and retrieval is ready.
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if client.is_retrieval_ready(doc_id):
                return doc_id
        except Exception:
            pass
        time.sleep(3)
    return doc_id  # may still be processing; caller falls back if queries fail


# --- Hosted SDK: reasoning retrieval --------------------------------------

def _coerce_nodes(payload: dict) -> list[Section]:
    """Parse PageIndex retrieval payloads (shape varies) into Sections."""
    nodes = (payload.get("retrieved_nodes") or payload.get("nodes")
             or payload.get("results") or payload.get("retrieval") or [])
    out: list[Section] = []
    for n in nodes if isinstance(nodes, list) else []:
        if not isinstance(n, dict):
            continue
        title = n.get("title") or n.get("node_title") or n.get("heading") or "policy"
        text = (n.get("relevant_content") or n.get("content") or n.get("text")
                or n.get("node_text") or n.get("summary") or "")
        if text:
            out.append(Section(id=f"pageindex#{title}", doc="policies", title=title, text=text))
    return out


def retrieve(query: str, k: int | None = None) -> list[Section]:
    """Tree-search retrieval via the hosted PageIndex SDK. [] on any failure."""
    k = k or config.RAG_TOP_K
    if not available():
        return []
    try:
        from pageindex import PageIndexClient
        client = PageIndexClient(api_key=api_key())
        doc_id = ensure_indexed()
        if not doc_id:
            return []
        sub = client.submit_query(doc_id, query, thinking=True)
        retrieval_id = sub.get("retrieval_id") or sub.get("id")
        if not retrieval_id:
            return _coerce_nodes(sub)[:k]  # some versions return inline
        deadline = time.time() + 30
        while time.time() < deadline:
            res = client.get_retrieval(retrieval_id)
            status = (res.get("status") or "").lower()
            if status in {"completed", "done", "success", ""} or res.get("retrieved_nodes"):
                return _coerce_nodes(res)[:k]
            if status in {"failed", "error"}:
                return []
            time.sleep(2)
        return []
    except Exception:
        return []
