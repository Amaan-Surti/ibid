"""
OpenAlex connector — ~250M works across every discipline.
Free API key gives $1/day of usage; one search costs ~$0.001.
"""

from __future__ import annotations
import os
from services.sources.base import Throttle, get, make_paper

BASE_URL = "https://api.openalex.org/works"
_API_KEY = os.getenv("OPENALEX_API_KEY", "")
_throttle = Throttle(0.15)

_SELECT = ",".join([
    "id", "doi", "title", "publication_year", "authorships", "primary_location",
    "cited_by_count", "abstract_inverted_index", "open_access", "ids", "type",
])


async def search(query: str, limit: int = 10) -> list[dict]:
    # Title+abstract search avoids full-text keyword noise. Commas separate
    # filters in OpenAlex syntax, so they can't appear inside the query.
    q = query.replace(",", " ")
    params = {
        "filter": f"title_and_abstract.search:{q},has_abstract:true",
        "per-page": limit,
        "select": _SELECT,
    }
    if _API_KEY:
        params["api_key"] = _API_KEY
    resp = await get(_throttle, BASE_URL, params=params)
    return [_parse(w) for w in resp.json().get("results", [])]


def _parse(w: dict) -> dict:
    loc = w.get("primary_location") or {}
    src = loc.get("source") or {}
    ids = w.get("ids") or {}
    oa = w.get("open_access") or {}
    return make_paper(
        source="openalex",
        title=w.get("title") or "",
        abstract=_abstract(w.get("abstract_inverted_index")),
        year=w.get("publication_year"),
        doi=w.get("doi"),
        url=loc.get("landing_page_url") or w.get("doi") or w.get("id"),
        authors=[(a.get("author") or {}).get("display_name") for a in (w.get("authorships") or [])],
        venue=src.get("display_name"),
        citation_count=w.get("cited_by_count"),
        oa_pdf_url=oa.get("oa_url") if oa.get("is_oa") else None,
        external_ids={
            "openalex": (w.get("id") or "").rsplit("/", 1)[-1],
            "pmid": (ids.get("pmid") or "").rsplit("/", 1)[-1],
        },
    )


def _abstract(inverted: dict | None) -> str:
    """OpenAlex stores abstracts as {word: [positions]}; rebuild the text."""
    if not inverted:
        return ""
    positions = [(pos, word) for word, poss in inverted.items() for pos in poss]
    return " ".join(word for _, word in sorted(positions))
