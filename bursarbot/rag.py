"""Vectorless RAG over the policy documents.

"RAG" = Retrieval-Augmented Generation: ground the model's policy answers in
approved text instead of letting it recall from memory. "Vectorless" = we do NOT
embed text into vectors or use a vector database. Retrieval is done two ways,
both fully inspectable:

  1. BM25 lexical retrieval (deterministic, offline, no dependencies) — classic
     keyword relevance scoring over header-split document sections.
  2. LLM reasoning-retrieval (optional, online) — the model is shown a compact
     MAP of section titles and selects the relevant ones. This is "retrieval by
     reasoning over structure" rather than by vector similarity.

The default is a hybrid: BM25 shortlists candidates, then (online) the LLM picks
from the shortlist. Everything returned is real text from the policy files, so
answers can cite a source and cannot be invented.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from functools import lru_cache

from ledgerlens import llm as _llm

from . import config


@dataclass
class Section:
    id: str          # e.g. "billing_policy#Late fees"
    doc: str         # source file stem
    title: str       # the ## header
    text: str        # full section text (header + body)


_WORD_RE = re.compile(r"[a-z0-9]+")


def _tokenize(text: str) -> list[str]:
    return _WORD_RE.findall(text.lower())


@lru_cache(maxsize=1)
def load_sections() -> list[Section]:
    """Split every policy .md into sections by '## ' headers."""
    sections: list[Section] = []
    for path in sorted(config.POLICIES_DIR.glob("*.md")):
        doc = path.stem
        raw = path.read_text(encoding="utf-8")
        # Split on level-2 headers; keep the header with its body.
        parts = re.split(r"(?m)^##\s+", raw)
        for part in parts:
            part = part.strip()
            if not part or part.startswith("#"):
                # The leading chunk before the first '##' is the doc H1 — skip it.
                continue
            title = part.splitlines()[0].strip()
            sections.append(Section(id=f"{doc}#{title}", doc=doc, title=title,
                                    text="## " + part))
    return sections


# --- BM25 (pure Python, no vectors) ---------------------------------------

class _BM25:
    def __init__(self, docs_tokens: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.docs = docs_tokens
        self.N = len(docs_tokens)
        self.avgdl = sum(len(d) for d in docs_tokens) / max(self.N, 1)
        self.df: dict[str, int] = {}
        for d in docs_tokens:
            for w in set(d):
                self.df[w] = self.df.get(w, 0) + 1
        self.idf = {
            w: math.log(1 + (self.N - n + 0.5) / (n + 0.5))
            for w, n in self.df.items()
        }

    def scores(self, query: str) -> list[float]:
        q = _tokenize(query)
        out = []
        for d in self.docs:
            dl = len(d)
            score = 0.0
            for w in q:
                if w not in self.idf:
                    continue
                tf = d.count(w)
                denom = tf + self.k1 * (1 - self.b + self.b * dl / max(self.avgdl, 1))
                score += self.idf[w] * (tf * (self.k1 + 1)) / max(denom, 1e-9)
            out.append(score)
        return out


@lru_cache(maxsize=1)
def _bm25() -> _BM25:
    return _BM25([_tokenize(s.text) for s in load_sections()])


def bm25_rank(query: str, k: int) -> list[tuple[Section, float]]:
    secs = load_sections()
    scores = _bm25().scores(query)
    ranked = sorted(zip(secs, scores), key=lambda x: -x[1])
    return [(s, sc) for s, sc in ranked if sc > 0][:k]


# --- LLM reasoning-retrieval (optional, online) ---------------------------

_SELECT_SYSTEM = (
    "You are a retrieval router for a billing policy knowledge base. Given a user "
    "question and a numbered MAP of policy sections, return ONLY a JSON array of the "
    "section numbers (most relevant first, at most {k}) that are needed to answer. "
    "If none are relevant, return []. No prose, just the JSON array."
)


def llm_select(query: str, candidates: list[Section], k: int) -> list[Section]:
    """Ask the LLM which candidate sections are relevant (reasoning-retrieval)."""
    if not candidates:
        return []
    mapping = "\n".join(f"{i}. [{s.doc}] {s.title}" for i, s in enumerate(candidates))
    user = f"QUESTION: {query}\n\nMAP:\n{mapping}\n\nReturn the JSON array of relevant numbers."
    try:
        raw = _llm.complete_text(_SELECT_SYSTEM.format(k=k), user, max_tokens=60)
        nums = json.loads(raw[raw.find("["): raw.rfind("]") + 1])
        picked = [candidates[i] for i in nums if isinstance(i, int) and 0 <= i < len(candidates)]
        return picked[:k] or candidates[:k]
    except Exception:
        return candidates[:k]  # fall back to BM25 order


# --- Public retrieve ------------------------------------------------------

def retrieve(query: str, k: int | None = None, *, use_llm: bool | None = None) -> list[Section]:
    """Return up to k relevant policy sections (vectorless).

    Retrieval backend priority:
      1. PageIndex SDK (hosted tree-search) — when PAGEINDEX_API_KEY is set.
      2. Local PageIndex-style retriever — LLM reasoning over a header tree
         (online), i.e. BM25 shortlist + LLM node selection.
      3. BM25 lexical only — offline / deterministic.
    """
    k = k or config.RAG_TOP_K
    use_llm = config.USE_LLM_RETRIEVAL if use_llm is None else use_llm

    # 1) Hosted PageIndex SDK, if configured.
    from . import pageindex_rag  # local import avoids a cycle at module load
    if pageindex_rag.available():
        hits = pageindex_rag.retrieve(query, k)
        if hits:
            return hits

    # 2/3) Local vectorless retriever.
    shortlist = [s for s, _ in bm25_rank(query, max(k * 2, k + 2))]
    if not shortlist:
        return []
    if use_llm and not config.is_offline():
        return llm_select(query, shortlist, k)  # LLM reasoning-retrieval
    return shortlist[:k]


def format_context(sections: list[Section]) -> str:
    """Render retrieved sections as a grounded, citable context block."""
    if not sections:
        return "No relevant policy section found."
    blocks = []
    for s in sections:
        blocks.append(f"[source: {s.doc} → {s.title}]\n{s.text}")
    return "\n\n---\n\n".join(blocks)
