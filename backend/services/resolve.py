"""
Turn what a researcher has — a DOI, a title, a pasted reference list, BibTeX,
RIS or a PDF — into full paper records (title, authors, year, venue, abstract).

Looked up in OpenAlex first (it has abstracts), then Semantic Scholar, then
Crossref (best at matching messy reference strings). A title only counts as
a match at ≥ 0.85 similarity, allowing a dropped or added subtitle, so a
reference is never silently swapped for a different paper.
"""

from __future__ import annotations
import os
import re
import asyncio
import unicodedata
from difflib import SequenceMatcher
from typing import Optional

from services.sources.base import Throttle, get, SourceError, make_paper, normalise_doi
from services.sources import openalex, semantic_scholar

_OA_KEY = os.getenv("OPENALEX_API_KEY", "")
_S2_KEY = os.getenv("S2_API_KEY", "")
_MAILTO = os.getenv("UNPAYWALL_EMAIL", "")
_oa = Throttle(0.15)
_cr = Throttle(0.3)
_s2 = Throttle(1.1 if _S2_KEY else 3.0)

DOI_RE = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>,;]+[^\s\"<>,;.)\]])", re.I)


# ──────────────────────────────────────────────
# Matching helpers (also used by eval/refcheck.py)
# ──────────────────────────────────────────────

def _ascii(s: str) -> str:
    return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()


def _norm(s: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", _ascii(s)).split())


def similar(a: str, b: str) -> float:
    na, nb = _norm(a), _norm(b)
    if not na or not nb:
        return 0.0
    full = SequenceMatcher(None, na, nb).ratio()
    # A citation often drops or adds a subtitle: compare the shorter title with
    # the same-length start of the longer one, too.
    short, long_ = sorted((na, nb), key=len)
    head = SequenceMatcher(None, short, long_[:len(short)]).ratio() if len(short) > 25 else 0
    return max(full, head)


def first_surname(authors) -> str:
    """'Asai, Akari; Wu, Z.' / 'Lin, B., & Li, X.' / 'Evan Mallen, Akari Asai' → surname."""
    if isinstance(authors, list):
        authors = authors[0] if authors else ""
    first = re.split(r";|&| and ", str(authors or ""))[0]
    chunk = first.split(",")[0].strip()
    tokens = [t for t in re.split(r"[\s.]+", chunk) if len(t) > 1]
    if not tokens:
        return ""
    # one token before the comma is a surname ("Lin, B."); several are "First Last"
    return _ascii(tokens[0] if len(tokens) == 1 else tokens[-1])


# ──────────────────────────────────────────────
# Lookups
# ──────────────────────────────────────────────

_OA_SELECT = ",".join(["id", "doi", "title", "publication_year", "authorships", "primary_location",
                       "cited_by_count", "abstract_inverted_index", "open_access", "ids", "type",
                       "referenced_works"])


async def openalex_by_doi(doi: str) -> Optional[dict]:
    params = {"select": _OA_SELECT, **({"api_key": _OA_KEY} if _OA_KEY else {})}
    try:
        w = (await get(_oa, f"https://api.openalex.org/works/doi:{doi}", params=params, attempts=2)).json()
    except (SourceError, ValueError):
        return None
    return openalex._parse(w) if w.get("title") else None


async def openalex_by_title(title: str) -> Optional[dict]:
    q = re.sub(r"[^\w\s]", " ", title)[:200]
    params = {"search": q, "per-page": 10, "select": _OA_SELECT, **({"api_key": _OA_KEY} if _OA_KEY else {})}
    try:
        works = (await get(_oa, "https://api.openalex.org/works", params=params, attempts=2)).json().get("results", [])
    except (SourceError, ValueError):
        return None
    # Closest title first; among equally close ones, the most cited (the
    # journal version rather than a reprint or a paper riffing on the title).
    best = max(works, key=lambda w: (round(similar(title, w.get("title") or ""), 2), w.get("cited_by_count") or 0),
               default=None)
    return openalex._parse(best) if best and similar(title, best.get("title") or "") >= 0.85 else None


async def by_title(title: str) -> Optional[dict]:
    """OpenAlex, and Semantic Scholar too unless OpenAlex matched near-exactly."""
    oa = await openalex_by_title(title)
    if oa and similar(title, oa["title"]) >= 0.97:
        return oa
    s2 = await s2_lookup(title=title)
    if s2 and (not oa or similar(title, s2["title"]) > similar(title, oa["title"])):
        return s2
    return oa


async def s2_lookup(doi: Optional[str] = None, title: Optional[str] = None) -> Optional[dict]:
    headers = {"x-api-key": _S2_KEY} if _S2_KEY else None
    fields = semantic_scholar._FIELDS
    try:
        if doi:
            p = (await get(_s2, f"https://api.semanticscholar.org/graph/v1/paper/DOI:{doi}",
                           params={"fields": fields}, headers=headers, attempts=2)).json()
        else:
            data = (await get(_s2, "https://api.semanticscholar.org/graph/v1/paper/search/match",
                              params={"query": title[:300], "fields": fields}, headers=headers,
                              attempts=2)).json().get("data") or []
            p = data[0] if data else None
            if p and similar(title, p.get("title") or "") < 0.85:
                p = None
    except (SourceError, ValueError):
        return None
    return semantic_scholar._parse(p) if p and p.get("title") else None


async def crossref_match(text: str) -> Optional[dict]:
    """Best Crossref match for a free-text reference. Returns {doi, title, score}."""
    params = {"query.bibliographic": text[:500], "rows": 3, "select": "title,DOI,author,issued,score",
              **({"mailto": _MAILTO} if _MAILTO else {})}
    try:
        items = (await get(_cr, "https://api.crossref.org/works", params=params, attempts=2)).json()["message"]["items"]
    except (SourceError, ValueError, KeyError):
        return None
    for it in items:
        title = (it.get("title") or [""])[0]
        # The reference text should contain (most of) the matched title.
        if title and (similar(title, text) >= 0.85 or _norm(title) in _norm(text)
                      or SequenceMatcher(None, _norm(title), _norm(text)).find_longest_match().size >= 0.8 * len(_norm(title))):
            return {"doi": it.get("DOI"), "title": title}
    return None


async def resolve(item: dict) -> Optional[dict]:
    """item: {doi?, title?, raw?} → a paper record (make_paper shape) or None."""
    doi = normalise_doi(item.get("doi")) if item.get("doi") else None
    title = (item.get("title") or "").strip()
    raw = (item.get("raw") or "").strip()
    paper = None
    if not doi and not title and raw:
        m = DOI_RE.search(raw)
        if m:
            doi = normalise_doi(m.group(1))
        else:
            # A line with no year or author initials is probably a bare title.
            if len(raw) < 250 and not re.search(r"\b(19|20)\d{2}\b|\b[A-Z]\.\s", raw):
                paper = await by_title(raw)
            if not paper:
                hit = await crossref_match(raw)
                if hit:
                    doi, title = normalise_doi(hit["doi"]), hit["title"]
    if doi and not paper:
        paper = await openalex_by_doi(doi) or await s2_lookup(doi=doi)
    if not paper and title:
        paper = await by_title(title)
    if paper and len(paper.get("abstract") or "") < 100 and paper.get("doi"):
        alt = await s2_lookup(doi=paper["doi"])          # some publishers only give S2 the abstract
        if alt and len(alt.get("abstract") or "") > len(paper.get("abstract") or ""):
            paper["abstract"] = alt["abstract"]
    return paper


async def resolve_many(items: list[dict], concurrency: int = 4) -> list[tuple[dict, Optional[dict]]]:
    sem = asyncio.Semaphore(concurrency)

    async def one(it):
        async with sem:
            try:
                return it, await resolve(it)
            except Exception:
                return it, None

    return await asyncio.gather(*(one(it) for it in items))


# ──────────────────────────────────────────────
# Parsing what researchers paste
# ──────────────────────────────────────────────

def parse_citations(text: str) -> list[dict]:
    """BibTeX, RIS, or one reference/DOI per line (numbering allowed)."""
    text = (text or "").strip()
    if not text:
        return []
    if re.search(r"@\w+\s*\{", text):
        return _bibtex(text)
    if re.search(r"^TY\s+-", text, re.M):
        return _ris(text)
    items = []
    for block in _reference_blocks(text):
        m = DOI_RE.search(block)
        items.append({"raw": block, "doi": m.group(1) if m else None})
    return items


def _reference_blocks(text: str) -> list[str]:
    """Blank-line separated, numbered ([1], 1., 1)) or one reference per line."""
    numbered = re.compile(r"^\s*(\[\d+\]|\d+[.)])\s+")
    lines = text.splitlines()
    if re.search(r"\n\s*\n", text):
        blocks = re.split(r"\n\s*\n", text)
    elif sum(1 for l in lines if numbered.match(l)) >= 2:
        blocks, cur = [], []
        for line in lines:
            # a numbered line starts a reference; other lines continue one,
            # unless no numbered reference has started yet
            if (numbered.match(line) or not cur or not numbered.match(cur[0])) and cur:
                blocks.append(" ".join(cur))
                cur = []
            cur.append(line.strip())
        blocks.append(" ".join(cur))
    else:
        blocks = lines
    out = [numbered.sub("", " ".join(b.split())) for b in blocks]
    return [b for b in out if len(b) > 8][:200]


def _bibtex(text: str) -> list[dict]:
    out = []
    for entry in re.split(r"(?=@\w+\s*\{)", text):
        if not entry.strip().startswith("@"):
            continue
        fields = dict((k.lower(), v.strip()) for k, v in
                      re.findall(r"(\w+)\s*=\s*[{\"]((?:[^{}\"]|\{[^{}]*\})*)[}\"]", entry))
        title = re.sub(r"[{}]", "", fields.get("title", ""))
        if title or fields.get("doi"):
            out.append({"title": title, "doi": fields.get("doi"), "year": fields.get("year"),
                        "authors": fields.get("author", "").replace(" and ", "; "), "raw": entry.strip()[:500]})
    return out


def _ris(text: str) -> list[dict]:
    out, cur = [], {}
    for line in text.splitlines():
        m = re.match(r"^([A-Z][A-Z0-9])\s+-\s?(.*)$", line.strip())
        if not m:
            continue
        tag, val = m.groups()
        if tag in ("TI", "T1"):
            cur["title"] = val
        elif tag == "DO":
            cur["doi"] = val
        elif tag in ("PY", "Y1"):
            cur["year"] = val[:4]
        elif tag in ("AU", "A1"):
            cur["authors"] = (cur.get("authors", "") + "; " + val).strip("; ")
        elif tag == "ER":
            if cur.get("title") or cur.get("doi"):
                out.append(cur)
            cur = {}
    return out


def guess_from_pdf(pages: list[str], meta_title: str = "") -> dict:
    """DOI from the first pages, else a title guess, for resolving an uploaded PDF."""
    head = "\n".join(pages[:2])
    m = DOI_RE.search(head)
    title = meta_title.strip() if meta_title and len(meta_title.strip()) > 15 else ""
    if not title:
        for line in (pages[0] if pages else "").splitlines():
            line = line.strip()
            if 25 <= len(line) <= 250 and not DOI_RE.search(line) and not re.search(r"journal|vol\.|issn|©|copyright|http", line, re.I):
                title = line
                break
    return {"doi": m.group(1) if m else None, "title": title}


def paper_from_pdf(pages: list[str], title: str) -> dict:
    """A record made from the PDF itself when no index knows the paper."""
    text = "\n".join(pages[:3])
    m = re.search(r"\babstract\b[:.\s—-]*(.{100,2500}?)(?:\n\s*\n|\b(?:keywords|introduction|1\.\s+introduction)\b)",
                  text, re.I | re.S)
    abstract = re.sub(r"\s+", " ", m.group(1)).strip() if m else re.sub(r"\s+", " ", text[:1500]).strip()
    return make_paper(source="upload", title=title or "Untitled upload", abstract=abstract)
