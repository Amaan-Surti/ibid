"""
arXiv connector — preprints in CS, physics, maths, statistics, quantitative
biology/finance and economics. arXiv asks for one request every 3 seconds.
"""

from __future__ import annotations
import re
import xml.etree.ElementTree as ET
from services.sources.base import Throttle, get, make_paper

BASE_URL = "https://export.arxiv.org/api/query"
_throttle = Throttle(3.0)
_NS = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}

_STOPWORDS = set("""a an and are as at be by does do for from how in into is it its of on or
the their to what when which while who why with vs versus effect effects impact role using
based study studies review""".split())


def to_arxiv_query(query: str, max_terms: int = 4) -> str:
    """arXiv's search is strict boolean; turn a natural keyword query into
    `all:"phrase" AND all:term` over its most informative terms."""
    phrases = re.findall(r'"([^"]+)"', query)
    rest = re.sub(r'"[^"]+"', " ", query)
    rest = re.sub(r"\b(AND|OR|NOT)\b|[()\[\]]", " ", rest)
    words = [w for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9\-]+", rest)
             if w.lower() not in _STOPWORDS]
    terms = [f'all:"{p}"' for p in phrases] + [f"all:{w}" for w in words]
    return " AND ".join(terms[:max_terms]) or f'all:"{query}"'


async def search(query: str, limit: int = 10) -> list[dict]:
    resp = await get(_throttle, BASE_URL, params={
        "search_query": to_arxiv_query(query),
        "max_results": limit,
        "sortBy": "relevance",
    })
    root = ET.fromstring(resp.text)
    return [_parse(e) for e in root.findall("a:entry", _NS)]


def _parse(e: ET.Element) -> dict:
    def text(path: str) -> str:
        el = e.find(path, _NS)
        return el.text if el is not None and el.text else ""

    abs_url = text("a:id")                                  # http://arxiv.org/abs/2401.01234v2
    arxiv_id = re.sub(r"v\d+$", "", abs_url.rsplit("/abs/", 1)[-1])
    pdf = next((l.get("href") for l in e.findall("a:link", _NS)
                if l.get("title") == "pdf"), None)
    published = text("a:published")
    return make_paper(
        source="arxiv",
        title=text("a:title"),
        abstract=text("a:summary"),
        year=int(published[:4]) if published[:4].isdigit() else None,
        doi=text("arxiv:doi") or f"10.48550/arxiv.{arxiv_id}",
        url=abs_url,
        authors=[a.findtext("a:name", "", _NS) for a in e.findall("a:author", _NS)],
        venue=text("arxiv:journal_ref") or "arXiv",
        oa_pdf_url=pdf,
        external_ids={"arxiv": arxiv_id},
    )
