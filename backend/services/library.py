"""
The project's paper ledger.

`state["library"]` holds every record a project has ever identified — from a
database search, a citation search, the researcher's own manuscript or a paper
they added by hand — together with what happened to it:

  status     included | excluded
  stage      where it was excluded: identification | screening | eligibility
  reason     why, in words a methods section can use
  decided_by ai | user

`state["papers"]` stays the included subset (with citation keys), so every
agent works unchanged. `state["searches"]` records each search event. The
PRISMA diagram is computed from these two lists (services/prisma.py), never
stored, so it always matches the library.
"""

from __future__ import annotations
from datetime import datetime
from typing import Optional

from state import ResearchState, PaperRecord
from services.sources.merge import title_key, citation_key, _fuzzy_match

PAPER_FIELDS = ("title", "abstract", "year", "source", "sources", "doi", "url", "authors",
                "venue", "citation_count", "oa_pdf_url", "external_ids", "relevance_score")

# Labels used in the PRISMA diagram and the library table.
SOURCE_LABELS = {"openalex": "OpenAlex", "semantic_scholar": "Semantic Scholar", "arxiv": "arXiv",
                 "pubmed": "PubMed", "europepmc": "Europe PMC"}


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def ensure(state: ResearchState) -> ResearchState:
    """Give a state (possibly saved before projects existed) every project field."""
    state.setdefault("title", "")
    state.setdefault("review_size", "quick")
    state.setdefault("criteria", {})
    state.setdefault("stale", {})
    state.setdefault("library_job", None)
    if "library" not in state:
        _backfill(state)
    state.setdefault("searches", [])
    return state


def _backfill(state: ResearchState) -> None:
    """Older runs only kept the included papers and aggregate screening counts:
    rebuild a library from those, with the counts kept on the search."""
    log = state.get("search_log") or []
    by_source: dict[str, int] = {}
    for e in log:
        by_source[e["source"]] = by_source.get(e["source"], 0) + e["hits"]
    sc = state.get("screening") or {}
    included = len(state["papers"])
    if not log and not sc:                  # the earliest runs kept no search record at all
        for p in state["papers"]:
            src = p.get("source") or "pubmed"
            by_source[src] = by_source.get(src, 0) + 1
    legacy = {}
    if sc:
        # Runs where the critic sent retrieval back logged every round's hits
        # but kept counts for the last round only: count the difference as
        # duplicates/earlier rounds so the totals still add up.
        identified = max(sc["identified"], sum(by_source.values()))
        legacy = {
            "duplicates": identified - sc["unique"],
            "no_abstract": sc["no_abstract"],
            "below_limit": max(0, sc["unique"] - sc["no_abstract"] - sc["screened"]),
            "excluded_screening": sc["below_threshold"],
            "excluded_eligibility": max(0, sc["screened"] - sc["below_threshold"] - included),
        }
    state["searches"] = [{
        "id": "s1", "kind": "initial", "label": "Initial search", "created_at": state["agent_trace"][0]["timestamp"][:19]
        if state.get("agent_trace") else _now(),
        "queries": list(dict.fromkeys(e["query"] for e in log)),
        "sources": list(by_source), "by_source": by_source,
        "duplicates": legacy.get("duplicates", 0), "legacy": legacy,
    }] if by_source or sc else []
    state["library"] = []
    for i, p in enumerate(state["papers"], 1):
        state["library"].append(_entry(p, f"L{i}", "database", "", "s1", "included", None, None, "ai", p["id"]))


def _entry(p: dict, lid: str, origin: str, origin_detail: str, search_id: Optional[str],
           status: str, stage: Optional[str], reason: Optional[str], by: str, paper_id: str = "") -> dict:
    e = {k: p.get(k) for k in PAPER_FIELDS}
    e.update(lid=lid, paper_id=paper_id, origin=origin, origin_detail=origin_detail,
             search_id=search_id, status=status, stage=stage, reason=reason,
             decided_by=by, added_at=_now(), _rank=p.get("_rank", 99))
    e["sources"] = list(e.get("sources") or [])
    e["external_ids"] = dict(e.get("external_ids") or {})
    e["authors"] = list(e.get("authors") or [])
    return e


def new_search(state: ResearchState, kind: str, label: str, queries: list[str], sources: list[str]) -> dict:
    s = {"id": f"s{len(state['searches']) + 1}", "kind": kind, "label": label, "created_at": _now(),
         "queries": queries, "sources": sources, "by_source": {}, "duplicates": 0,
         "screened": 0, "included": 0}
    state["searches"].append(s)
    return s


def find(state: ResearchState, p: dict) -> Optional[dict]:
    """The library entry that is the same paper as `p` (DOI, title or fuzzy match)."""
    lib = state["library"]
    if p.get("doi"):
        for e in lib:
            if e.get("doi") == p["doi"]:
                return e
    tkey = title_key(p.get("title") or "")
    if len(tkey) > 20:
        for e in lib:
            if title_key(e.get("title") or "") == tkey:
                return e
    if p.get("authors"):
        idx = _fuzzy_match(lib, {"authors": p["authors"], "year": p.get("year") or 0, "title": p["title"]}, tkey)
        if idx is not None:
            return lib[idx]
    return None


def add_records(state: ResearchState, records: list[dict], *, origin: str, origin_detail: str,
                search: Optional[dict]) -> tuple[list[dict], list[dict]]:
    """Add already-deduplicated records. Returns (new entries, records that were
    already in the library). New entries start as excluded-at-identification
    placeholders; the caller decides their fate."""
    new, dupes = [], []
    n = len(state["library"])
    for p in records:
        if find(state, p):
            dupes.append(p)
            continue
        n += 1
        e = _entry(p, f"L{n}", origin, origin_detail, search["id"] if search else None,
                   "excluded", "identification", "pending", "ai")
        state["library"].append(e)
        new.append(e)
    if search is not None:
        search["duplicates"] = search.get("duplicates", 0) + len(dupes)
    return new, dupes


def get(state: ResearchState, lid: str) -> Optional[dict]:
    return next((e for e in state["library"] if e["lid"] == lid), None)


def by_paper(state: ResearchState, paper_id: str) -> Optional[dict]:
    return next((e for e in state["library"] if e.get("paper_id") == paper_id), None)


def exclude(state: ResearchState, entry: dict, stage: str, reason: str, by: str = "ai") -> None:
    entry.update(status="excluded", stage=stage, reason=reason, decided_by=by)
    pid = entry.get("paper_id")
    if pid:
        state["papers"] = [p for p in state["papers"] if p["id"] != pid]
        state["extractions"] = [e for e in state["extractions"] if e["paper_id"] != pid]
        entry["paper_id"] = ""
        state["stale"]["synthesis"] = bool(state.get("synthesis"))
        state["stale"]["draft"] = bool(state.get("draft"))


def include(state: ResearchState, entry: dict, by: str = "ai", reason: Optional[str] = None) -> PaperRecord:
    """Move an entry into the included set and give it a citation key."""
    if entry["status"] == "included" and entry.get("paper_id"):
        return next(p for p in state["papers"] if p["id"] == entry["paper_id"])
    taken = {p["id"] for p in state["papers"]} | {e["paper_id"] for e in state["library"] if e.get("paper_id")}
    paper = {k: entry.get(k) for k in PAPER_FIELDS}
    paper["sources"] = list(paper["sources"] or [])
    paper["authors"] = list(paper["authors"] or [])
    paper["external_ids"] = dict(paper["external_ids"] or {})
    paper["abstract"] = paper["abstract"] or ""
    paper["year"] = paper["year"] or 0
    paper["relevance_score"] = paper["relevance_score"] or 0.0
    paper["id"] = citation_key(paper, taken)
    rec = PaperRecord(**paper)
    state["papers"].append(rec)
    entry.update(status="included", stage=None, reason=reason, decided_by=by, paper_id=rec["id"])
    if state.get("synthesis"):
        state["stale"]["synthesis"] = True
    return rec


def user_chosen(state: ResearchState) -> set[str]:
    """Paper ids the researcher included themselves."""
    return {e["paper_id"] for e in state.get("library") or []
            if e.get("paper_id") and e.get("status") == "included" and e.get("decided_by") == "user"}


def light(entry: dict) -> dict:
    """An entry without its abstract, for listing (libraries can hold 1000+ records)."""
    return {k: v for k, v in entry.items() if k not in ("abstract", "_rank", "external_ids")}
