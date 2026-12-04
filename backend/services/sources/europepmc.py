"""
Europe PMC connector — biomedical literature including MEDLINE, PMC
open-access full text and preprints (bioRxiv/medRxiv), with citation counts.
"""

from __future__ import annotations
from services.sources.base import Throttle, get, make_paper

BASE_URL = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
_throttle = Throttle(0.2)


async def search(query: str, limit: int = 10) -> list[dict]:
    resp = await get(_throttle, BASE_URL, params={
        # Title/abstract only: the default also matches full text, which
        # ranks papers that merely mention the topic in passing.
        "query": f"(TITLE:({query}) OR ABSTRACT:({query})) AND HAS_ABSTRACT:Y",
        "format": "json",
        "resultType": "core",
        "pageSize": limit,
    })
    results = (resp.json().get("resultList") or {}).get("result", [])
    return [_parse(r) for r in results]


def _parse(r: dict) -> dict:
    journal = ((r.get("journalInfo") or {}).get("journal") or {}).get("title")
    pdf = next((u.get("url") for u in ((r.get("fullTextUrlList") or {}).get("fullTextUrl") or [])
                if u.get("documentStyle") == "pdf" and u.get("availabilityCode") == "OA"), None)
    authors = [a.get("fullName") for a in ((r.get("authorList") or {}).get("author") or [])]
    is_preprint = r.get("source") == "PPR"
    return make_paper(
        source="europepmc",
        title=r.get("title") or "",
        abstract=r.get("abstractText") or "",
        year=int(r["pubYear"]) if str(r.get("pubYear", "")).isdigit() else None,
        doi=r.get("doi"),
        url=f"https://europepmc.org/article/{r.get('source')}/{r.get('id')}",
        authors=authors,
        venue=journal or ("Preprint" if is_preprint else None),
        citation_count=r.get("citedByCount"),
        oa_pdf_url=pdf,
        external_ids={"pmid": r.get("pmid"), "pmcid": r.get("pmcid")},
    )
