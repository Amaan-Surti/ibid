"""
Embeddings and hybrid passage ranking.

Embeddings come from OpenRouter's embeddings endpoint (default
openai/text-embedding-3-small, ~$0.0003 to embed a whole paper), so there is no
local PyTorch/model install. Passage vectors are cached in SQLite per
(job, paper, model), so a paper is embedded once.

Ranking is hybrid: lexical (BM25-style, services/fulltext.rank) and semantic
(cosine) rankings are merged with reciprocal rank fusion. If embeddings are
unavailable, ranking falls back to lexical alone.
"""

from __future__ import annotations
import os
import math
import json
from array import array
from typing import Optional

import httpx

from state import current_state
from services import store

EMBED_MODEL = os.getenv("EMBED_MODEL", "openai/text-embedding-3-small")
_KEY = os.getenv("OPENROUTER_API_KEY", "")
_URL = "https://openrouter.ai/api/v1/embeddings"


async def embed(texts: list[str]) -> list[list[float]]:
    """Embed texts in batches; records cost on the current job."""
    if not _KEY:
        raise RuntimeError("Embeddings need OPENROUTER_API_KEY")
    out: list[list[float]] = []
    async with httpx.AsyncClient(timeout=httpx.Timeout(60, connect=10)) as client:
        for i in range(0, len(texts), 64):
            batch = [t[:8000] for t in texts[i:i + 64]]
            resp = await client.post(_URL, headers={"Authorization": f"Bearer {_KEY}"},
                                     json={"model": EMBED_MODEL, "input": batch})
            data = resp.json()
            if resp.status_code != 200 or "data" not in data:
                raise RuntimeError(f"Embeddings failed: {str(data.get('error', data))[:200]}")
            out += [d["embedding"] for d in sorted(data["data"], key=lambda d: d["index"])]
            state = current_state()
            if state is not None:
                m = state["metrics"]
                m["cost_usd"] = round(m["cost_usd"] + float((data.get("usage") or {}).get("cost") or 0), 6)
                m["tokens_in"] += int((data.get("usage") or {}).get("prompt_tokens") or 0)
    return out


def _cos(a, b) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


async def passage_vectors(job_id: str, paper_id: str, chunks: list[dict]) -> Optional[list[list[float]]]:
    cached = store.load_vectors(job_id, paper_id, EMBED_MODEL)
    if cached is not None and len(cached) == len(chunks):
        return cached
    try:
        vecs = await embed([c["text"] for c in chunks])
    except Exception:
        return None
    store.save_vectors(job_id, paper_id, EMBED_MODEL, vecs)
    return vecs


async def rank(job_id: str, paper_id: str, chunks: list[dict], query: str, k: int = 6) -> list[dict]:
    """Hybrid ranking (lexical + semantic, reciprocal rank fusion)."""
    from services.fulltext import rank as lexical_rank
    if not chunks:
        return []
    lexical = lexical_rank(chunks, query, k=len(chunks))
    vecs = await passage_vectors(job_id, paper_id, chunks)
    if vecs is None:
        return lexical[:k]
    try:
        qvec = (await embed([query]))[0]
    except Exception:
        return lexical[:k]
    semantic = sorted(range(len(chunks)), key=lambda i: -_cos(qvec, vecs[i]))
    score: dict[int, float] = {}
    for r, i in enumerate(semantic):
        score[i] = score.get(i, 0) + 1 / (60 + r)
    index = {id(c): i for i, c in enumerate(chunks)}
    for r, c in enumerate(lexical):
        i = index[id(c)]
        score[i] = score.get(i, 0) + 1 / (60 + r)
    best = sorted(score, key=lambda i: -score[i])[:k]
    return [chunks[i] for i in best]


def pack(vecs: list[list[float]]) -> bytes:
    flat = array("f", [x for v in vecs for x in v])
    return json.dumps({"n": len(vecs), "d": len(vecs[0]) if vecs else 0}).encode() + b"\n" + flat.tobytes()


def unpack(blob: bytes) -> list[list[float]]:
    head, _, body = blob.partition(b"\n")
    meta = json.loads(head)
    flat = array("f")
    flat.frombytes(body)
    d = meta["d"]
    return [list(flat[i * d:(i + 1) * d]) for i in range(meta["n"])]
