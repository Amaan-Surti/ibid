"""
Extraction Agent
Extracts structured data from each paper's abstract, one at a time.
Uses strict JSON schema enforcement via the LLM, then deterministically
verifies that each source_quote really appears in the abstract.
"""

from __future__ import annotations
import re
import asyncio
from typing import Optional
from state import ResearchState, ExtractionRecord, PaperRecord, CritiqueRecord, add_trace
from services.llm import llm_json_call, LLMQuotaExhausted
from agents.feedback import format_feedback, feedback_for


SYSTEM_PROMPT = """You are a research data extraction specialist for any academic field.
Given a research question and one paper's title and abstract, extract structured
information about that paper's study.

You MUST return a JSON object with this EXACT schema:
{
  "study_type": "RCT" | "cohort" | "case_control" | "cross_sectional" | "in_vitro" | "animal_model" |
                "meta_analysis" | "systematic_review" | "review" | "case_study" | "experiment" |
                "survey" | "qualitative" | "simulation" | "benchmark" | "theoretical" | "other",
  "sample_size": <integer: participants, samples, items or dataset size — or null if not stated>,
  "population": "<who or what was studied: participants, setting, dataset, system — or null>",
  "intervention": "<what was tested, proposed or studied: treatment, method, model, policy, programme — or null>",
  "dose": "<dose, setting or key parameters if relevant, or null>",
  "outcome_measured": "<primary outcome, metric or research focus>",
  "outcome_direction": "positive" | "negative" | "null" | "mixed" | "not_reported",
  "effect_size": "<effect size, metric value or improvement if reported, or null>",
  "key_finding": "<the paper's main result in one plain sentence; say 'No result reported' if none>",
  "limitations": "<limitations the abstract states, or null>",
  "confidence": <float 0.0-1.0 representing your confidence in this extraction>,
  "source_quotes": ["<exact quote supporting the key finding>", "<optional second exact quote>"]
}

Rules:
- Be precise. If information is not in the abstract, use null. Never infer beyond the abstract.
- outcome_direction is judged RELATIVE TO THE RESEARCH QUESTION: "positive" = the paper's
  main result supports it (the intervention/factor helps, improves or outperforms); "negative" =
  it points the other way (harmful, worse, decreases); "null" = no significant effect or
  difference; "mixed" = both directions reported; "not_reported" = the abstract states no result
  (protocols, narrative reviews, method or position papers) or only describes associations that
  don't answer the question.
- source_quotes: one or two EXACT substrings copied character-for-character from the abstract
  (each one sentence or clause; never paraphrase, merge sentences, or add ellipses). Use two
  quotes when the direction is "mixed" (one for each side) or when the finding needs both.
- confidence reflects how clearly the abstract states the information (1.0 = very explicit, 0.3 = inferred)."""

# Added to the prompt when a long-context model reads a paper's whole full text.
DEEP_ADDENDUM = """

You are reading the paper's FULL TEXT, not just its abstract. Use the methods, results
and discussion sections. Also return:
  "methods_summary": "<2-3 sentences: design, participants/data, procedure, analysis>",
  "key_results": [{"result": "<one result in plain words, with numbers if given>", "quote": "<exact sentence from the paper>"}],
  "stated_limitations": [{"limitation": "<a limitation the authors state>", "quote": "<exact sentence from the paper>"}]
Give 2-5 key_results and up to 4 stated_limitations. Every quote must be copied
character-for-character from the text provided."""

STUDY_TYPES = {"RCT", "cohort", "case_control", "cross_sectional", "in_vitro", "animal_model",
               "meta_analysis", "systematic_review", "review", "case_study", "experiment",
               "survey", "qualitative", "simulation", "benchmark", "theoretical", "other"}
DIRECTIONS = {"positive", "negative", "null", "mixed", "not_reported"}


async def extraction_agent(
    state: ResearchState,
    feedback: Optional[list[CritiqueRecord]] = None,
) -> ResearchState:
    """
    Extraction Agent: processes each paper individually to extract
    structured ExtractionRecords.

    First attempt: extract every paper. Retry: re-extract only the papers the
    critic flagged (with the critique in the prompt) and keep the rest, so a
    retry costs a few LLM calls instead of the whole stage again.
    """
    state["status"] = "extracting"

    # Relevance can't be fixed by re-extracting: drop papers flagged irrelevant
    from services.library import user_chosen
    irrelevant = {f["target_record_id"] for f in (feedback or [])
                  if f["issue_type"] == "irrelevant_paper"} - user_chosen(state)
    if feedback:                    # the researcher's own papers are never re-litigated
        feedback = [f for f in feedback if not (f["issue_type"] == "irrelevant_paper"
                                                and f["target_record_id"] in user_chosen(state))]
    if irrelevant:
        from services import library
        for pid in irrelevant:
            entry = library.by_paper(state, pid)
            if entry:
                library.exclude(state, entry, "eligibility", "Off-topic (critic review)")
        state["papers"] = [p for p in state["papers"] if p["id"] not in irrelevant]
        state["extractions"] = [e for e in state["extractions"] if e["paper_id"] not in irrelevant]
        feedback = [f for f in feedback if f["target_record_id"] not in irrelevant]
        add_trace(state, "extraction", "applied_feedback",
                  f"Dropped {len(irrelevant)} paper(s) the critic found off-topic: "
                  f"{sorted(irrelevant)}", "info")

    previous = {e["paper_id"]: e for e in state["extractions"]}

    flagged = {f["target_record_id"] for f in (feedback or [])} & set(previous)
    if irrelevant and not flagged:
        add_trace(state, "extraction", "completed",
                  f"Kept {len(state['extractions'])} extractions after removing "
                  "off-topic papers", "completed")
        return state
    if feedback and flagged:
        targets = [p for p in state["papers"] if p["id"] in flagged]
        add_trace(state, "extraction", "started",
                  f"Re-extracting {len(targets)} paper(s) flagged by critic: "
                  f"{sorted(flagged)}", "started")
    else:
        targets = list(state["papers"])
        add_trace(state, "extraction", "started",
                  f"Extracting data from {len(targets)} papers", "started")

    total = len(targets)

    async def run_one(i: int, paper: PaperRecord) -> Optional[ExtractionRecord]:
        if paper["abstract"] == "No abstract available.":
            add_trace(state, "extraction", "skipped",
                      f"Paper {paper['id']} has no abstract, skipping", "info")
            return None
        try:
            ext = await _extract(state["query"], paper, previous.get(paper["id"]),
                                 feedback_for(feedback, paper["id"]))
            add_trace(state, "extraction", "paper_extracted",
                      f"[{i}/{total}] Paper {paper['id']}: {ext['study_type']}, "
                      f"direction={ext['outcome_direction']}, "
                      f"confidence={ext['confidence']:.2f}, "
                      f"quote {'verified' if ext['quote_verified'] else 'NOT FOUND in abstract'}",
                      "info" if ext["quote_verified"] else "failed")
            return ext
        except LLMQuotaExhausted:
            raise
        except Exception as e:
            add_trace(state, "extraction", "extraction_error",
                      f"Failed to extract from paper {paper['id']}: {e}", "failed")
            return None

    # Launched together; the LLM rate limiter decides the actual pace.
    results = await asyncio.gather(*(run_one(i + 1, p) for i, p in enumerate(targets)))

    updated = {r["paper_id"]: r for r in results if r}
    merged: list[ExtractionRecord] = []
    for paper in state["papers"]:              # keep paper order
        rec = updated.get(paper["id"]) or previous.get(paper["id"])
        if rec:
            merged.append(rec)
    state["extractions"] = merged

    unverified = sum(1 for e in merged if not e["quote_verified"])
    add_trace(state, "extraction", "completed",
              f"Extracted data from {len(merged)} papers "
              f"({unverified} with unverified quotes)", "completed")

    return state


async def extract_new(state: ResearchState, papers: list[PaperRecord]) -> int:
    """Extract papers added after the pipeline ran (extra searches, manual
    additions, overrides). Quotes are verified by code as usual; the critic
    runs again only when the researcher refreshes the synthesis."""
    async def one(paper):
        if len(paper.get("abstract") or "") < 100:
            return None
        try:
            return await _extract(state["query"], paper, None, [])
        except LLMQuotaExhausted:
            raise
        except Exception as e:
            add_trace(state, "extraction", "extraction_error", f"Failed to extract {paper['id']}: {e}", "failed")
            return None

    results = [r for r in await asyncio.gather(*(one(p) for p in papers)) if r]
    have = {e["paper_id"] for e in state["extractions"]}
    state["extractions"] += [r for r in results if r["paper_id"] not in have]
    add_trace(state, "extraction", "completed",
              f"Extracted {len(results)} new paper(s) "
              f"({sum(1 for r in results if not r['quote_verified'])} with unverified quotes)", "completed")
    return len(results)


async def _extract(
    question: str,
    paper: PaperRecord,
    previous: Optional[ExtractionRecord],
    critiques: list[CritiqueRecord],
    passages: Optional[list[dict]] = None,
    fulltext: str = "",
    tier: str = "fast",
    deep: bool = False,
) -> ExtractionRecord:
    """Extract one paper. With `passages` (ranked full-text excerpts), quotes
    may come from them and are verified against abstract + full text."""
    prompt = (
        f"Research question: {question}\n\n"
        f"Paper ID: {paper['id']}\n"
        f"Title: {paper['title']}\n\n"
        f"Abstract:\n{paper['abstract']}"
    )
    if passages:
        prompt += (
            "\n\nPassages from the paper's FULL TEXT (most relevant first). Prefer these for "
            "methods, sample size, effect sizes and limitations; quotes may be copied from the "
            "abstract or from these passages:\n"
            + "\n\n".join(f"[page {p['page']}] {p['text']}" for p in passages)
        )
    if previous and critiques:
        prompt += (
            "\n\nYour previous extraction for this paper was rejected by a reviewer.\n"
            f"Previous extraction: {_brief(previous)}\n"
            f"Reviewer issues:\n{format_feedback(critiques)}\n"
            "Fix these issues in your new extraction."
        )

    result = await llm_json_call(system_prompt=SYSTEM_PROMPT + (DEEP_ADDENDUM if deep else ""),
                                 user_prompt=prompt, tier=tier)

    study_type = result.get("study_type")
    direction = result.get("outcome_direction")
    quotes = result.get("source_quotes")
    if isinstance(quotes, str):
        quotes = [quotes]
    if not quotes and result.get("source_quote"):          # older single-quote shape
        quotes = [result["source_quote"]]
    quotes = [q.strip() for q in (quotes or []) if isinstance(q, str) and q.strip()][:2]

    record = ExtractionRecord(
        paper_id=paper["id"],
        study_type=study_type if study_type in STUDY_TYPES else "other",
        sample_size=_as_int(result.get("sample_size")),
        population=result.get("population"),
        intervention=result.get("intervention"),
        dose=result.get("dose"),
        outcome_measured=result.get("outcome_measured") or "Not specified",
        outcome_direction=direction if direction in DIRECTIONS else "not_reported",
        effect_size=result.get("effect_size"),
        key_finding=result.get("key_finding") or "No result reported",
        limitations=result.get("limitations"),
        confidence=_clamp(result.get("confidence", 0.5)),
        source_quote=quotes[0] if quotes else "",
        source_quotes=quotes,
        quote_verified=bool(quotes) and all(
            quote_in_text(q, paper["abstract"] + "\n" + fulltext) for q in quotes),
        custom=dict(previous["custom"]) if previous and previous.get("custom") else {},
        evidence_scope="full_text" if passages else "abstract",
    )
    if deep:
        source = paper["abstract"] + "\n" + fulltext

        def checked(items, key):
            out = []
            for it in items if isinstance(items, list) else []:
                if isinstance(it, dict) and it.get(key):
                    q = str(it.get("quote") or "").strip()
                    out.append({"text": str(it[key]), "quote": q, "verified": quote_in_text(q, source)})
            return out

        record["deep"] = {
            "methods_summary": result.get("methods_summary") or None,
            "key_results": checked(result.get("key_results"), "result")[:5],
            "stated_limitations": checked(result.get("stated_limitations"), "limitation")[:4],
        }
    return record


# ──────────────────────────────────────────────
# Deterministic verification
# ──────────────────────────────────────────────

_WS = re.compile(r"\s+")
_QUOTES = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'",
                         "–": "-", "—": "-", " ": " "})


def _normalise(text: str) -> str:
    return _WS.sub(" ", text.translate(_QUOTES)).strip().lower()


def quote_in_text(quote: str, text: str) -> bool:
    """True if the quote occurs in the text, ignoring whitespace, case and
    typographic quote/dash differences. Short quotes don't count as evidence."""
    q = _normalise(quote).strip(" .\"'")
    return len(q) >= 15 and q in _normalise(text)


def _as_int(value) -> Optional[int]:
    try:
        return int(str(value).replace(",", "")) if value is not None else None
    except ValueError:
        return None


def _clamp(value) -> float:
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return 0.5


def _brief(ext: ExtractionRecord) -> str:
    return (f"type={ext['study_type']}, N={ext['sample_size']}, "
            f"outcome={ext['outcome_measured']}, direction={ext['outcome_direction']}, "
            f"finding={ext.get('key_finding')}, quotes={ext.get('source_quotes') or [ext['source_quote']]}")
