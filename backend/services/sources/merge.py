"""
Deduplication and citation keys for papers gathered from several sources.

The same paper often comes back from OpenAlex, Semantic Scholar and PubMed,
sometimes with a different DOI (preprint vs journal version). We treat two
hits as one paper if they share a DOI or a normalised title, and merge their
metadata so nothing useful is lost.
"""

from __future__ import annotations
import re
import unicodedata
from difflib import SequenceMatcher


def title_key(title: str) -> str:
    """Lowercase alphanumerics only, so punctuation/markup differences match."""
    return re.sub(r"[^a-z0-9]", "", title.lower())[:150]


def dedupe(hits: list[dict]) -> list[dict]:
    """
    Merge hits that are the same paper. Each hit carries `_rank` (its position
    in the result list it came from); the merged paper keeps the best rank and
    the number of sources that found it, which the agent uses to decide what
    to screen first.
    """
    merged: list[dict] = []
    by_doi: dict[str, int] = {}
    by_title: dict[str, int] = {}

    for hit in hits:
        tkey = title_key(hit["title"])
        idx = by_doi.get(hit["doi"]) if hit["doi"] else None
        if idx is None and len(tkey) > 20:
            idx = by_title.get(tkey)
        if idx is None:
            idx = _fuzzy_match(merged, hit, tkey)

        if idx is None:
            merged.append(dict(hit, sources=list(hit["sources"]),
                               external_ids=dict(hit["external_ids"])))
            idx = len(merged) - 1
        else:
            _merge_into(merged[idx], hit)

        if merged[idx]["doi"]:
            by_doi.setdefault(merged[idx]["doi"], idx)
        if hit["doi"]:
            by_doi.setdefault(hit["doi"], idx)
        if len(tkey) > 20:
            by_title.setdefault(tkey, idx)

    return merged


def author_team(paper: dict) -> str:
    """Identity of the author team: first author plus up to two co-authors'
    surnames. Papers without authors get "" (never grouped). Only the first
    five letters count, so spelling variants ("Bhaumik"/"Bhaumi") still match."""
    names = [_ascii_word(surname(a)).lower()[:5] for a in paper["authors"][:3]]
    return "|".join(n for n in names if n)


def _first_author(paper: dict) -> str:
    return _ascii_word(surname(paper["authors"][0])).lower() if paper["authors"] else ""


def _fuzzy_match(merged: list[dict], hit: dict, tkey: str) -> int | None:
    """Catch versions of one paper whose titles differ slightly (preprint vs
    journal, subtitle added): same first author, years within one, and
    titles at least 85% similar."""
    author = _first_author(hit)
    if not author or len(tkey) < 20:
        return None
    for i, p in enumerate(merged):
        if _first_author(p) != author:
            continue
        if hit["year"] and p["year"] and abs(hit["year"] - p["year"]) > 1:
            continue
        if SequenceMatcher(None, tkey, title_key(p["title"])).ratio() >= 0.85:
            return i
    return None


def _merge_into(base: dict, other: dict) -> None:
    for src in other["sources"]:
        if src not in base["sources"]:
            base["sources"].append(src)
    for k, v in other["external_ids"].items():
        base["external_ids"].setdefault(k, v)
    if len(other["abstract"]) > len(base["abstract"]):
        base["abstract"] = other["abstract"]
    if other["citation_count"] is not None:
        base["citation_count"] = max(base["citation_count"] or 0, other["citation_count"])
    for field in ("doi", "url", "venue", "oa_pdf_url"):
        if not base.get(field) and other.get(field):
            base[field] = other[field]
    if not base["authors"] and other["authors"]:
        base["authors"] = other["authors"]
    if not base["year"] and other["year"]:
        base["year"] = other["year"]
    base["_rank"] = min(base.get("_rank", 99), other.get("_rank", 99))


# ──────────────────────────────────────────────
# Citation keys: "Vaswani2017", "Vaswani2017b", …
# ──────────────────────────────────────────────

_TITLE_STOP = {"a", "an", "the", "on", "of", "in", "for", "and", "to", "towards", "toward"}
_HONORIFICS = {"dr", "prof", "professor", "mr", "mrs", "ms", "mx", "sir", "dame"}


def surname(author: str) -> str:
    """Best-effort surname from 'First Last' or 'Last F' (PubMed style)."""
    # Split on anything that isn't part of a name (spaces, commas, dots,
    # middle dots, non-breaking spaces…), keeping apostrophes and hyphens.
    parts = [p for p in re.split(r"[^\w'\-]+", author.strip()) if p]
    while len(parts) > 1 and parts[0].lower() in _HONORIFICS:
        parts = parts[1:]                    # "Dr. Priya Shah" → Shah, not Dr
    if not parts:
        return ""
    last = parts[-1]
    if len(parts) > 1 and len(last.rstrip(".")) <= 2 and last.isupper():
        last = parts[0]                      # "Djordjevic K" → Djordjevic
    return last


def _ascii_word(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    word = re.sub(r"[^A-Za-z]", "", text)
    return word[:1].upper() + word[1:]


def citation_key(paper: dict, taken: set[str]) -> str:
    base = _ascii_word(surname(paper["authors"][0])) if paper["authors"] else ""
    if not base:
        title = unicodedata.normalize("NFKD", paper["title"]).encode("ascii", "ignore").decode()
        words = [w for w in re.findall(r"[A-Za-z]+", title) if w.lower() not in _TITLE_STOP]
        base = _ascii_word(words[0]) if words else "Paper"
    base += str(paper["year"] or "")
    key, n = base, 0
    while key in taken:
        n += 1
        key = base + "abcdefghijklmnopqrstuvwxyz"[(n - 1) % 26] * (1 + (n - 1) // 26)
    taken.add(key)
    return key
