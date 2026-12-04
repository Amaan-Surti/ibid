"""
Citation searching ("snowballing"): find papers through the citation links of
papers already in the project.

  backward — the works a seed paper cites (OpenAlex `referenced_works`)
  forward  — the works that cite a seed paper (OpenAlex `cites:` filter)

Candidates linked to several seeds rank first. They are screened against the
research question like any search result and counted under "other methods:
citation searching" in the PRISMA diagram.
"""

from __future__ import annotations
import os
import asyncio
from collections import Counter

from state import ResearchState, add_trace
from services import library
from services.sources import openalex
from services.sources.base import Throttle, get, SourceError
from agents.retrieval import screen_and_include, preset

_KEY = os.getenv("OPENALEX_API_KEY", "")
_t = Throttle(0.15)


def _params(extra: dict) -> dict:
    return {**extra, **({"api_key": _KEY} if _KEY else {})}


async def _work_id(paper: dict) -> str | None:
    oid = (paper.get("external_ids") or {}).get("openalex")
    if oid:
        return oid
    if paper.get("doi"):
        try:
            w = (await get(_t, f"https://api.openalex.org/works/doi:{paper['doi']}",
                           params=_params({"select": "id"}), attempts=2)).json()
            return (w.get("id") or "").rsplit("/", 1)[-1] or None
        except (SourceError, ValueError):
            return None
    return None


async def _links(wid: str, direction: str, per_seed: int) -> list[str]:
    out = []
    try:
        if direction in ("backward", "both"):
            w = (await get(_t, f"https://api.openalex.org/works/{wid}",
                           params=_params({"select": "referenced_works"}), attempts=2)).json()
            out += [r.rsplit("/", 1)[-1] for r in (w.get("referenced_works") or [])[:per_seed]]
        if direction in ("forward", "both"):
            res = (await get(_t, "https://api.openalex.org/works",
                             params=_params({"filter": f"cites:{wid}", "per-page": per_seed,
                                             "sort": "cited_by_count:desc", "select": "id"}), attempts=2)).json()
            out += [r["id"].rsplit("/", 1)[-1] for r in res.get("results") or []]
    except (SourceError, ValueError, KeyError):
        pass
    return out


async def _fetch(ids: list[str]) -> list[dict]:
    out = []
    for i in range(0, len(ids), 50):
        chunk = ids[i:i + 50]
        try:
            res = (await get(_t, "https://api.openalex.org/works",
                             params=_params({"filter": "openalex_id:" + "|".join(chunk), "per-page": 50,
                                             "select": openalex._SELECT}), attempts=2)).json()
            out += [openalex._parse(w) for w in res.get("results") or []]
        except (SourceError, ValueError):
            continue
    return out


async def snowball(state: ResearchState, seed_ids: list[str] | None = None, direction: str = "both",
                   max_new: int = 15, per_seed: int = 40) -> list[str]:
    """Returns the ids of newly included papers."""
    library.ensure(state)
    seeds = [p for p in state["papers"] if not seed_ids or p["id"] in seed_ids][:25]
    add_trace(state, "snowball", "started", f"Following citations from {len(seeds)} paper(s) ({direction})", "started")
    wids = [w for w in await asyncio.gather(*(_work_id(p) for p in seeds)) if w]
    links = await asyncio.gather(*(_links(w, direction, per_seed) for w in wids))
    counts = Counter(i for lst in links for i in set(lst) if i not in set(wids))
    ranked = [i for i, _ in counts.most_common(300)]
    hits = await _fetch(ranked)
    order = {i: n for n, i in enumerate(ranked)}
    for h in hits:
        h["_rank"] = order.get(h["external_ids"].get("openalex"), 999)
        h["sources"] = ["openalex"]
    before = {p["id"] for p in state["papers"]}
    search = library.new_search(state, "snowball", "Citation searching", [f"{direction} citations of {len(wids)} papers"], ["openalex"])
    search["by_source"] = {"openalex": len(hits)}
    await screen_and_include(state, search, hits, origin="other", origin_detail="Citation searching",
                             screen_limit=max(40, max_new * 4), include_limit=max_new,
                             per_team=preset(state)["per_team"])
    new = [p["id"] for p in state["papers"] if p["id"] not in before]
    add_trace(state, "snowball", "completed",
              f"{len(hits)} linked papers found, {len(new)} included after screening", "completed")
    return new
