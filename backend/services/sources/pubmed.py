"""
PubMed connector (NCBI E-utilities): esearch finds PMIDs for a query
(MeSH syntax supported), efetch returns title/abstract/authors/journal/DOI.
NCBI allows ~3 requests/second without a key.
"""

from __future__ import annotations
import xml.etree.ElementTree as ET
from services.sources.base import Throttle, get, make_paper

BASE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
_throttle = Throttle(0.34)


async def search(query: str, limit: int = 10) -> list[dict]:
    resp = await get(_throttle, f"{BASE_URL}/esearch.fcgi", params={
        "db": "pubmed", "term": query, "retmax": limit,
        "sort": "relevance", "retmode": "xml",
    })
    id_list = ET.fromstring(resp.text).find("IdList")
    pmids = [e.text for e in id_list.findall("Id") if e.text] if id_list is not None else []
    return await fetch(pmids)


async def fetch(pmids: list[str]) -> list[dict]:
    if not pmids:
        return []
    resp = await get(_throttle, f"{BASE_URL}/efetch.fcgi", params={
        "db": "pubmed", "id": ",".join(pmids), "retmode": "xml", "rettype": "abstract",
    })
    root = ET.fromstring(resp.text)
    papers = [_parse(a) for a in root.findall(".//PubmedArticle")]
    return [p for p in papers if p]


def _parse(article_elem: ET.Element) -> dict | None:
    medline = article_elem.find("MedlineCitation")
    article = medline.find("Article") if medline is not None else None
    if article is None:
        return None

    pmid = medline.findtext("PMID", "")

    parts = []
    for el in article.findall("Abstract/AbstractText"):
        label, text = el.get("Label", ""), _text(el)
        parts.append(f"{label}: {text}" if label else text)

    year = article.findtext("Journal/JournalIssue/PubDate/Year") or \
        (article.findtext("Journal/JournalIssue/PubDate/MedlineDate") or "")[:4]

    authors = []
    for a in article.findall("AuthorList/Author"):
        name = " ".join(filter(None, [a.findtext("ForeName"), a.findtext("LastName")]))
        authors.append(name or a.findtext("CollectiveName"))

    doi = next((i.text for i in article_elem.findall("PubmedData/ArticleIdList/ArticleId")
                if i.get("IdType") == "doi"), None)
    pmcid = next((i.text for i in article_elem.findall("PubmedData/ArticleIdList/ArticleId")
                  if i.get("IdType") == "pmc"), None)

    title_el = article.find("ArticleTitle")
    return make_paper(
        source="pubmed",
        title=_text(title_el) if title_el is not None else "",
        abstract=" ".join(parts),
        year=int(year) if year.isdigit() else None,
        doi=doi,
        url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
        authors=authors,
        venue=article.findtext("Journal/Title"),
        external_ids={"pmid": pmid, "pmcid": pmcid},
    )


def _text(elem: ET.Element) -> str:
    """All text inside an element, including nested markup like <i>."""
    return "".join(elem.itertext()).strip()
