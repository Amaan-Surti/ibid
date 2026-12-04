"""
Column Agent — user-defined extraction columns (Elicit-style).

The user adds a column ("Dataset used", "Country", "Main limitation") with an
optional instruction; every paper gets a short value plus the verbatim
sentence that supports it. The quote goes through the same deterministic
check as the core extraction, so a column cell is only marked verified if
its evidence really is in the abstract.
"""

from __future__ import annotations
import re
import uuid
import asyncio

from state import ResearchState, CellRecord, ColumnRecord, add_trace
from services.llm import llm_json_call, LLMQuotaExhausted
from agents.extraction import quote_in_text

SYSTEM_PROMPT = """You extract one specific piece of information from a research paper's abstract.

Return a JSON object:
{
  "value": "<a short answer (max ~15 words), or null if the abstract does not say>",
  "quote": "<the exact sentence or clause from the abstract that supports the value, copied character-for-character, or null>",
  "confidence": <float 0.0-1.0>
}

Rules:
- Use ONLY the abstract. If it doesn't state the answer, return null for value and quote.
- The quote must be an exact substring of the abstract; never paraphrase or add ellipses."""


def make_column(name: str, instruction: str = "") -> ColumnRecord:
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:24] or "column"
    return ColumnRecord(id=f"{slug}_{uuid.uuid4().hex[:4]}", name=name.strip(),
                        instruction=instruction.strip())


async def fill_column(state: ResearchState, column: ColumnRecord) -> dict[str, CellRecord]:
    """Fill one column for every extracted paper (in parallel, rate-limited)."""
    papers = {p["id"]: p for p in state["papers"]}
    ask = column["instruction"] or f"What does this paper report for: {column['name']}?"

    async def one(ext: dict) -> tuple[str, CellRecord]:
        paper = papers.get(ext["paper_id"])
        if not paper:
            return ext["paper_id"], _empty()
        try:
            result = await llm_json_call(
                system_prompt=SYSTEM_PROMPT,
                user_prompt=(
                    f"Research question: {state['query']}\n"
                    f"Column: {column['name']}\n"
                    f"What to extract: {ask}\n\n"
                    f"Title: {paper['title']}\n\nAbstract:\n{paper['abstract']}"
                ),
            )
        except LLMQuotaExhausted:
            raise
        except Exception as e:
            add_trace(state, "columns", "cell_error",
                      f"{column['name']} · {ext['paper_id']}: {e}", "failed")
            return ext["paper_id"], _empty()

        value = result.get("value")
        value = str(value).strip() if value not in (None, "", "null") else None
        quote = result.get("quote")
        quote = str(quote).strip() if quote not in (None, "", "null") else None
        try:
            confidence = max(0.0, min(1.0, float(result.get("confidence", 0.5))))
        except (TypeError, ValueError):
            confidence = 0.5
        return ext["paper_id"], CellRecord(
            value=value,
            quote=quote,
            quote_verified=bool(quote) and quote_in_text(quote, paper["abstract"]),
            confidence=confidence,
        )

    add_trace(state, "columns", "started",
              f"Filling column '{column['name']}' for {len(state['extractions'])} papers", "started")
    cells = dict(await asyncio.gather(*(one(e) for e in state["extractions"])))
    for ext in state["extractions"]:
        ext.setdefault("custom", {})[column["id"]] = cells.get(ext["paper_id"], _empty())

    answered = sum(1 for c in cells.values() if c["value"])
    verified = sum(1 for c in cells.values() if c["value"] and c["quote_verified"])
    add_trace(state, "columns", "completed",
              f"'{column['name']}': {answered}/{len(cells)} papers answered, "
              f"{verified} with a verified quote", "completed")
    return cells


def _empty() -> CellRecord:
    return CellRecord(value=None, quote=None, quote_verified=False, confidence=0.0)
