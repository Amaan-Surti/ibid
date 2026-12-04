"""
Shared state schemas for the Clinical Literature-to-Lab Agent system.
All agents read from and write to a single ResearchState object.
"""

from __future__ import annotations
from contextvars import ContextVar
from typing import TypedDict, Literal, Optional, Callable
from datetime import datetime
import uuid


# ──────────────────────────────────────────────
# Core record types
# ──────────────────────────────────────────────

class PaperRecord(TypedDict):
    """A single retrieved paper, merged across every source that returned it."""
    id: str                     # citation key, e.g. "Vaswani2017" — what agents cite
    title: str
    abstract: str
    year: int
    source: str                 # first source that returned it
    sources: list[str]          # every source that returned it
    doi: Optional[str]
    url: Optional[str]
    authors: list[str]
    venue: Optional[str]
    citation_count: Optional[int]
    oa_pdf_url: Optional[str]   # legal open-access PDF, if one is known
    external_ids: dict[str, str]  # pmid / pmcid / arxiv / s2 / openalex
    relevance_score: float


class SearchLogEntry(TypedDict):
    """One query sent to one source — the reproducible search record."""
    source: str
    query: str
    hits: int
    error: Optional[str]


class Screening(TypedDict):
    """PRISMA-style counts: how the paper set was narrowed down."""
    identified: int             # raw hits across all sources and queries
    unique: int                 # after removing duplicates
    no_abstract: int            # removed: no abstract to extract from
    screened: int               # scored for relevance by the LLM
    below_threshold: int        # removed: relevance < MIN_RELEVANCE
    included: int               # kept for extraction


class CellRecord(TypedDict):
    """One value in a user-defined extraction column, with its evidence."""
    value: Optional[str]        # None = the abstract doesn't say
    quote: Optional[str]        # verbatim supporting sentence
    quote_verified: bool        # deterministic check: quote found in the abstract
    confidence: float


class ColumnRecord(TypedDict):
    """A user-defined extraction column (Elicit-style)."""
    id: str
    name: str                   # e.g. "Dataset used"
    instruction: str            # what to extract, in the user's words


class ExtractionRecord(TypedDict):
    """Structured extraction from a single paper."""
    paper_id: str
    study_type: str             # RCT, cohort, experiment, survey, benchmark, … (see extraction.STUDY_TYPES)
    sample_size: Optional[int]
    population: Optional[str]   # participants, setting, dataset or system studied
    intervention: Optional[str]
    dose: Optional[str]
    outcome_measured: str
    outcome_direction: Literal["positive", "negative", "null", "mixed", "not_reported"]
    effect_size: Optional[str]
    key_finding: str            # the main result in one plain sentence
    limitations: Optional[str]
    confidence: float                               # 0.0 – 1.0
    source_quote: str                               # first supporting quote (kept for compatibility)
    source_quotes: list[str]                        # 1–2 verbatim quotes; "mixed" needs both sides
    quote_verified: bool                            # every quote found verbatim in the abstract
    custom: dict[str, CellRecord]                   # column id → cell
    evidence_scope: str                             # "abstract" | "full_text"


class SynthesisClaimRecord(TypedDict):
    """A single synthesized claim with citations."""
    claim: str
    supporting_paper_ids: list[str]
    confidence: float
    category: Literal["consensus", "controversy"]


class SynthesisRecord(TypedDict):
    """Full synthesis output — consensus + controversies."""
    summary: str
    consensus_findings: list[SynthesisClaimRecord]
    controversies: list[SynthesisClaimRecord]
    # Citations the LLM produced that do not exist in extractions.
    # They are stripped from the claims above, but kept here so the
    # critic can fail the stage and the evaluation can count them.
    invalid_citations: list[str]


class CritiqueRecord(TypedDict):
    """A single critique issued by the Critic Agent."""
    id: str
    target_agent: str
    target_record_id: str
    issue_type: Literal[
        "unsupported_claim", "unit_mismatch",
        "citation_not_found", "logic_error",
        "irrelevant_paper", "quote_not_found",
        "critic_unavailable", "none"
    ]
    detail: str
    passed: bool
    checker: Literal["deterministic", "llm"]        # who raised it
    attempt: int                                    # 1-based stage attempt


class TraceEvent(TypedDict):
    """A timestamped event for the live agent-trace UI."""
    timestamp: str
    agent: str
    event: str
    detail: str
    status: Literal["started", "completed", "failed", "retrying", "info", "waiting"]


class StageMetrics(TypedDict):
    """Per-stage numbers for the evaluation write-up."""
    attempts: int
    issues_first_attempt: int       # critic issues before any self-correction
    issues_final_attempt: int       # critic issues after the last attempt
    resolved: bool                  # passed the critic in the end


class Metrics(TypedDict):
    llm_calls: int
    tokens_in: int
    tokens_out: int                 # includes model "thinking" tokens
    cost_usd: float                 # exact on OpenRouter, estimated on Gemini direct
    calls_by_model: dict[str, int]
    rate_limit_waits: int
    quote_checks_failed: int        # extraction quotes not found in abstracts
    invalid_citations: int          # fabricated paper ids produced by synthesis
    stages: dict[str, StageMetrics]


# ──────────────────────────────────────────────
# Top-level research state
# ──────────────────────────────────────────────

class ResearchState(TypedDict):
    """The single shared state object owned by the orchestrator."""
    job_id: str
    query: str
    status: Literal[
        "queued", "retrieving", "extracting",
        "synthesizing", "critiquing", "done", "failed"
    ]
    stage: str                      # pipeline stage currently running (for the UI)
    domain: str                     # research field, chosen by the query planner
    search_log: list[SearchLogEntry]
    screening: Optional[Screening]

    papers: list[PaperRecord]
    extractions: list[ExtractionRecord]
    synthesis: Optional[SynthesisRecord]
    columns: list[ColumnRecord]     # user-defined extraction columns
    draft: Optional[dict]           # verified literature-review draft (agents/writer.py)

    critic_log: list[CritiqueRecord]
    agent_trace: list[TraceEvent]
    metrics: Metrics

    # Project fields (services/library.py fills them in for older runs)
    title: str                      # project name shown in the sidebar
    review_size: str                # quick | standard | comprehensive (agents/retrieval.PRESETS)
    criteria: dict                  # {year_from, year_to, notes}
    library: list[dict]             # every record identified, with status + reason
    searches: list[dict]            # every search event (PRISMA identification)
    stale: dict                     # {"synthesis": bool, "draft": bool} after the library changes
    library_job: Optional[dict]     # background library task (search more, add papers, …)


# ──────────────────────────────────────────────
# Live event sink
# ──────────────────────────────────────────────
# The orchestrator sets this for the duration of a job so that every
# trace event (including ones raised deep inside an agent loop or the
# LLM rate limiter) reaches the SSE stream immediately, not only at the
# end of a stage.

EventSink = Callable[[dict], None]
_event_sink: ContextVar[Optional[EventSink]] = ContextVar("event_sink", default=None)
_current_state: ContextVar[Optional["ResearchState"]] = ContextVar("current_state", default=None)


def bind_job(state: ResearchState, sink: Optional[EventSink]) -> None:
    """Attach a state + event sink to the current async context."""
    _current_state.set(state)
    _event_sink.set(sink)


def current_state() -> Optional[ResearchState]:
    return _current_state.get()


# ──────────────────────────────────────────────
# Factory
# ──────────────────────────────────────────────

def init_state(query: str, job_id: Optional[str] = None, review_size: str = "quick",
               criteria: Optional[dict] = None, title: str = "") -> ResearchState:
    """Create a fresh ResearchState for a new research job."""
    return ResearchState(
        job_id=job_id or str(uuid.uuid4()),
        query=query,
        title=title,
        review_size=review_size,
        criteria=criteria or {},
        library=[],
        searches=[],
        stale={},
        library_job=None,
        status="queued",
        stage="queued",
        domain="",
        search_log=[],
        screening=None,
        papers=[],
        extractions=[],
        synthesis=None,
        columns=[],
        draft=None,
        critic_log=[],
        agent_trace=[],
        metrics=Metrics(
            llm_calls=0,
            tokens_in=0,
            tokens_out=0,
            cost_usd=0.0,
            calls_by_model={},
            rate_limit_waits=0,
            quote_checks_failed=0,
            invalid_citations=0,
            stages={},
        ),
    )


def add_trace(state: ResearchState, agent: str, event: str,
              detail: str = "", status: str = "info") -> None:
    """Append a trace event to the state (mutates in place) and stream it."""
    trace = TraceEvent(
        timestamp=datetime.now().isoformat(),
        agent=agent,
        event=event,
        detail=detail,
        status=status,
    )
    state["agent_trace"].append(trace)

    sink = _event_sink.get()
    if sink:
        sink({
            "job_id": state["job_id"],
            "status": state["status"],
            "stage": state["stage"],
            "trace": trace,
            "papers_count": len(state["papers"]),
            "extractions_count": len(state["extractions"]),
            "critiques_count": len(state["critic_log"]),
        })
