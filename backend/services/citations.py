"""
Citation formatting — built from paper metadata only, never by the LLM.

Because the reference list is assembled here from the records the search
actually returned, a draft cannot contain a fabricated reference: an id the
writer invents simply has no record to format, and the verifier drops it.

Styles: APA 7 (author–date) and IEEE (numbered by first appearance).
Also: BibTeX entries for LaTeX export.
"""

from __future__ import annotations
import re
import unicodedata
from services.sources.merge import surname, _HONORIFICS


# ──────────────────────────────────────────────
# Names
# ──────────────────────────────────────────────

def _split_name(author: str) -> tuple[str, str]:
    """('Given names', 'Surname') from 'First Middle Last' or PubMed-style 'Last FM'."""
    parts = [p for p in re.split(r"[\s,]+", author.strip()) if p]
    while len(parts) > 1 and parts[0].rstrip(".").lower() in _HONORIFICS:
        parts = parts[1:]
    if not parts:
        return "", ""
    last = surname(author)
    if len(parts) > 1 and parts[-1].isupper() and len(parts[-1].rstrip(".")) <= 3:
        given = " ".join(parts[-1].rstrip("."))           # "Last FM" → "F M"
    else:
        given = " ".join(p for p in parts if p != last)
    return given, last


def _initials(given: str) -> str:
    out = []
    for part in re.split(r"\s+", given.strip()):
        if not part:
            continue
        for sub in part.split("-"):
            if sub:
                out.append(f"{sub[0].upper()}.")
    return " ".join(out).replace(". -", ".-")


def _apa_author(author: str) -> str:
    given, last = _split_name(author)
    return f"{last}, {_initials(given)}".strip().rstrip(",") if given else last


def _ieee_author(author: str) -> str:
    given, last = _split_name(author)
    return f"{_initials(given)} {last}".strip()


def _surnames(paper: dict) -> list[str]:
    return [_split_name(a)[1] for a in paper.get("authors") or [] if a]


# ──────────────────────────────────────────────
# In-text citations
# ──────────────────────────────────────────────

def mark_year_suffixes(papers: list[dict]) -> None:
    """APA: two works by the same first author in the same year become 2024a, 2024b
    (ordered by title). Sets paper["_ysuf"]; call it on the cited set before formatting."""
    groups: dict[tuple, list[dict]] = {}
    for p in papers:
        names = _surnames(p)
        groups.setdefault(((names[0] if names else p.get("title", "")[:20]).lower(), p.get("year")), []).append(p)
    for group in groups.values():
        unique = list({id(p): p for p in group}.values())
        unique.sort(key=lambda p: (p.get("title") or "").lower())
        for i, p in enumerate(unique):
            p["_ysuf"] = "abcdefghijklmnopqrstuvwxyz"[i] if len(unique) > 1 else ""


def _year(paper: dict) -> str:
    return f"{paper.get('year') or 'n.d.'}{paper.get('_ysuf', '')}"


def apa_intext_one(paper: dict) -> str:
    names = _surnames(paper)
    year = _year(paper)
    if not names:
        title = paper.get("title", "Untitled")
        return f"“{' '.join(title.split()[:4])}…,” {year}"
    if len(names) == 1:
        who = names[0]
    elif len(names) == 2:
        who = f"{names[0]} & {names[1]}"
    else:
        who = f"{names[0]} et al."
    return f"{who}, {year}"


def apa_intext(papers: list[dict]) -> str:
    return "(" + "; ".join(apa_intext_one(p) for p in papers) + ")"


def ieee_intext(numbers: list[int]) -> str:
    nums = sorted(set(numbers))
    return "[" + ", ".join(str(n) for n in nums) + "]"


# ──────────────────────────────────────────────
# Reference list entries
# ──────────────────────────────────────────────

def _doi_url(paper: dict) -> str:
    if paper.get("doi"):
        return f"https://doi.org/{paper['doi']}"
    return paper.get("url") or ""


def apa_reference(paper: dict) -> str:
    authors = [_apa_author(a) for a in (paper.get("authors") or []) if a][:20]
    if len(authors) > 1:
        who = ", ".join(authors[:-1]) + ", & " + authors[-1]
    else:
        who = authors[0] if authors else ""
    year = _year(paper)
    title = paper.get("title", "").rstrip(".")
    venue = paper.get("venue") or ""
    parts = [f"{who} ({year}). {title}." if who else f"{title}. ({year})."]
    if venue:
        parts.append(f" {venue}.")
    link = _doi_url(paper)
    if link:
        parts.append(f" {link}")
    return "".join(parts)


def ieee_reference(paper: dict, n: int) -> str:
    authors = [_ieee_author(a) for a in (paper.get("authors") or []) if a]
    if len(authors) > 6:
        who = f"{authors[0]} et al."
    elif len(authors) == 2:
        who = f"{authors[0]} and {authors[1]}"
    elif len(authors) > 2:
        who = ", ".join(authors[:-1]) + ", and " + authors[-1]
    else:
        who = authors[0] if authors else ""
    title = paper.get("title", "").rstrip(".")
    venue = paper.get("venue") or ""
    year = paper.get("year") or "n.d."
    bits = [f"[{n}] "]
    if who:
        bits.append(f"{who}, ")
    bits.append(f"“{title},” ")
    if venue:
        bits.append(f"{venue}, ")
    bits.append(f"{year}")
    if paper.get("doi"):
        bits.append(f", doi: {paper['doi']}")
    elif paper.get("url"):
        bits.append(f". [Online]. Available: {paper['url']}")
    return "".join(bits) + "."


def apa_sort_key(paper: dict) -> tuple:
    names = _surnames(paper)
    return (_ascii(names[0]).lower() if names else _ascii(paper.get("title", "")).lower(),
            paper.get("year") or 0)


# ──────────────────────────────────────────────
# BibTeX
# ──────────────────────────────────────────────

def _ascii(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()


def _bib_escape(text: str) -> str:
    text = text.replace("\\", " ").replace("{", "").replace("}", "")
    for ch in "&%$#_":
        text = text.replace(ch, "\\" + ch)
    return text


def bibtex(paper: dict) -> str:
    authors = []
    for a in paper.get("authors") or []:
        given, last = _split_name(a)
        if last:
            authors.append(f"{_bib_escape(last)}, {_bib_escape(given)}".rstrip(", "))
    fields = {
        "title": "{" + _bib_escape(paper.get("title", "")) + "}",
        "author": " and ".join(authors),
        "year": str(paper.get("year") or ""),
        "journal": _bib_escape(paper.get("venue") or ""),
        "doi": paper.get("doi") or "",
        "url": paper.get("url") or "",
    }
    body = ",\n".join(f"  {k} = {{{v}}}" for k, v in fields.items() if v)
    return f"@article{{{paper['id']},\n{body}\n}}"
