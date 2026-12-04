"""
Chat with a paper — answers grounded in that paper only.

The question is matched against the paper's passages (hybrid ranking over its
full text when available, otherwise the abstract). The model must answer from
those passages and quote them verbatim; every quote is checked by code, and an
answer with no verified quote is flagged rather than presented as fact.
"""

from __future__ import annotations
from datetime import datetime

from state import ResearchState
from services import store, fulltext as ft, embeddings as emb
from services.llm import llm_json_call
from agents.extraction import quote_in_text

CHAT_PROMPT = """You answer questions about ONE research paper using only the numbered passages given.

Return JSON:
{
  "answerable": <true if the passages answer the question>,
  "answer": "<2-5 sentences. If not answerable, say what the passages do and don't cover>",
  "quotes": [{"passage": <number>, "text": "<exact sentence or clause copied from that passage>"}]
}

Rules:
- Use only the passages. No outside knowledge, no guessing.
- Give 1-3 quotes that support the answer, copied character-for-character.
- Be precise about numbers, populations and conditions; say when the paper is uncertain."""

MAX_HISTORY = 20


async def ask(state: ResearchState, paper: dict, question: str) -> dict:
    passages = [{"page": 0, "label": "Abstract", "text": paper["abstract"]}]
    pages = store.load_fulltext(state["job_id"], paper["id"]) \
        if (paper.get("fulltext") or {}).get("status") == "available" else None
    unit = "section" if (paper.get("fulltext") or {}).get("sections") else "page"
    if pages:
        chunks = ft.chunks(pages)
        for c in await emb.rank(state["job_id"], paper["id"], chunks, question, k=5):
            passages.append({**c, "label": f"Full text, {unit} {c['page']}"})

    listing = "\n\n".join(f"[{i + 1}] ({p['label']}) {p['text']}" for i, p in enumerate(passages))
    result = await llm_json_call(
        system_prompt=CHAT_PROMPT, tier="smart", temperature=0.2,
        user_prompt=f"Paper: {paper['title']} ({paper['year']})\n\nQuestion: {question}\n\nPassages:\n{listing}",
    )

    quotes = []
    for q in result.get("quotes") or []:
        text = (q.get("text") or "").strip() if isinstance(q, dict) else ""
        if not text:
            continue
        try:
            src = passages[int(q.get("passage", 0)) - 1]
        except (ValueError, IndexError, TypeError):
            src = None
        if not src or not quote_in_text(text, src["text"]):          # wrong passage number?
            src = next((p for p in passages if quote_in_text(text, p["text"])), None)
        quotes.append({"text": text, "verified": src is not None,
                       "label": src["label"] if src else None,
                       "passage": {"page": src["page"], "text": src["text"]} if src and src["page"] else None})

    verified = [q for q in quotes if q["verified"]]
    entry = {
        "question": question,
        "answer": result.get("answer") or "",
        "answerable": bool(result.get("answerable")),
        "grounded": bool(verified),
        "quotes": quotes,
        "scope": "full text" if pages else "abstract only",
        "at": datetime.now().isoformat(timespec="seconds"),
    }
    paper.setdefault("chat", []).append(entry)
    paper["chat"] = paper["chat"][-MAX_HISTORY:]
    return entry
