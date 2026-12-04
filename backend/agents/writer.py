"""
Writer Agent — a verified literature-review section.

  outline (smart)  → 3–5 paragraphs, each with a purpose and its papers
  write   (smart)  → per paragraph, in parallel: sentences, each claim with
                      its citations AND the verbatim quote(s) behind it
  verify           → code: every citation exists, every quote is found verbatim
                      in the cited paper's abstract;
                      critic model: do the quotes actually entail the sentence?
  revise  (smart)  → one round for paragraphs with flagged sentences, then
                      verify again; whatever is still unsupported is removed
                      from the draft and listed, never silently kept.

References are never written by the model: citations.py builds them from the
paper records, so a reference cannot be fabricated.
"""

from __future__ import annotations
import copy
import uuid
import asyncio
from datetime import datetime
from typing import Optional

from state import ResearchState, add_trace
from services.llm import llm_json_call, LLMQuotaExhausted
from services import citations as cite
from agents.extraction import quote_in_text

OUTLINE_PROMPT = """You plan the literature-review section of an academic paper.
You get a research question, a synthesis of the evidence and one line per paper.

Return JSON:
{
  "title": "<section title, e.g. 'Literature review: …'>",
  "paragraphs": [
    {"heading": "<short heading>", "purpose": "<what this paragraph argues, one sentence>",
     "paper_ids": ["<ids of the papers this paragraph draws on>"]}
  ]
}

Rules:
- 3 to 5 paragraphs that build an argument: context and scope, the main lines of evidence,
  where studies disagree and why, then gaps and what research should do next.
- Use ONLY the paper ids given. Every paper should appear in at least one paragraph.
- Give each paragraph 2–6 papers."""

WRITE_PROMPT = """You write one paragraph of an academic literature review, sentence by sentence,
where every factual claim is backed by a verbatim quote from the cited papers' abstracts.

Return JSON:
{
  "sentences": [
    {"text": "<the sentence, WITHOUT any citation markers>",
     "kind": "claim" | "connective" | "own",
     "citations": ["<paper ids>"],
     "evidence": [{"paper_id": "<id>", "quote": "<exact sentence or clause copied from that paper's abstract>"}]}
  ]
}

Rules:
- 4 to 8 sentences. Formal, hedged academic register ("suggests", "reported", "was associated with").
- kind "claim": states something about findings, methods or populations. It MUST cite at least one
  paper and include at least one evidence quote for EACH cited paper.
- kind "connective": a transition or signposting sentence that asserts nothing about the literature
  ("Turning to neural mechanisms, …", "This raises the question of …"). No citations, no evidence.
- kind "own": ONLY when the paragraph purpose includes the author's own results: a sentence restating
  those results (no citations, no evidence). Never invent results the author did not give.
- A topic sentence saying what studies examined ("Several studies have examined X") is a CLAIM:
  cite those studies and quote the sentence from each abstract that shows they examined X.
- Never claim trends, consensus or volume ("increasingly", "most studies", "a growing body")
  unless the quotes show it.
- Quotes must be copied character-for-character from the abstract or full-text passages given for that paper:
  no paraphrase, no ellipses, no merging of sentences.
- Never state numbers, effects or populations that are not in your quotes.
- Do not generalise one study into "studies show"; attribute claims to the papers that make them.
- Use ONLY the paper ids given for this paragraph."""

VERIFY_PROMPT = """You are an adversarial fact-checker for an academic literature review.
For each numbered sentence you get the evidence quotes it relies on. Judge whether the quotes
ENTAIL the sentence. Be strict: you are protecting the author from citing papers for things they
do not say.

Return JSON:
{"judgements": [{"n": <number>, "verdict": "supported" | "partial" | "unsupported", "note": "<one short reason>"}]}

- supported: every part of the sentence follows from its quotes.
- partial: mostly follows, but overstates, generalises, adds a detail or shifts emphasis.
- unsupported: the quotes do not say this or contradict it.
- For a "connective" sentence: it is fine (answer "supported") if it only signposts, links ideas or
  names the topic that follows. Answer "unsupported" only if it asserts a finding, a trend,
  a consensus or a quantity about the literature without evidence."""

REVISE_PROMPT = WRITE_PROMPT + """

You are REVISING a paragraph after fact-checking. Keep sentences marked supported unchanged.
For each flagged sentence, either rewrite it so its quotes fully support it, or delete it.
Return the whole revised paragraph in the same JSON shape."""


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _set(state: ResearchState, stage: str, detail: str) -> None:
    state["draft"]["stage"] = stage
    add_trace(state, "writer", stage, detail, "info")


async def write_draft(state: ResearchState, style: str = "apa") -> dict:
    """Write and verify a literature-review section into state["draft"]."""
    papers = {p["id"]: p for p in state["papers"]}
    _attach_fulltext(state, papers)
    exts = {e["paper_id"]: e for e in state["extractions"] if e["paper_id"] in papers}
    draft = state["draft"] = {
        "status": "running", "stage": "planning", "style": style, "title": "",
        "paragraphs": [], "metrics": {}, "references": {}, "ieee_order": [],
        "error": None, "started_at": _now(), "finished_at": None,
    }
    try:
        _set(state, "planning", f"Outlining a review from {len(exts)} papers")
        outline = await _outline(state, papers, exts)
        draft["title"] = outline["title"]

        _set(state, "writing", f"Writing {len(outline['paragraphs'])} paragraphs")
        paras = await asyncio.gather(*(
            _write_paragraph(state, p, papers) for p in outline["paragraphs"]))

        _set(state, "verifying", "Checking every quote and every claim against its source")
        await asyncio.gather(*(_verify(state, para, papers) for para in paras))
        first = _tally(paras)
        # Snapshot of the unrevised draft, for before/after-critic evaluation.
        draft["first_pass"] = [{"heading": p["heading"], "sentences": [
            {k: s[k] for k in ("text", "kind", "citations", "evidence", "status", "note")} for s in p["sentences"]]}
            for p in copy.deepcopy(paras)]

        flagged = [p for p in paras if any(s["status"] in ("weak", "unsupported") for s in p["sentences"])]
        if flagged:
            _set(state, "revising", f"Revising {len(flagged)} paragraph(s) with flagged sentences")
            await asyncio.gather(*(_revise(state, para, papers) for para in flagged))

        for para in paras:
            for s in para["sentences"]:
                if s["status"] == "unsupported":
                    s["status"] = "removed"

        draft["paragraphs"] = paras
        _finish_references(draft, papers)
        final = _tally(paras)
        draft["metrics"] = {**final, "first_pass": first,
                            "revised_paragraphs": len(flagged)}
        draft["status"] = "done"
        draft["stage"] = "done"
        add_trace(state, "writer", "completed",
                  f"Draft ready: {final['verified']}/{final['claims']} claims verified, "
                  f"{final['weak']} weak, {final['removed']} removed "
                  f"(first pass: {first['verified']} verified, {first['unsupported']} unsupported)",
                  "completed")
    except LLMQuotaExhausted as e:
        draft.update(status="failed", error=f"LLM quota exhausted: {e}")
    except Exception as e:
        draft.update(status="failed", error=f"{type(e).__name__}: {e}")
        add_trace(state, "writer", "failed", draft["error"], "failed")
    draft["finished_at"] = _now()
    return draft


# ──────────────────────────────────────────────
# Steps
# ──────────────────────────────────────────────

async def _outline(state, papers, exts) -> dict:
    syn = state.get("synthesis") or {}
    claims = "\n".join(
        f"- [{c['category']}] {c['claim']} ({', '.join(c['supporting_paper_ids'])})"
        for c in (syn.get("consensus_findings") or []) + (syn.get("controversies") or []))
    lines = "\n".join(
        f"- {pid}: {papers[pid]['title'][:90]} ({papers[pid]['year']}) · {e['study_type']}, "
        f"N={e['sample_size'] or '?'} · result={e['outcome_direction']} · {e.get('key_finding', '')}"
        for pid, e in exts.items())
    result = await llm_json_call(
        system_prompt=OUTLINE_PROMPT, tier="smart", temperature=0.3,
        user_prompt=(f"Research question: {state['query']}\n\nSynthesis: {syn.get('summary', '')}\n"
                     f"{claims}\n\nPapers:\n{lines}"),
    )
    paras = []
    for p in result.get("paragraphs") or []:
        ids = [i for i in (p.get("paper_ids") or []) if i in exts]
        if ids and p.get("heading"):
            paras.append({"heading": p["heading"], "purpose": p.get("purpose", ""), "paper_ids": ids})
    if not paras:
        raise ValueError("The outline used none of the papers in this research")
    return {"title": result.get("title") or f"Literature review: {state['query']}",
            "paragraphs": paras[:5]}


def _attach_fulltext(state, papers) -> None:
    """Give papers with stored full text their passages (copies; not saved)."""
    from services import store, fulltext as ft
    for pid, p in list(papers.items()):
        if (p.get("fulltext") or {}).get("status") == "available":
            pages = store.load_fulltext(state["job_id"], pid)
            if pages:
                papers[pid] = {**p, "_chunks": ft.chunks(pages), "_text": "\n".join(pages)}


async def _paper_block(state, papers, ids, focus: str = "") -> str:
    """Each paper's abstract, plus its most relevant full-text passages when it has them."""
    from services import embeddings as emb
    blocks = []
    for pid in ids:
        p = papers[pid]
        block = f"[{pid}] {p['title']} ({p['year']})\nAbstract: {p['abstract']}"
        for c in await emb.rank(state["job_id"], pid, p.get("_chunks") or [], focus, k=3):
            block += f"\nFull text, page {c['page']}: {c['text']}"
        blocks.append(block)
    return "\n\n".join(blocks)


async def _write_paragraph(state, plan, papers) -> dict:
    result = await llm_json_call(
        system_prompt=WRITE_PROMPT, tier="smart", temperature=0.4,
        user_prompt=(f"Research question: {state['query']}\n"
                     f"Paragraph heading: {plan['heading']}\nPurpose: {plan['purpose']}\n\n"
                     f"Papers for this paragraph:\n{await _paper_block(state, papers, plan['paper_ids'], state['query'] + ' ' + plan['heading'] + ' ' + plan['purpose'])}"),
    )
    return {"id": uuid.uuid4().hex[:8], "heading": plan["heading"], "purpose": plan["purpose"],
            "paper_ids": plan["paper_ids"], "sentences": _clean_sentences(result)}


def _clean_sentences(result) -> list[dict]:
    out = []
    for s in result.get("sentences") or []:
        text = (s.get("text") or "").strip()
        if not text:
            continue
        kind = s.get("kind") if s.get("kind") in ("connective", "own") else "claim"
        cited = [c for c in (s.get("citations") or []) if isinstance(c, str)]
        evidence = [{"paper_id": e.get("paper_id"), "quote": (e.get("quote") or "").strip()}
                    for e in (s.get("evidence") or []) if isinstance(e, dict)]
        out.append({"id": uuid.uuid4().hex[:8], "text": text, "kind": kind,
                    "citations": cited, "evidence": evidence,
                    "status": "pending", "note": "", "revised": False})
    return out


async def _verify(state, para, papers) -> None:
    """Deterministic checks, then one critic-model call for the whole paragraph."""
    to_judge = []
    for s in para["sentences"]:
        s["status"], s["note"] = "pending", ""
        bad_ids = [c for c in s["citations"] if c not in papers]
        s["citations"] = [c for c in s["citations"] if c in papers]
        for e in s["evidence"]:
            paper = papers.get(e["paper_id"])
            in_abstract = bool(paper) and quote_in_text(e["quote"], paper["abstract"])
            in_full = bool(paper) and not in_abstract and quote_in_text(e["quote"], paper.get("_text", ""))
            e["verified"] = in_abstract or in_full
            if in_full:                     # remember the passage so the UI can show it
                from services.fulltext import passage_with
                e["passage"] = passage_with(e["quote"], paper["_chunks"])
        verified_ids = {e["paper_id"] for e in s["evidence"] if e["verified"]}

        if s["kind"] == "own" and not s["citations"]:
            s["status"] = "own"                    # the author's own results: nothing to check against
            continue
        if s["kind"] == "connective" and not s["citations"]:
            to_judge.append(s)                     # the critic checks it asserts nothing
            continue
        if bad_ids:
            s["status"], s["note"] = "unsupported", f"Cites paper(s) not in this research: {', '.join(bad_ids)}"
        elif not s["citations"] or not verified_ids:
            s["status"], s["note"] = "unsupported", "No evidence quote was found verbatim in a cited abstract"
        else:
            missing = [c for c in s["citations"] if c not in verified_ids]
            if missing:
                s["status"], s["note"] = "weak", f"No verified quote from {', '.join(missing)}"
            to_judge.append(s)

    if not to_judge:
        return
    listing = []
    for n, s in enumerate(to_judge, 1):
        quotes = [f'  - [{e["paper_id"]}] "{e["quote"]}"' for e in s["evidence"] if e.get("verified")]
        listing.append(f"{n}. ({s['kind']}) {s['text']}\n" + ("\n".join(quotes) or "  (no evidence)"))
    try:
        result = await llm_json_call(system_prompt=VERIFY_PROMPT, tier="smart", temperature=0.1,
                                     user_prompt="\n\n".join(listing))
        verdicts = {int(j.get("n", 0)): j for j in result.get("judgements") or [] if isinstance(j, dict)}
    except LLMQuotaExhausted:
        raise
    except Exception as e:
        add_trace(state, "writer", "verify_error", f"Critic unavailable for '{para['heading']}': {e}", "failed")
        verdicts = {}

    for n, s in enumerate(to_judge, 1):
        j = verdicts.get(n)
        verdict = (j or {}).get("verdict")
        note = (j or {}).get("note", "")
        if s["kind"] == "connective":
            s["status"] = "unsupported" if verdict == "unsupported" else "connective"
            s["note"] = note if verdict == "unsupported" else ""
        elif verdict == "unsupported":
            s["status"], s["note"] = "unsupported", note
        elif verdict == "partial" or s["status"] == "weak":
            s["status"], s["note"] = "weak", s["note"] or note
        elif verdict == "supported":
            s["status"] = "verified"
        else:
            s["status"], s["note"] = "weak", "Not checked by the critic model"


async def _revise(state, para, papers) -> None:
    listing = "\n".join(
        f"- [{s['status'].upper()}] {s['text']}" + (f"  (problem: {s['note']})" if s["note"] else "")
        for s in para["sentences"])
    try:
        result = await llm_json_call(
            system_prompt=REVISE_PROMPT, tier="smart", temperature=0.3,
            user_prompt=(f"Research question: {state['query']}\nParagraph heading: {para['heading']}\n\n"
                         f"Current paragraph with fact-check results:\n{listing}\n\n"
                         f"Papers for this paragraph:\n{await _paper_block(state, papers, para['paper_ids'], state['query'] + ' ' + para['heading'] + ' ' + para['purpose'])}"),
        )
    except LLMQuotaExhausted:
        raise
    except Exception as e:
        add_trace(state, "writer", "revise_error", f"Revision failed for '{para['heading']}': {e}", "failed")
        return
    before = {s["text"] for s in para["sentences"]}
    new = _clean_sentences(result)
    for s in new:
        s["revised"] = s["text"] not in before
    para["sentences"] = new
    await _verify(state, para, papers)


def _tally(paras) -> dict:
    sents = [s for p in paras for s in p["sentences"]]
    claims = [s for s in sents if s["kind"] == "claim"]
    count = lambda st: sum(1 for s in sents if s["status"] == st)
    cited = {c for s in sents if s["status"] in ("verified", "weak") for c in s["citations"]}
    return {"sentences": len(sents), "claims": len(claims), "verified": count("verified"),
            "weak": count("weak"), "unsupported": count("unsupported"), "removed": count("removed"),
            "papers_cited": len(cited)}


def _finish_references(draft, papers) -> None:
    """Number papers in order of first citation (IEEE) and format both styles."""
    order = []
    for para in draft["paragraphs"]:
        for s in para["sentences"]:
            if s["status"] in ("verified", "weak"):
                for c in s["citations"]:
                    if c not in order:
                        order.append(c)
    draft["ieee_order"] = order
    cite.mark_year_suffixes([papers[c] for c in order])
    # Ready-made in-text markers so the UI and every export format agree.
    from services.draft_export import _intext
    for para in draft["paragraphs"]:
        for s in para["sentences"]:
            s["cite"] = {"apa": _intext(s, "apa", papers, order), "ieee": _intext(s, "ieee", papers, order)}
    cited = [papers[c] for c in order]
    draft["references"] = {
        "apa": [cite.apa_reference(p) for p in sorted(cited, key=cite.apa_sort_key)],
        "ieee": [cite.ieee_reference(p, i + 1) for i, p in enumerate(cited)],
    }
