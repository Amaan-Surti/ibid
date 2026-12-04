"""
Does a cited reference exist? Checked against three indexes — OpenAlex, Crossref
and Semantic Scholar — so a real paper missing from one (arXiv preprints, older
journal articles) is not counted as invented.

Three outcomes, because LLM citations fail in two different ways:
  exact     — a work with a closely matching title exists (≥ 0.85 similarity,
              allowing a dropped or added subtitle)
  garbled   — no title match, but a work by the same first author within a year
              has a similar title (≥ 0.6): a real paper cited with wrong details
  not_found — nothing plausible in any index: likely fabricated

The DOI is judged separately: correct if it resolves to a work whose title matches.
"""

from __future__ import annotations
import os
import re

from services.sources.base import Throttle, get, SourceError
from services.resolve import similar, first_surname, _ascii

_OA_KEY = os.getenv("OPENALEX_API_KEY", "")
_S2_KEY = os.getenv("S2_API_KEY", "")
_MAILTO = os.getenv("UNPAYWALL_EMAIL", "")
_oa = Throttle(0.15)
_cr = Throttle(0.3)
_s2 = Throttle(1.1 if _S2_KEY else 3.0)
_SELECT = "id,title,doi,publication_year,authorships"


def _cand(title, year, surnames, doi=None) -> dict:
    return {"title": title or "", "year": year, "surnames": {_ascii(s) for s in surnames if s}, "doi": doi}


async def _openalex(q: str) -> list[dict]:
    params = {"search": q, "per-page": 8, "select": _SELECT, **({"api_key": _OA_KEY} if _OA_KEY else {})}
    try:
        works = (await get(_oa, "https://api.openalex.org/works", params=params, attempts=3)).json().get("results", [])
    except (SourceError, ValueError):
        return []
    return [_cand(w.get("title"), w.get("publication_year"),
                  [((a.get("author") or {}).get("display_name") or "").split()[-1:][0]
                   for a in (w.get("authorships") or [])[:3]
                   if ((a.get("author") or {}).get("display_name") or "").split()],
                  w.get("doi")) for w in works]


async def _crossref(title: str, surname: str) -> list[dict]:
    params = {"query.bibliographic": f"{title} {surname}".strip(), "rows": 5,
              "select": "title,author,issued,DOI", **({"mailto": _MAILTO} if _MAILTO else {})}
    try:
        items = (await get(_cr, "https://api.crossref.org/works", params=params, attempts=3)).json()["message"]["items"]
    except (SourceError, ValueError, KeyError):
        return []
    out = []
    for it in items:
        parts = ((it.get("issued") or {}).get("date-parts") or [[None]])[0]
        out.append(_cand((it.get("title") or [""])[0], parts[0] if parts else None,
                         [a.get("family", "") for a in (it.get("author") or [])[:3]], it.get("DOI")))
    return out


async def _semantic_scholar(title: str) -> list[dict]:
    headers = {"x-api-key": _S2_KEY} if _S2_KEY else None
    try:
        resp = await get(_s2, "https://api.semanticscholar.org/graph/v1/paper/search/match",
                         params={"query": title[:300], "fields": "title,year,authors"}, headers=headers, attempts=3)
        data = resp.json().get("data", [])
    except (SourceError, ValueError):
        return []
    return [_cand(p.get("title"), p.get("year"),
                  [(a.get("name") or "").split()[-1:][0] for a in (p.get("authors") or [])[:3] if (a.get("name") or "").split()])
            for p in data]


async def _work_by_doi(doi: str) -> dict | None:
    doi = doi.lower().replace("https://doi.org/", "").strip()
    params = {"select": _SELECT, **({"api_key": _OA_KEY} if _OA_KEY else {})}
    try:
        return (await get(_oa, f"https://api.openalex.org/works/doi:{doi}", params=params, attempts=2)).json()
    except (SourceError, ValueError):
        return None


async def _none() -> list[dict]:
    return []


def _judge(title: str, year, surname: str, candidates: list[dict]):
    best, score, garbled = None, 0.0, None
    for c in candidates:
        s = similar(title, c["title"])
        if s > score:
            best, score = c, s
        same_year = year and c["year"] and abs(int(year) - int(c["year"])) <= 1
        if s >= 0.6 and surname and surname in c["surnames"] and same_year and (garbled is None or s > garbled[1]):
            garbled = (c, s)
    if score >= 0.85:
        return "exact", best, score
    if garbled:
        return "garbled", garbled[0], garbled[1]
    return "not_found", best, score


async def check(ref: dict) -> dict:
    """ref: {title, authors?, year?, doi?} → {status, exists, doi_ok, matched_title, similarity, index}."""
    title = ref.get("title") or ""
    year = ref.get("year")
    surname = first_surname(ref.get("authors"))

    doi_ok = None
    if ref.get("doi"):
        w = await _work_by_doi(ref["doi"])
        doi_ok = bool(w) and similar(title, w.get("title") or "") >= 0.85

    q = re.sub(r"[^\w\s]", " ", title)[:200]
    # Cheapest index first; stop as soon as one has an exact match.
    candidates: list[dict] = []
    status, best, score, index = "not_found", None, 0.0, None
    for name, fetch in (("OpenAlex", lambda: _openalex(q)),
                        ("OpenAlex", lambda: _openalex(f"{q} {surname}") if surname else _none()),
                        ("Crossref", lambda: _crossref(title, surname)),
                        ("Semantic Scholar", lambda: _semantic_scholar(title))):
        candidates += await fetch()
        status, best, score = _judge(title, year, surname, candidates)
        if status == "exact":
            index = name
            break
    return {"status": status, "exists": status != "not_found", "doi_ok": doi_ok, "index": index,
            "matched_title": (best or {}).get("title"), "similarity": round(score, 3)}
