"""
Full text: find a legal open-access PDF, read it, and pick the passages that
matter for a question.

Sources, in order (legal open access only — never shadow libraries):
  1. the OA PDF link a search source already gave us (OpenAlex / S2 / arXiv)
  2. Unpaywall by DOI (author manuscripts in repositories, OA publisher copies)
  3. arXiv's PDF for papers with an arXiv id
  4. Europe PMC's rendering of PMC open-access articles

A downloaded or uploaded PDF must look like the paper we think it is (title
check) before its text is used as evidence.
"""

from __future__ import annotations
import os
import re
import math
from collections import Counter
from typing import Optional

import httpx

from services.sources.base import Throttle, get, SourceError

UNPAYWALL_EMAIL = os.getenv("UNPAYWALL_EMAIL", "")
MAX_PDF_BYTES = 30 * 1024 * 1024
_unpaywall = Throttle(0.2)
_HEADERS = {"User-Agent": f"Ibid/0.4 (academic research assistant; mailto:{UNPAYWALL_EMAIL or 'n/a'})"}


# ──────────────────────────────────────────────
# Finding and downloading
# ──────────────────────────────────────────────

async def candidate_urls(paper: dict) -> list[str]:
    urls: list[str] = []
    if paper.get("oa_pdf_url"):
        urls.append(paper["oa_pdf_url"])
    if paper.get("doi") and UNPAYWALL_EMAIL and not paper["doi"].startswith("10.48550/"):
        try:
            resp = await get(_unpaywall, f"https://api.unpaywall.org/v2/{paper['doi']}",
                             params={"email": UNPAYWALL_EMAIL}, attempts=2)
            data = resp.json()
            locs = [data.get("best_oa_location")] + (data.get("oa_locations") or [])
            for loc in locs:
                if loc and loc.get("url_for_pdf"):
                    urls.append(loc["url_for_pdf"])
        except (SourceError, ValueError):
            pass
    ext = paper.get("external_ids") or {}
    if ext.get("arxiv"):
        urls.append(f"https://arxiv.org/pdf/{ext['arxiv']}")
    if ext.get("pmcid"):
        urls.append(f"https://europepmc.org/articles/{ext['pmcid']}?pdf=render")
    return list(dict.fromkeys(urls))          # de-duplicate, keep order


async def download_pdf(url: str) -> bytes:
    async with httpx.AsyncClient(timeout=httpx.Timeout(40, connect=10), follow_redirects=True,
                                 headers=_HEADERS) as client:
        async with client.stream("GET", url) as resp:
            if resp.status_code != 200:
                raise SourceError(f"HTTP {resp.status_code}")
            chunks, size = [], 0
            async for chunk in resp.aiter_bytes():
                size += len(chunk)
                if size > MAX_PDF_BYTES:
                    raise SourceError("PDF larger than 30 MB")
                chunks.append(chunk)
    data = b"".join(chunks)
    if not data.startswith(b"%PDF"):
        raise SourceError("not a PDF (publisher page or login wall)")
    return data


_epmc = Throttle(0.2)
EPMC = "https://www.ebi.ac.uk/europepmc/webservices/rest"


async def europepmc_fulltext(paper: dict) -> Optional[tuple[list[str], str]]:
    """Open-access full text from Europe PMC's official API (structured XML, no
    PDF needed). Returns (sections-as-pages, url) or None."""
    import xml.etree.ElementTree as ET
    pmcid = (paper.get("external_ids") or {}).get("pmcid")
    if not pmcid and paper.get("doi"):
        try:
            resp = await get(_epmc, f"{EPMC}/search", params={
                "query": f'DOI:"{paper["doi"]}"', "format": "json", "resultType": "lite"}, attempts=2)
            hits = (resp.json().get("resultList") or {}).get("result") or []
            hit = next((h for h in hits if h.get("pmcid") and h.get("isOpenAccess") == "Y"), None)
            pmcid = hit and hit["pmcid"]
        except (SourceError, ValueError):
            return None
    if not pmcid:
        return None
    try:
        resp = await get(_epmc, f"{EPMC}/{pmcid}/fullTextXML", attempts=2)
        root = ET.fromstring(resp.content)
    except (SourceError, ET.ParseError):
        return None
    body = root.find(".//body")
    if body is None:
        return None
    sections = []
    for sec in body.findall("./sec") or [body]:
        text = "\n".join(" ".join("".join(p.itertext()).split()) for p in sec.iter("p"))
        title = sec.findtext("title") or ""
        if text.strip():
            sections.append((title + "\n" + text).strip())
    if sum(len(s) for s in sections) < 500:
        return None
    return sections, f"https://europepmc.org/article/PMC/{pmcid}"


# ──────────────────────────────────────────────
# Reading
# ──────────────────────────────────────────────

def pdf_pages(data: bytes) -> list[str]:
    import pymupdf
    pages = []
    with pymupdf.open(stream=data, filetype="pdf") as doc:
        for page in doc:
            text = page.get_text("text")
            text = re.sub(r"-\n(?=[a-z])", "", text)       # re-join hyphenated words
            text = re.sub(r"[ \t]*\n[ \t]*", "\n", text)
            pages.append(text.strip())
    if sum(len(p) for p in pages) < 500:
        raise SourceError("the PDF has no extractable text (scanned images?)")
    return pages


def pdf_title(data: bytes) -> str:
    """The title stored in the PDF's metadata ("" if none or junk like a file name)."""
    import pymupdf
    try:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            title = (doc.metadata or {}).get("title") or ""
    except Exception:
        return ""
    return "" if re.search(r"\.(docx?|pdf|tex)$|^untitled|^microsoft", title, re.I) else title.strip()


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def looks_like(pages: list[str], title: str) -> bool:
    """Is this PDF the paper with this title? Checks the first two pages."""
    head = _norm(" ".join(pages[:2]))
    t = _norm(title)
    if len(t) >= 20 and t[:60] in head:
        return True
    words = [w for w in re.findall(r"[a-z]{4,}", title.lower())]
    if not words:
        return False
    head_words = set(re.findall(r"[a-z]{4,}", " ".join(pages[:2]).lower()))
    return sum(w in head_words for w in words) / len(words) >= 0.8


# ──────────────────────────────────────────────
# Passages
# ──────────────────────────────────────────────

_STOP = set("""about above after again against also among because been before being between both
could does doing during each from further have having into itself more most other ought same
should some such than that their them then there these they this those through under until very
what when where which while whom will with would your were was are is the and for not but
study studies paper results result using used based""".split())

_REFS = re.compile(r"^\s*(references|bibliography|literature cited|acknowledg(e)?ments)\s*$", re.I | re.M)


def chunks(pages: list[str], size: int = 1200) -> list[dict]:
    """Split the body (references dropped) into ~size-char passages, keeping page numbers."""
    out: list[dict] = []
    for i, page in enumerate(pages):
        m = _REFS.search(page)
        body = page[:m.start()] if m and i > 0 else page
        paras = [p.strip().replace("\n", " ") for p in re.split(r"\n(?=[A-Z0-9•])", body) if p.strip()]
        buf = ""
        for para in paras:
            if len(buf) + len(para) > size and buf:
                out.append({"page": i + 1, "text": buf.strip()})
                buf = ""
            buf += " " + para
        if buf.strip():
            out.append({"page": i + 1, "text": buf.strip()})
        if m and i > 0:
            break                                         # nothing after the references
    return [c for c in out if len(c["text"]) > 200]


def _terms(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z][a-z\-]{3,}", text.lower()) if w not in _STOP]


def rank(passages: list[dict], query: str, k: int = 6) -> list[dict]:
    """Lexical relevance (BM25-style idf weighting) of each passage to the query."""
    if not passages:
        return []
    docs = [Counter(_terms(p["text"])) for p in passages]
    n = len(docs)
    df = Counter(t for d in docs for t in d)
    q = set(_terms(query))
    scored = []
    for p, d in zip(passages, docs):
        length = sum(d.values()) or 1
        s = sum(math.log(1 + n / df[t]) * (d[t] * 2.2) / (d[t] + 1.2 * (0.25 + 0.75 * length / 180))
                for t in q if t in d)
        scored.append((s, p))
    scored.sort(key=lambda x: -x[0])
    return [p for s, p in scored[:k] if s > 0]


def passage_with(quote: str, passages: list[dict]) -> Optional[dict]:
    """The passage containing a quote (same matching as quote verification)."""
    from agents.extraction import quote_in_text
    for p in passages:
        if quote_in_text(quote, p["text"]):
            return p
    return None
