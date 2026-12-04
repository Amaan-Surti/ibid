"""
Semantic Scholar connector — ~200M papers with abstracts, TLDRs and
citation counts. The API key allows 1 request/second, so requests are
spaced 1.1s apart.
"""

from __future__ import annotations
import os
from services.sources.base import Throttle, get, make_paper

BASE_URL = "https://api.semanticscholar.org/graph/v1/paper/search"
_API_KEY = os.getenv("S2_API_KEY", "")
_throttle = Throttle(1.1 if _API_KEY else 3.0)

_FIELDS = ",".join([
    "title", "abstract", "year", "authors", "venue", "externalIds",
    "citationCount", "openAccessPdf", "url", "tldr",
])


async def search(query: str, limit: int = 10) -> list[dict]:
    headers = {"x-api-key": _API_KEY} if _API_KEY else None
    resp = await get(_throttle, BASE_URL,
                     params={"query": query, "limit": limit, "fields": _FIELDS},
                     headers=headers)
    return [_parse(p) for p in resp.json().get("data", []) or []]


def _parse(p: dict) -> dict:
    ext = p.get("externalIds") or {}
    pdf = p.get("openAccessPdf") or {}
    # Some publishers withhold abstracts from S2; those papers keep an empty
    # abstract here and get one from another source during dedup, or are dropped.
    return make_paper(
        source="semantic_scholar",
        title=p.get("title") or "",
        abstract=p.get("abstract") or "",
        year=p.get("year"),
        # arXiv-only papers have no publisher DOI in S2, but every arXiv paper
        # has a DataCite DOI and a predictable PDF URL.
        doi=ext.get("DOI") or (f"10.48550/arxiv.{ext['ArXiv']}" if ext.get("ArXiv") else None),
        url=p.get("url"),
        authors=[a.get("name") for a in (p.get("authors") or [])],
        venue=p.get("venue"),
        citation_count=p.get("citationCount"),
        oa_pdf_url=pdf.get("url") or (f"https://arxiv.org/pdf/{ext['ArXiv']}" if ext.get("ArXiv") else None),
        external_ids={
            "s2": p.get("paperId"),
            "pmid": ext.get("PubMed"),
            "arxiv": ext.get("ArXiv"),
        },
    )
