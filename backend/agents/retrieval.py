"""
Retrieval Agent
Plans a search for any research field, queries several scholarly sources in
parallel, merges duplicates, and screens the candidates for relevance.

  plan (LLM) → search OpenAlex / Semantic Scholar / arXiv / PubMed / Europe PMC
  → dedupe (within the search and against the project's library) → drop
  records without abstracts or outside the date range → screen the top
  candidates in batches (LLM) → include the most relevant, up to the review
  size, and give each a citation key.

Every record found goes into the project's library with the reason it was
kept or excluded (services/library.py); the PRISMA diagram is computed from
that. The size of the search depends on the review the researcher asked for
(PRESETS). `search_more` runs the same steps for an extra search the
researcher defines.
"""

from __future__ import annotations
import os
import asyncio
from typing import Optional

from state import ResearchState, CritiqueRecord, Screening, add_trace
from services.llm import llm_json_call, LLMQuotaExhausted
from services.sources import openalex, semantic_scholar, arxiv, europepmc, pubmed
from services.sources.merge import dedupe, author_team
from services import library
from agents.feedback import format_feedback


# How big a search each kind of review gets. `include` is a ceiling, not a
# quota: only papers that pass screening are included, so a narrow topic
# honestly returns fewer.
PRESETS = {
    "quick":         {"queries": 3, "per_query": 25,  "screen": 80,  "include": 20, "per_team": 2},
    "standard":      {"queries": 5, "per_query": 50,  "screen": 200, "include": 35, "per_team": 3},
    "comprehensive": {"queries": 8, "per_query": 100, "screen": 500, "include": 80, "per_team": 4},
}
MIN_RELEVANCE = float(os.getenv("MIN_RELEVANCE", "0.3"))
# On a retry, only search again if fewer papers than this remain after
# dropping the ones the critic rejected (otherwise each refill just brings in
# new borderline papers and the critic loop never converges).
MIN_PAPERS = int(os.getenv("MIN_PAPERS", "5"))
SCREEN_BATCH = 40           # abstracts per screening call

SOURCES = {"openalex": openalex.search, "semantic_scholar": semantic_scholar.search,
           "arxiv": arxiv.search, "pubmed": pubmed.search, "europepmc": europepmc.search}
# Most results each source returns in one request.
SOURCE_MAX = {"openalex": 200, "semantic_scholar": 100, "arxiv": 100, "pubmed": 200, "europepmc": 200}

DOMAINS = ["biomedical", "computer_science", "physics_math", "engineering",
           "environmental_earth", "social_sciences", "psychology",
           "economics_business", "education", "humanities", "other"]

SYSTEM_PROMPT = f"""You are an expert academic search strategist for every research field.
Given a research question, plan a literature search across scholarly databases.

Return a JSON object with this exact schema:
{{
  "domain": one of {DOMAINS},
  "keyword_queries": ["N short keyword queries, 3-8 words each, no boolean operators"],
  "pubmed_queries": ["1-3 PubMed queries using MeSH terms — ONLY for health/biomedical/life-science questions, otherwise []"],
  "use_arxiv": <true if the field publishes preprints on arXiv: CS, AI, physics, maths, statistics, quantitative biology/finance, economics>,
  "reasoning": "one sentence on the strategy"
}}

Rules:
- Keyword queries should cover different angles (synonyms, key methods, populations, outcomes).
- Prefer the field's standard terminology."""

RELEVANCE_PROMPT = """You are a research relevance assessor screening titles and abstracts.
Given a research question and a list of candidate papers (id, title, abstract),
rate how useful EACH paper is for answering the research question:
1.0 = directly addresses it, 0.5 = related/background, 0.0 = off-topic.

Return a JSON object mapping every candidate id to a score:
{"scores": {"C1": 0.9, "C2": 0.2}}"""


def preset(state: ResearchState) -> dict:
    return PRESETS.get(state.get("review_size") or "quick", PRESETS["quick"])


async def retrieval_agent(
    state: ResearchState,
    feedback: Optional[list[CritiqueRecord]] = None,
) -> ResearchState:
    """
    Retrieval Agent: plan → multi-source search → dedupe → screen → include.

    On a retry, `feedback` holds the critic's failing issues: papers it flagged
    as irrelevant are excluded, and the critique is given to the planner so
    new searches can fill the gap.
    """
    library.ensure(state)
    state["status"] = "retrieving"
    cfg = preset(state)
    add_trace(state, "retrieval", "started",
              f"Planning a {state['review_size']} search for: {state['query']}", "started")

    # Papers the researcher chose themselves (their references, added papers)
    # are their decision: the critic can't remove them.
    rejected = {f["target_record_id"] for f in (feedback or []) if f["issue_type"] == "irrelevant_paper"} \
        - library.user_chosen(state)
    for pid in rejected:
        entry = library.by_paper(state, pid)
        if entry:
            library.exclude(state, entry, "eligibility", "Off-topic (critic review)")
    if rejected:
        add_trace(state, "retrieval", "applied_feedback",
                  f"Excluded {len(rejected)} paper(s) flagged irrelevant by critic: {sorted(rejected)}", "info")

    coverage_issue = any(f["issue_type"] != "irrelevant_paper" for f in (feedback or []))
    if feedback and not coverage_issue and len(state["papers"]) >= MIN_PAPERS:
        add_trace(state, "retrieval", "completed",
                  f"{len(state['papers'])} papers remain after removing rejected ones "
                  f"(≥ MIN_PAPERS={MIN_PAPERS}); not searching again", "completed")
        return state

    plan = await _plan(state, feedback, cfg["queries"])
    tasks = [(s, q) for s in ("openalex", "semantic_scholar") for q in plan["keyword_queries"]]
    if plan["use_arxiv"]:
        tasks += [("arxiv", q) for q in plan["keyword_queries"]]
    if plan["pubmed_queries"]:
        tasks += [("pubmed", q) for q in plan["pubmed_queries"]]
        tasks += [("europepmc", q) for q in plan["keyword_queries"][:3]]

    search = library.new_search(
        state, "initial", "Refined search after critic review" if feedback else "Initial search",
        plan["keyword_queries"] + plan["pubmed_queries"], sorted({s for s, _ in tasks}))
    hits = await _run_searches(state, search, tasks, cfg["per_query"])
    await screen_and_include(state, search, hits, origin="database", origin_detail="",
                             screen_limit=cfg["screen"],
                             # the review size counts papers found by searching, not the researcher's own
                             include_limit=max(0, cfg["include"] - (len(state["papers"]) - len(library.user_chosen(state)))),
                             per_team=cfg["per_team"])
    return state


async def search_more(state: ResearchState, queries: list[str], sources: list[str],
                      max_new: int, per_query: int = 50) -> list[str]:
    """An extra search the researcher defines. Returns the new papers' ids."""
    library.ensure(state)
    before = {p["id"] for p in state["papers"]}
    search = library.new_search(state, "extra", "Additional search", queries, sources)
    tasks = [(s, q) for s in sources if s in SOURCES for q in queries]
    hits = await _run_searches(state, search, tasks, per_query)
    await screen_and_include(state, search, hits, origin="database", origin_detail="",
                             screen_limit=max(40, max_new * 4), include_limit=max_new,
                             per_team=preset(state)["per_team"])
    return [p["id"] for p in state["papers"] if p["id"] not in before]


async def screen_and_include(state: ResearchState, search: dict, hits: list[dict], *,
                             origin: str, origin_detail: str, screen_limit: int,
                             include_limit: int, per_team: int) -> list[dict]:
    """Dedupe → library → pre-screen filters → AI screening → include.
    Every record ends with a status and reason in the library. Returns the
    entries included."""
    unique = dedupe(hits)
    search["duplicates"] = search.get("duplicates", 0) + (len(hits) - len(unique))
    new, _ = library.add_records(state, unique, origin=origin, origin_detail=origin_detail, search=search)

    crit = state.get("criteria") or {}
    y0, y1 = crit.get("year_from"), crit.get("year_to")
    pool = []
    for e in new:
        if len(e.get("abstract") or "") < 100:
            e["reason"] = "No abstract"
        elif (y0 and e.get("year") and e["year"] < y0) or (y1 and e.get("year") and e["year"] > y1):
            e["reason"] = "Outside the date range"
        else:
            pool.append(e)
    pool.sort(key=lambda e: (e.get("_rank", 99), -len(e.get("sources") or [])))
    candidates, overflow = pool[:screen_limit], pool[screen_limit:]
    for e in overflow:
        e["reason"] = "Ranked below the screening limit"
        e["abstract"] = (e.get("abstract") or "")[:300]       # never shown in full; keeps the project small
    for e in new:
        if e["reason"] in ("No abstract", "Outside the date range"):
            e["abstract"] = (e.get("abstract") or "")[:300]

    add_trace(state, "retrieval", "dedup_complete",
              f"{len(hits)} hits → {len(unique)} unique → {len(new)} new to this project → "
              f"screening {len(candidates)}", "info")

    await _score_relevance(state, candidates)
    search["screened"] = search.get("screened", 0) + len(candidates)

    passed = [e for e in candidates if e["relevance_score"] >= MIN_RELEVANCE]
    if len(passed) + len(state["papers"]) < 3:      # don't filter ourselves down to nothing
        passed = list(candidates)
    for e in candidates:
        if e not in passed:
            e.update(stage="screening", reason="Not relevant (AI screening)")

    passed.sort(key=lambda e: (round(e["relevance_score"], 1), e.get("citation_count") or 0), reverse=True)
    teams: dict[str, int] = {}
    for p in state["papers"]:
        t = author_team(p)
        if t:
            teams[t] = teams.get(t, 0) + 1
    included = []
    for e in passed:
        team = author_team(e)
        if team and teams.get(team, 0) >= per_team:
            e.update(stage="eligibility", reason="Possible duplicate publication (same author team)")
            continue
        if len(included) >= include_limit:
            e.update(stage="eligibility", reason="Beyond the review-size limit")
            continue
        teams[team] = teams.get(team, 0) + 1
        library.include(state, e, by="ai")
        included.append(e)
    search["included"] = search.get("included", 0) + len(included)

    if search["kind"] == "initial":
        state["screening"] = Screening(
            identified=len(hits), unique=len(unique),
            no_abstract=sum(1 for e in new if e["reason"] == "No abstract"),
            screened=len(candidates),
            below_threshold=sum(1 for e in candidates if e["stage"] == "screening"),
            included=len(state["papers"]),
        )
    by_source: dict[str, int] = {}
    for e in included:
        for s in e.get("sources") or []:
            by_source[s] = by_source.get(s, 0) + 1
    add_trace(state, "retrieval", "completed",
              f"Included {len(included)} papers ({len(state['papers'])} in total); found via "
              + (", ".join(f"{s} {n}" for s, n in sorted(by_source.items(), key=lambda x: -x[1])) or "—"),
              "completed" if state["papers"] else "failed")
    return included


async def _plan(state: ResearchState, feedback: Optional[list[CritiqueRecord]], n_queries: int) -> dict:
    prompt = f"Research question: {state['query']}\nWrite {n_queries} keyword queries."
    crit = state.get("criteria") or {}
    if crit.get("notes"):
        prompt += f"\nInclusion criteria from the researcher: {crit['notes']}"
    if state.get("seed_context"):
        prompt += f"\n\nThe researcher's own manuscript and references (to find related work):\n{state['seed_context'][:4000]}"
    if feedback:
        prompt += (
            "\n\nA reviewer rejected the previous search results:\n"
            f"{format_feedback(feedback)}\n"
            "Write NEW, more specific queries that avoid these problems."
        )
    plan = {"domain": "other", "keyword_queries": [state["query"]],
            "pubmed_queries": [], "use_arxiv": False}
    try:
        result = await llm_json_call(system_prompt=SYSTEM_PROMPT.replace("N short", f"{n_queries} short"),
                                     user_prompt=prompt)
        kq = [q for q in result.get("keyword_queries") or [] if isinstance(q, str) and q.strip()]
        pq = [q for q in result.get("pubmed_queries") or [] if isinstance(q, str) and q.strip()]
        plan = {
            "domain": result.get("domain") if result.get("domain") in DOMAINS else "other",
            "keyword_queries": kq[:n_queries] or [state["query"]],
            "pubmed_queries": pq[:3],
            "use_arxiv": bool(result.get("use_arxiv")),
        }
    except LLMQuotaExhausted:
        raise
    except Exception as e:
        add_trace(state, "retrieval", "plan_fallback",
                  f"Search planning failed ({e}); searching with the raw question", "failed")

    if not state["domain"]:
        state["domain"] = plan["domain"]
    sources = ["openalex", "semantic_scholar"] + (["arxiv"] if plan["use_arxiv"] else []) \
        + (["pubmed", "europepmc"] if plan["pubmed_queries"] else [])
    add_trace(state, "retrieval", "search_plan",
              f"Field: {plan['domain']} · sources: {', '.join(sources)} · "
              f"queries: {plan['keyword_queries'] + plan['pubmed_queries']}", "info")
    return plan


async def _run_searches(state: ResearchState, search: dict, tasks: list[tuple[str, str]],
                        per_query: int) -> list[dict]:
    async def run(source: str, query: str) -> list[dict]:
        try:
            results = await SOURCES[source](query, min(per_query, SOURCE_MAX[source]))
            error = None
        except Exception as e:
            results, error = [], f"{type(e).__name__}: {e}"[:200]
        state["search_log"].append({"source": source, "query": query, "hits": len(results),
                                    "error": error, "search_id": search["id"]})
        search["by_source"][source] = search["by_source"].get(source, 0) + len(results)
        add_trace(state, "retrieval", "source_search",
                  f"{source}: '{query[:60]}' → "
                  + (f"{len(results)} results" if not error else f"FAILED ({error[:80]})"),
                  "info" if not error else "failed")
        for rank, r in enumerate(results):
            r["_rank"] = rank
        return results

    batches = await asyncio.gather(*(run(s, q) for s, q in tasks))
    return [hit for batch in batches for hit in batch]


async def _score_relevance(state: ResearchState, candidates: list[dict]) -> None:
    """Screen candidates in batches of SCREEN_BATCH (parallel LLM calls),
    using short temporary ids within each batch. Sets relevance_score."""
    crit = state.get("criteria") or {}
    extra = f"\nInclusion criteria: {crit['notes']}" if crit.get("notes") else ""

    async def batch(items: list[dict]) -> int:
        listing = "\n\n".join(
            f"[C{i + 1}] {p['title']} ({p.get('year') or 'n.d.'})\n{(p.get('abstract') or '')[:600]}"
            for i, p in enumerate(items))
        scores: dict[str, float] = {}
        try:
            result = await llm_json_call(
                system_prompt=RELEVANCE_PROMPT,
                user_prompt=f"Research question: {state['query']}{extra}\n\nCandidates:\n{listing}")
            raw = result.get("scores", {})
            if isinstance(raw, list):                    # tolerate [{"id":..,"score":..}]
                raw = {str(x.get("id")): x.get("score", x.get("relevance_score")) for x in raw
                       if isinstance(x, dict)}
            for k, v in raw.items():
                try:
                    scores[str(k).strip().upper()] = float(v)
                except (TypeError, ValueError):
                    continue
        except LLMQuotaExhausted:
            raise
        except Exception as e:
            add_trace(state, "retrieval", "relevance_error",
                      f"Screening a batch failed ({e}); using neutral 0.5", "failed")
        for i, p in enumerate(items):
            p["relevance_score"] = max(0.0, min(1.0, scores.get(f"C{i + 1}", 0.5)))
        return len(scores)

    if not candidates:
        return
    chunks = [candidates[i:i + SCREEN_BATCH] for i in range(0, len(candidates), SCREEN_BATCH)]
    done = await asyncio.gather(*(batch(c) for c in chunks))
    add_trace(state, "retrieval", "relevance_scored",
              f"Screened {sum(done)}/{len(candidates)} candidates in {len(chunks)} batch(es)", "info")
