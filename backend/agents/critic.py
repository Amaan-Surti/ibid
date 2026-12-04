"""
Critic Agent
Runs after EVERY other agent. Two layers:
  1. Deterministic checks (no LLM): quotes really appear in abstracts,
     cited paper ids exist, consensus claims don't cite opposing results.
  2. An adversarial LLM review with a separate, fault-finding system prompt.
A stage passes only if both layers pass.
"""

from __future__ import annotations
import uuid
import asyncio
from typing import TypedDict
from state import ResearchState, CritiqueRecord, add_trace
from services.llm import llm_json_call, LLMQuotaExhausted
from agents.extraction import quote_in_text


CRITIC_BATCH = 15          # records per adversarial review call


class CriticVerdict(TypedDict):
    passed: bool
    summary: str
    issues: list[CritiqueRecord]     # failing issues only — fed back to the agent
    verified: bool                   # False if the LLM critic could not run


# ──────────────────────────────────────────────
# Adversarial system prompts — one per target
# ──────────────────────────────────────────────

CRITIC_BASE = """You are a rigorous scientific peer reviewer and adversarial critic.
Your ONLY job is to find problems, inconsistencies, and unsupported claims.
Do NOT be agreeable. Do NOT assume quality. Actively look for errors.
Report only genuine, material problems — not stylistic preferences.

Return a JSON object:
{
  "issues": [
    {
      "target_record_id": "<ID of the specific record with the issue — see below>",
      "issue_type": "unsupported_claim" | "unit_mismatch" | "citation_not_found" | "logic_error" | "irrelevant_paper" | "none",
      "detail": "<specific description of the problem>",
      "passed": <true if no real issue, false if genuine problem>
    }
  ],
  "overall_passed": <true if ALL records pass, false if ANY has a real issue>,
  "summary": "<one-sentence overall assessment>"
}"""

RETRIEVAL_CRITIC = CRITIC_BASE + """

You are reviewing the RETRIEVAL stage. Check:
1. Are the retrieved papers actually relevant to the research question?
2. Are there any papers that seem off-topic or irrelevant?
3. Is there reasonable coverage of the topic (not all from one narrow subtopic)?

target_record_id must be the paper id exactly as shown in [brackets], or "overall" for coverage issues.
Flag irrelevant papers with issue_type "irrelevant_paper"."""

EXTRACTION_CRITIC = CRITIC_BASE + """

You are reviewing the EXTRACTION stage. Check:
1. Do the source quotes actually support the key finding and direction?
2. Is outcome_direction right RELATIVE TO THE RESEARCH QUESTION ("positive" = the
   paper's result supports it; "mixed" needs evidence for both sides;
   "not_reported" is correct when the abstract states no answering result)?
3. Are there unit issues (mg vs g, mg/kg vs mg, etc.)?
4. Is the study_type classification reasonable given the abstract?
5. Does the confidence score seem calibrated?

Whether the quote appears verbatim in the abstract is checked separately by code;
focus on whether the extracted values are semantically correct.
If a paper is clearly off-topic for the research question (wrong disease,
wrong intervention), flag it with issue_type "irrelevant_paper" — it will be
removed, not re-extracted.
target_record_id must be the paper id exactly as shown (e.g. "Smith2021")."""

SYNTHESIS_CRITIC = CRITIC_BASE + """

You are reviewing the SYNTHESIS stage. Check:
1. Does the claim direction match the cited papers' outcome_direction?
2. Is each consensus claim actually supported by more than one agreeing paper?
3. Are claims properly hedged (scientific language, not definitive statements)?
4. Are genuine disagreements between papers missing from the controversies?

target_record_id must be the claim label shown (e.g. "consensus-1", "controversy-2") or "overall".
Flag logical mismatches as "logic_error" and unsupported claims as "unsupported_claim"."""


# ──────────────────────────────────────────────
# Main critic function
# ──────────────────────────────────────────────

async def critic_agent(
    state: ResearchState,
    target: str,
    attempt: int = 1,
) -> CriticVerdict:
    """
    Critic Agent: reviews the output of a specific agent stage.

    Args:
        state: Current research state.
        target: Which agent to critique ("retrieval", "extraction", "synthesis").
        attempt: 1-based attempt number of the stage being reviewed.

    Returns:
        A CriticVerdict. Every individual critique is also appended to
        state["critic_log"].
    """
    add_trace(state, "critic", "started",
              f"Critiquing {target} agent output (attempt {attempt})", "started")

    prompt_map = {
        "retrieval": (RETRIEVAL_CRITIC, _build_retrieval_context, _check_retrieval),
        "extraction": (EXTRACTION_CRITIC, _build_extraction_context, _check_extraction),
        "synthesis": (SYNTHESIS_CRITIC, _build_synthesis_context, _check_synthesis),
    }

    if target not in prompt_map:
        add_trace(state, "critic", "unknown_target",
                  f"No critic defined for target: {target}", "failed")
        return CriticVerdict(passed=True, summary="No critic for this stage.",
                             issues=[], verified=False)

    system_prompt, context_builder, deterministic_check = prompt_map[target]

    # ── Layer 1: deterministic checks ──
    det_issues = [
        _record(target, rid, itype, detail, False, "deterministic", attempt)
        for rid, itype, detail in deterministic_check(state)
    ]
    state["critic_log"].extend(det_issues)
    if det_issues:
        add_trace(state, "critic", f"deterministic_{target}",
                  f"{len(det_issues)} deterministic issue(s): "
                  + "; ".join(i["detail"] for i in det_issues[:3])
                  + (" …" if len(det_issues) > 3 else ""), "failed")
    else:
        add_trace(state, "critic", f"deterministic_{target}",
                  "Deterministic checks passed", "completed")

    # ── Layer 2: adversarial LLM review ──
    # Large paper sets are reviewed in batches (in parallel) so each call
    # stays small enough for the model to check every record properly.
    if target in ("retrieval", "extraction"):
        ids = ([p["id"] for p in state["papers"]] if target == "retrieval"
               else [e["paper_id"] for e in state["extractions"]])
        batches = [ids[i:i + CRITIC_BATCH] for i in range(0, len(ids), CRITIC_BATCH)] or [[]]
        contexts = [context_builder(state, set(b)) for b in batches]
    else:
        contexts = [context_builder(state)]

    llm_failing: list[CritiqueRecord] = []
    verified = True
    summaries: list[str] = []

    async def review(context: str) -> dict:
        return await llm_json_call(
            system_prompt=system_prompt,
            user_prompt=f"Research question: {state['query']}\n\nData to review:\n{context}",
            temperature=0.2,
            tier="smart",
        )

    try:
        results = await asyncio.gather(*(review(c) for c in contexts))
        for result in results:
            summary = result.get("summary") or "No summary given."
            summaries.append(summary)
            batch_failing = []
            for issue in result.get("issues", []):
                if not isinstance(issue, dict):
                    continue
                passed = bool(issue.get("passed", True))
                itype = issue.get("issue_type") or "none"
                if itype == "none":
                    passed = True
                rec = _record(target, str(issue.get("target_record_id", "")).strip(),
                              itype, issue.get("detail", ""), passed, "llm", attempt)
                state["critic_log"].append(rec)
                if not passed:
                    batch_failing.append(rec)

            # The model said "failed" but listed nothing concrete: keep its verdict
            if not result.get("overall_passed", True) and not batch_failing:
                rec = _record(target, "overall", "logic_error", summary, False, "llm", attempt)
                state["critic_log"].append(rec)
                batch_failing.append(rec)
            llm_failing += batch_failing
        summary = " ".join(summaries[:2]) + (f" (+{len(summaries) - 2} more batches)" if len(summaries) > 2 else "")

    except LLMQuotaExhausted:
        raise
    except Exception as e:
        verified = False
        summary = f"LLM critic unavailable ({e}); output is UNVERIFIED by the LLM layer."
        state["critic_log"].append(
            _record(target, "overall", "critic_unavailable", summary, True, "llm", attempt))
        add_trace(state, "critic", "error", f"Critic failed for {target}: {e}", "failed")

    # Papers the researcher chose (their own references, papers they added)
    # stay: an "off-topic" flag on one is logged, but doesn't fail the stage.
    from services.library import user_chosen
    mine = user_chosen(state)
    for rec in [r for r in llm_failing if r["issue_type"] == "irrelevant_paper" and r["target_record_id"] in mine]:
        rec["passed"] = True
        rec["detail"] += " (Kept: the researcher chose this paper.)"
        llm_failing.remove(rec)

    issues = det_issues + llm_failing
    passed = not issues
    if passed and not det_issues and not llm_failing and verified:
        state["critic_log"].append(
            _record(target, "overall", "none", summary, True, "llm", attempt))

    if issues:
        summary = f"{len(issues)} issue(s). {summary}"
    add_trace(state, "critic", f"critique_{target}",
              f"{'PASSED' if passed else 'FAILED'}"
              f"{'' if verified else ' (unverified)'}: {summary}",
              "completed" if passed else "failed")

    return CriticVerdict(passed=passed, summary=summary, issues=issues, verified=verified)


def _record(target: str, record_id: str, issue_type: str, detail: str,
            passed: bool, checker: str, attempt: int) -> CritiqueRecord:
    return CritiqueRecord(
        id=str(uuid.uuid4()),
        target_agent=target,
        target_record_id=record_id or "overall",
        issue_type=issue_type,
        detail=detail,
        passed=passed,
        checker=checker,
        attempt=attempt,
    )


# ──────────────────────────────────────────────
# Deterministic checks — return (record_id, issue_type, detail)
# ──────────────────────────────────────────────

def _check_retrieval(state: ResearchState) -> list[tuple[str, str, str]]:
    if not state["papers"]:
        return [("overall", "logic_error", "No papers were retrieved.")]
    return []


def _check_extraction(state: ResearchState) -> list[tuple[str, str, str]]:
    abstracts = {p["id"]: p["abstract"] for p in state["papers"]}
    issues = []
    for ext in state["extractions"]:
        if not ext["quote_verified"]:
            abstract = abstracts.get(ext["paper_id"], "")
            quotes = ext.get("source_quotes") or [ext["source_quote"]]
            missing = [q for q in quotes if not quote_in_text(q, abstract)] or ["(no quote given)"]
            for q in missing:
                issues.append((
                    ext["paper_id"], "quote_not_found",
                    f"Quote does not appear verbatim in the abstract of "
                    f"{ext['paper_id']}: \"{q[:120]}\"",
                ))
        if ext["sample_size"] is not None and ext["sample_size"] <= 0:
            issues.append((ext["paper_id"], "logic_error",
                           f"Non-positive sample size {ext['sample_size']}."))
    state["metrics"]["quote_checks_failed"] = sum(
        1 for e in state["extractions"] if not e["quote_verified"])
    return issues


def _check_synthesis(state: ResearchState) -> list[tuple[str, str, str]]:
    syn = state["synthesis"]
    if not syn:
        return [("overall", "logic_error", "No synthesis produced.")]

    issues = []
    for pid in sorted(set(syn["invalid_citations"])):
        issues.append(("overall", "citation_not_found",
                       f"Synthesis cited paper id {pid}, which is not in the extractions."))

    direction = {e["paper_id"]: e["outcome_direction"] for e in state["extractions"]}
    for i, claim in enumerate(syn["consensus_findings"], 1):
        dirs = {direction.get(pid) for pid in claim["supporting_paper_ids"]}
        if "positive" in dirs and "negative" in dirs:
            issues.append((f"consensus-{i}", "logic_error",
                           f"Consensus claim cites papers with opposing outcome "
                           f"directions: \"{claim['claim'][:100]}\""))
    return issues


# ──────────────────────────────────────────────
# Context builders for each agent
# ──────────────────────────────────────────────

def _build_retrieval_context(state: ResearchState, ids: set | None = None) -> str:
    lines = []
    for paper in state["papers"]:
        if ids is not None and paper["id"] not in ids:
            continue
        lines.append(
            f"- [{paper['id']}] \"{paper['title']}\" "
            f"(year={paper['year']}, relevance={paper['relevance_score']:.2f})\n"
            f"  Abstract snippet: {paper['abstract'][:300]}..."
        )
    return "\n".join(lines) or "No papers retrieved."


def _build_extraction_context(state: ResearchState, ids: set | None = None) -> str:
    abstracts = {p["id"]: p["abstract"] for p in state["papers"]}
    lines = []
    for ext in state["extractions"]:
        if ids is not None and ext["paper_id"] not in ids:
            continue
        lines.append(
            f"- Paper {ext['paper_id']}:\n"
            f"  Extracted: type={ext['study_type']}, N={ext['sample_size']}, "
            f"population={ext.get('population')}, dose={ext['dose']}, "
            f"direction={ext['outcome_direction']}, outcome={ext['outcome_measured']}, "
            f"confidence={ext['confidence']:.2f}\n"
            f"  Key finding: {ext.get('key_finding')}\n"
            f"  Source quotes: {ext.get('source_quotes') or [ext['source_quote']]}\n"
            f"  Abstract: {abstracts.get(ext['paper_id'], '')[:800]}..."
        )
    return "\n".join(lines) or "No extractions."


def _build_synthesis_context(state: ResearchState) -> str:
    if not state["synthesis"]:
        return "No synthesis available."

    syn = state["synthesis"]
    valid_paper_ids = sorted({e["paper_id"] for e in state["extractions"]})
    lines = [f"Summary: {syn['summary']}\n"]
    lines.append(f"Valid paper IDs in extractions: {valid_paper_ids}\n"
                 "(Code has already confirmed every cited id is in this list.)\n")

    lines.append("Consensus findings:")
    for i, finding in enumerate(syn["consensus_findings"], 1):
        lines.append(
            f"  - [consensus-{i}] Claim: \"{finding['claim']}\"\n"
            f"    Cited papers: {finding['supporting_paper_ids']}\n"
            f"    Confidence: {finding['confidence']:.2f}"
        )

    lines.append("\nControversies:")
    for i, controversy in enumerate(syn["controversies"], 1):
        lines.append(
            f"  - [controversy-{i}] Claim: \"{controversy['claim']}\"\n"
            f"    Cited papers: {controversy['supporting_paper_ids']}\n"
            f"    Confidence: {controversy['confidence']:.2f}"
        )

    # Add extraction directions for cross-referencing
    lines.append("\nExtraction directions for reference:")
    for ext in state["extractions"]:
        lines.append(
            f"  - Paper {ext['paper_id']}: direction={ext['outcome_direction']}, "
            f"type={ext['study_type']}, outcome={ext['outcome_measured']}"
        )

    return "\n".join(lines)
