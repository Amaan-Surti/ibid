"""
Synthesis Agent
Aggregates extraction records into a consensus/controversy map.
Every claim must cite specific paper_ids — no free prose.
"""

from __future__ import annotations
from typing import Optional
from state import (ResearchState, SynthesisRecord, SynthesisClaimRecord,
                   CritiqueRecord, add_trace)
from services.llm import llm_json_call, LLMQuotaExhausted
from agents.feedback import format_feedback


SYSTEM_PROMPT = """You are a research synthesis specialist for any academic field.
Given a set of structured extraction records from multiple papers, produce a
synthesis that identifies areas of consensus and controversy.

You MUST return a JSON object with this EXACT schema:
{
  "summary": "<2-3 sentence overview of the research landscape>",
  "consensus_findings": [
    {
      "claim": "<specific finding that multiple studies agree on>",
      "supporting_paper_ids": ["Smith2021", "Lee2023"],
      "confidence": <float 0.0-1.0>
    }
  ],
  "controversies": [
    {
      "claim": "<area where studies disagree or show conflicting results>",
      "supporting_paper_ids": ["Chen2020", "Okafor2024"],
      "confidence": <float 0.0-1.0>
    }
  ]
}

Rules:
- Every claim MUST reference at least one paper_id from the provided extractions.
- ONLY use paper_ids that appear in the input data. Do NOT invent paper IDs.
- A consensus claim must only cite papers whose direction agrees with the claim.
- Papers with direction "not_reported" may support background or scope statements,
  but not claims about whether something works.
- Controversies are MORE valuable than consensus — highlight disagreements.
- Group findings by outcome/intervention where possible.
- confidence reflects how strongly the evidence supports the claim.
- Use hedged, scientific language (e.g., "evidence suggests" not "this proves")."""


async def synthesis_agent(
    state: ResearchState,
    feedback: Optional[list[CritiqueRecord]] = None,
) -> ResearchState:
    """
    Synthesis Agent: aggregates extractions into consensus/controversy map.
    On a retry, the previous synthesis and the critic's issues are included
    in the prompt so the model revises rather than starting from scratch.
    """
    state["status"] = "synthesizing"
    add_trace(state, "synthesis", "started",
              f"Synthesizing {len(state['extractions'])} extractions"
              + (" (revising after critique)" if feedback else ""), "started")

    if not state["extractions"]:
        add_trace(state, "synthesis", "no_data",
                  "No extractions to synthesize", "failed")
        state["synthesis"] = _empty("No data available for synthesis.")
        return state

    # Build the extraction summary for the LLM
    extraction_text = _format_extractions(state)
    valid_paper_ids = {e["paper_id"] for e in state["extractions"]}

    prompt = (
        f"Research question: {state['query']}\n\n"
        f"Available paper IDs: {sorted(valid_paper_ids)}\n\n"
        f"Extraction records:\n{extraction_text}"
    )
    if feedback and state["synthesis"]:
        prompt += (
            "\n\nYour previous synthesis was rejected by a reviewer.\n"
            f"Previous synthesis:\n{_format_synthesis(state['synthesis'])}\n\n"
            f"Reviewer issues:\n{format_feedback(feedback)}\n"
            "Produce a corrected synthesis that resolves every issue."
        )

    try:
        result = await llm_json_call(
            system_prompt=SYSTEM_PROMPT,
            user_prompt=prompt,
            temperature=0.3,
            tier="smart",
        )

        invalid: list[str] = []
        consensus = _claims(result.get("consensus_findings", []), "consensus",
                            valid_paper_ids, invalid)
        controversies = _claims(result.get("controversies", []), "controversy",
                                valid_paper_ids, invalid)

        state["synthesis"] = SynthesisRecord(
            summary=result.get("summary", ""),
            consensus_findings=consensus,
            controversies=controversies,
            invalid_citations=invalid,
        )
        state["metrics"]["invalid_citations"] += len(invalid)

        if invalid:
            add_trace(state, "synthesis", "invalid_citations",
                      f"LLM cited {len(invalid)} paper id(s) not in the extractions: "
                      f"{invalid} — removed from claims", "failed")
        add_trace(state, "synthesis", "completed",
                  f"Found {len(consensus)} consensus points, "
                  f"{len(controversies)} controversies", "completed")

    except LLMQuotaExhausted:
        raise
    except Exception as e:
        add_trace(state, "synthesis", "error",
                  f"Synthesis failed: {e}", "failed")
        state["synthesis"] = _empty("Synthesis failed due to an error.")

    return state


def _claims(items: list, category: str, valid: set[str],
            invalid: list[str]) -> list[SynthesisClaimRecord]:
    """Keep only citations that exist; record the fabricated ones."""
    out = []
    for item in items:
        if not isinstance(item, dict) or not item.get("claim"):
            continue
        cited = [str(pid).strip() for pid in item.get("supporting_paper_ids", [])]
        invalid.extend(pid for pid in cited if pid not in valid)
        valid_refs = [pid for pid in cited if pid in valid]
        if valid_refs:
            try:
                confidence = float(item.get("confidence", 0.5))
            except (TypeError, ValueError):
                confidence = 0.5
            out.append(SynthesisClaimRecord(
                claim=item["claim"],
                supporting_paper_ids=valid_refs,
                confidence=confidence,
                category=category,
            ))
    return out


def _empty(summary: str) -> SynthesisRecord:
    return SynthesisRecord(summary=summary, consensus_findings=[],
                           controversies=[], invalid_citations=[])


def _format_synthesis(syn: SynthesisRecord) -> str:
    lines = [f"Summary: {syn['summary']}"]
    for c in syn["consensus_findings"] + syn["controversies"]:
        lines.append(f"- [{c['category']}] {c['claim']} (cites {c['supporting_paper_ids']})")
    return "\n".join(lines)


def _format_extractions(state: ResearchState) -> str:
    """Format extractions into a readable text block for the LLM."""
    titles = {p["id"]: p["title"] for p in state["papers"]}
    lines = []
    for ext in state["extractions"]:
        lines.append(
            f"- Paper {ext['paper_id']} ({titles.get(ext['paper_id'], 'Unknown')[:60]}): "
            f"type={ext['study_type']}, "
            f"intervention={ext.get('intervention') or 'N/A'}, "
            f"outcome={ext['outcome_measured']}, "
            f"direction={ext['outcome_direction']}, "
            f"effect_size={ext.get('effect_size') or 'N/A'}, "
            f"N={ext.get('sample_size') or 'N/A'}"
        )
    return "\n".join(lines)
