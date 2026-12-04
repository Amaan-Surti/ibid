"""
Orchestrator — the state machine that drives the pipeline.
Runs agents sequentially with critic verification and retry loops.
On a critic failure, the failing issues are routed BACK into the agent that
produced the output, so a retry is a correction, not a re-roll.
"""

from __future__ import annotations
import os
from typing import Callable, Awaitable, Optional
from state import ResearchState, StageMetrics, EventSink, init_state, add_trace, bind_job
from services.llm import LLMQuotaExhausted
from agents.retrieval import retrieval_agent
from agents.extraction import extraction_agent
from agents.synthesis import synthesis_agent
from agents.critic import critic_agent


MAX_RETRIES = int(os.getenv("MAX_RETRIES", "2"))

AgentFn = Callable[..., Awaitable[ResearchState]]


async def run_pipeline(
    query: str,
    on_event: Optional[EventSink] = None,
    state: Optional[ResearchState] = None,
) -> ResearchState:
    """
    Run the full research pipeline:
    Retrieval → Extraction → Synthesis, each with critic verification.

    Args:
        query: The user's research question.
        on_event: Optional sync callback receiving every trace event as it
                  happens (used for SSE streaming).
        state: Optional pre-created state (lets the API expose partial results).

    Returns:
        The final ResearchState with all results.
    """
    state = state or init_state(query)
    bind_job(state, on_event)
    add_trace(state, "orchestrator", "pipeline_started",
              f"Starting research for: {query}", "started")

    try:
        # ── Stage 1: Retrieval ──
        await _run_with_critique(retrieval_agent, "retrieval", state, MAX_RETRIES)
        if not state["papers"]:
            return _fail(state, "No papers retrieved, cannot continue")

        # ── Stage 2: Extraction ──
        await _run_with_critique(extraction_agent, "extraction", state, MAX_RETRIES)
        if not state["extractions"]:
            return _fail(state, "No extractions produced, cannot continue")

        # ── Stage 3: Synthesis ──
        await _run_with_critique(synthesis_agent, "synthesis", state, MAX_RETRIES)

    except LLMQuotaExhausted as e:
        return _fail(state, f"LLM quota exhausted: {e}")
    except Exception as e:
        return _fail(state, f"Unexpected error: {type(e).__name__}: {e}")

    # ── Done ──
    state["status"] = "done"
    state["stage"] = "done"
    m = state["metrics"]
    add_trace(state, "orchestrator", "pipeline_completed",
              f"Pipeline complete. Papers: {len(state['papers'])}, "
              f"Extractions: {len(state['extractions'])}, "
              f"Critiques: {len(state['critic_log'])}, "
              f"LLM calls: {m['llm_calls']}, tokens: {m['tokens_in']}+{m['tokens_out']}, "
              f"cost: ${m['cost_usd']:.4f}, rate-limit waits: {m['rate_limit_waits']}",
              "completed")
    return state


async def _run_with_critique(
    agent_fn: AgentFn,
    agent_name: str,
    state: ResearchState,
    max_retries: int = 2,
) -> ResearchState:
    """
    Run an agent, then the critic. If the critic fails it, re-run the agent
    with the critic's issues as feedback, up to max_retries times.
    """
    state["stage"] = agent_name
    metrics = StageMetrics(attempts=0, issues_first_attempt=0,
                           issues_final_attempt=0, resolved=False)
    state["metrics"]["stages"][agent_name] = metrics
    feedback = None

    for attempt in range(1, max_retries + 2):
        metrics["attempts"] = attempt
        if attempt > 1:
            add_trace(state, "orchestrator", "retry",
                      f"Retrying {agent_name} with {len(feedback)} critic issue(s) as "
                      f"feedback (attempt {attempt}/{max_retries + 1})", "retrying")

        # Run the agent
        await agent_fn(state, feedback=feedback)

        # Run the critic
        state["status"] = "critiquing"
        add_trace(state, "orchestrator", "critiquing",
                  f"Running critic on {agent_name} output", "info")
        verdict = await critic_agent(state, target=agent_name, attempt=attempt)

        if attempt == 1:
            metrics["issues_first_attempt"] = len(verdict["issues"])
        metrics["issues_final_attempt"] = len(verdict["issues"])

        if verdict["passed"]:
            metrics["resolved"] = True
            add_trace(state, "orchestrator", "critic_passed",
                      f"{agent_name} passed critic review"
                      + ("" if verdict["verified"] else " (LLM critic unavailable — unverified)"),
                      "completed")
            return state

        add_trace(state, "orchestrator", "critic_failed",
                  f"{agent_name} failed critic review: {verdict['summary']}",
                  "failed")
        feedback = verdict["issues"]

    # Max retries exhausted — proceed with a warning
    add_trace(state, "orchestrator", "unresolved_critique",
              f"{agent_name} has {metrics['issues_final_attempt']} unresolved issue(s) "
              f"after {max_retries + 1} attempts. Proceeding with flagged output "
              "(see Critic Log).", "failed")
    return state


def _fail(state: ResearchState, reason: str) -> ResearchState:
    state["status"] = "failed"
    add_trace(state, "orchestrator", "pipeline_failed", reason, "failed")
    return state
