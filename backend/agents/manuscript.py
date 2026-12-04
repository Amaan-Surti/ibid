"""
Manuscript agent: help the researcher write their own paper in Ibid.

  check   → any sentences the author wrote or edited, with the papers they
            cite: the critic model picks the exact supporting quotes, code
            confirms each quote is in the cited paper, and each sentence gets
            verified | weak | unsupported | needs_citation | own (the author's
            own methods/results, which no paper can verify).
  draft   → a section (introduction, literature review, discussion) written
            from the library with the writer pipeline: every claim cited and
            quote-checked, unsupported sentences removed and listed.
  polish  → rewrite the author's text for clarity and academic register
            without adding facts; code rejects a rewrite that changes any
            number or drops a citation.

Methods and Results are never generated: they describe the author's own work.
"""

from __future__ import annotations
import re
import uuid
import asyncio

from state import ResearchState, add_trace
from services.llm import llm_json_call, LLMQuotaExhausted
from agents.extraction import quote_in_text
from agents import writer

SECTIONS = {
    "introduction": {"label": "Introduction", "paragraphs": "2 to 3",
                     "plan": "background and why the topic matters, what is known, the gap this paper addresses"},
    "literature_review": {"label": "Literature review", "paragraphs": "3 to 5",
                          "plan": "context and scope, the main lines of evidence, where studies disagree and why, gaps"},
    "discussion": {"label": "Discussion", "paragraphs": "2 to 4",
                   "plan": "how the author's results compare with prior studies (agreement, disagreement, possible reasons), "
                           "limitations relative to the literature, implications"},
}

CHECK_PROMPT = """You are an adversarial fact-checker for a researcher's own manuscript.
For each numbered sentence you get the papers it cites (abstracts and, where available,
full-text passages). For each sentence:

- kind: "claim" (asserts something about prior research, findings, methods or populations),
        "connective" (signposting that asserts nothing), or
        "own" (describes the author's OWN study, methods or results; cannot be checked against papers).
- verdict for claims: "supported" (every part follows from the cited papers), "partial"
  (overstates, generalises or adds detail), "unsupported" (the cited papers don't say this),
  or "needs_citation" (a claim about the literature that cites nothing).
- evidence: for supported/partial claims, one or more quotes copied CHARACTER-FOR-CHARACTER
  from the cited papers' text, at least one per cited paper that supports it.
- note: one short reason when not supported.

Return JSON:
{"results": [{"n": 1, "kind": "claim", "verdict": "supported", "evidence": [{"paper_id": "Smith2020", "quote": "..."}], "note": ""}]}"""

POLISH_PROMPT = """You are an academic copy editor. Rewrite the author's text for clarity, concision
and formal academic register. Rules:
- Keep every fact, number, unit, statistic and hedge exactly as given. Add no new facts or claims.
- Keep every citation marker like [@Smith2020] exactly as written, attached to the same claim.
- Keep the author's meaning and their own voice; do not add filler.
Return JSON: {"text": "<the rewritten text>", "changes": "<one sentence on what you changed>"}"""


def _papers(state: ResearchState) -> dict:
    papers = {p["id"]: p for p in state["papers"]}
    writer._attach_fulltext(state, papers)
    return papers


async def check(state: ResearchState, sentences: list[dict]) -> list[dict]:
    """sentences: [{id, text, citations}] → [{id, status, kind, note, evidence}]."""
    papers = _papers(state)
    results: list[dict] = []
    # Batch sentences that share papers into calls of up to 12 sentences.
    batches = [sentences[i:i + 12] for i in range(0, len(sentences), 12)]

    async def run(batch):
        ids = sorted({c for s in batch for c in s.get("citations") or [] if c in papers})
        focus = " ".join(s["text"] for s in batch)[:600]
        block = await writer._paper_block(state, papers, ids, focus) if ids else "(no papers cited)"
        listing = "\n".join(f"{n}. {s['text']}  [cites: {', '.join(s.get('citations') or []) or 'nothing'}]"
                            for n, s in enumerate(batch, 1))
        try:
            out = await llm_json_call(system_prompt=CHECK_PROMPT, tier="smart", temperature=0.1,
                                      user_prompt=f"Research question: {state['query']}\n\nSentences:\n{listing}\n\nCited papers:\n{block}")
            verdicts = {int(r.get("n", 0)): r for r in out.get("results") or [] if isinstance(r, dict)}
        except LLMQuotaExhausted:
            raise
        except Exception as e:
            add_trace(state, "manuscript", "check_error", str(e), "failed")
            verdicts = {}
        return [_judge(s, verdicts.get(n), papers) for n, s in enumerate(batch, 1)]

    for chunk in await asyncio.gather(*(run(b) for b in batches)):
        results += chunk
    ok = sum(1 for r in results if r["status"] == "verified")
    add_trace(state, "manuscript", "checked", f"Checked {len(results)} sentence(s): {ok} verified", "completed")
    return results


def _judge(s: dict, v: dict | None, papers: dict) -> dict:
    cited = [c for c in s.get("citations") or [] if c in papers]
    unknown = [c for c in s.get("citations") or [] if c not in papers]
    out = {"id": s.get("id"), "kind": "claim", "status": "unsupported", "note": "", "evidence": []}
    if v is None:
        out.update(status="weak", note="The checker could not judge this sentence; try again")
        return out
    kind = v.get("kind") if v.get("kind") in ("claim", "connective", "own") else "claim"
    out["kind"] = kind
    if kind in ("connective", "own"):
        out["status"] = kind
        return out
    for e in v.get("evidence") or []:
        if not isinstance(e, dict):
            continue
        pid, quote = e.get("paper_id"), (e.get("quote") or "").strip()
        p = papers.get(pid)
        ok = bool(p) and pid in cited and (quote_in_text(quote, p["abstract"]) or quote_in_text(quote, p.get("_text", "")))
        out["evidence"].append({"paper_id": pid, "quote": quote, "verified": ok})
    verified_ids = {e["paper_id"] for e in out["evidence"] if e["verified"]}
    verdict = v.get("verdict")
    if unknown:
        out.update(status="unsupported", note=f"Cites papers not in this project: {', '.join(unknown)}")
    elif not cited or verdict == "needs_citation":
        out.update(status="needs_citation", note=v.get("note") or "A claim about the literature with no citation")
    elif verdict == "unsupported" or not verified_ids:
        out.update(status="unsupported", note=v.get("note") or "No quote from the cited papers supports this")
    elif verdict == "partial" or set(cited) - verified_ids:
        missing = sorted(set(cited) - verified_ids)
        out.update(status="weak", note=v.get("note") or f"No supporting quote found in {', '.join(missing)}")
    else:
        out["status"] = "verified"
    return out


async def draft_section(state: ResearchState, section: str, instructions: str = "", own_results: str = "") -> dict:
    """Write one section from the library with the writer's verify/revise loop."""
    spec = SECTIONS[section]
    papers = _papers(state)
    exts = {e["paper_id"]: e for e in state["extractions"] if e["paper_id"] in papers}
    if not exts:
        raise ValueError("No extracted papers to write from yet")
    syn = state.get("synthesis") or {}
    lines = "\n".join(
        f"- {pid}: {papers[pid]['title'][:90]} ({papers[pid]['year']}) · {e['study_type']}, "
        f"N={e['sample_size'] or '?'} · result={e['outcome_direction']} · {e.get('key_finding', '')}"
        for pid, e in exts.items())
    prompt = (writer.OUTLINE_PROMPT
              .replace("the literature-review section", f"the {spec['label']} section")
              .replace("3 to 5 paragraphs that build an argument: context and scope, the main lines of evidence,\n"
                       "  where studies disagree and why, then gaps and what research should do next.",
                       f"{spec['paragraphs']} paragraphs: {spec['plan']}."))
    extra = ""
    if instructions.strip():
        extra += f"\n\nThe author's instructions: {instructions.strip()[:1000]}"
    if own_results.strip():
        extra += f"\n\nThe author's own results (from their Results section):\n{own_results.strip()[:4000]}"
    result = await llm_json_call(
        system_prompt=prompt, tier="smart", temperature=0.3,
        user_prompt=(f"Research question: {state['query']}\n\nSynthesis: {syn.get('summary', '')}\n\n"
                     f"Papers:\n{lines}{extra}"))
    plans = [{"heading": p["heading"], "purpose": p.get("purpose", ""),
              "paper_ids": [i for i in p.get("paper_ids") or [] if i in exts]}
             for p in result.get("paragraphs") or [] if p.get("heading")]
    plans = [p for p in plans if p["paper_ids"]][:6]
    if not plans:
        raise ValueError("The outline used none of the papers in this project")
    if own_results.strip():
        for p in plans:
            p["purpose"] += f" (Author's results to compare with: {own_results.strip()[:1500]})"

    paras = await asyncio.gather(*(writer._write_paragraph(state, p, papers) for p in plans))
    await asyncio.gather(*(writer._verify(state, p, papers) for p in paras))
    flagged = [p for p in paras if any(s["status"] in ("weak", "unsupported") for s in p["sentences"])]
    if flagged:
        await asyncio.gather(*(writer._revise(state, p, papers) for p in flagged))
    removed = []
    for p in paras:
        removed += [{"text": s["text"], "note": s["note"]} for s in p["sentences"] if s["status"] == "unsupported"]
        p["sentences"] = [s for s in p["sentences"] if s["status"] != "unsupported"]
    tally = writer._tally(paras)
    add_trace(state, "manuscript", "drafted",
              f"{spec['label']}: {tally['verified']}/{tally['claims']} claims verified, {len(removed)} removed", "completed")
    return {"section": section, "label": spec["label"], "paragraphs": paras, "removed": removed, "metrics": tally}


_NUM = re.compile(r"\d+(?:[.,]\d+)?")
_CITE = re.compile(r"\[@[A-Za-z0-9_:-]+\]")


async def polish(state: ResearchState, text: str) -> dict:
    out = await llm_json_call(system_prompt=POLISH_PROMPT, tier="smart", temperature=0.3,
                              user_prompt=f"Research topic: {state['query']}\n\nText:\n{text}")
    new = (out.get("text") or "").strip()
    problems = []
    if sorted(_NUM.findall(new)) != sorted(_NUM.findall(text)):
        problems.append("a number changed")
    if sorted(_CITE.findall(new)) != sorted(_CITE.findall(text)):
        problems.append("a citation was dropped or added")
    if not new:
        problems.append("the rewrite was empty")
    return {"text": new if not problems else text, "changes": out.get("changes", ""),
            "rejected": bool(problems), "problems": problems}


def new_id() -> str:
    return uuid.uuid4().hex[:8]
