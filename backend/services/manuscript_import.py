"""
Read a researcher's own manuscript (Word .docx or PDF) into the editor's
document format, and pull out its reference list.

  parse(data, filename) → {title, abstract, doc, references_text}

The document uses the same ProseMirror/TipTap JSON the editor saves.
`link_citations` later turns in-text citations — numeric ([3], [1–4]) or
author–year ((Smith, 2020); Smith et al. (2020)) — into citation nodes that
point at the papers the references resolved to.
"""

from __future__ import annotations
import io
import re
from typing import Optional

from services.sources.merge import surname

REF_HEADINGS = re.compile(r"^\s*(\d+\.?\s*)?(references|bibliography|works cited|literature cited|reference list)\s*$", re.I)
SECTION_NAMES = re.compile(
    r"^\s*((\d+(\.\d+)*)\.?\s+)?(abstract|introduction|background|literature review|related work|theoretical framework|"
    r"methods?|methodology|materials and methods|results|findings|discussion|conclusions?|limitations|"
    r"acknowledg(e)?ments|appendix)\s*$", re.I)


def _text(t: str) -> list[dict]:
    t = re.sub(r"\s+", " ", t or "").strip()
    return [{"type": "text", "text": t}] if t else []


def heading(text: str, level: int) -> dict:
    return {"type": "heading", "attrs": {"level": level}, "content": _text(text)}


def paragraph(text: str) -> dict:
    return {"type": "paragraph", "content": _text(text)}


def parse(data: bytes, filename: str) -> dict:
    name = (filename or "").lower()
    if name.endswith(".docx") or data[:2] == b"PK":
        return _docx(data)
    if data.startswith(b"%PDF"):
        return _pdf(data)
    raise ValueError("Upload the manuscript as a Word (.docx) or PDF file.")


def _docx(data: bytes) -> dict:
    from docx import Document
    try:
        d = Document(io.BytesIO(data))
    except Exception as e:
        raise ValueError(f"Couldn't open that Word file ({e}).")
    content, refs, title, abstract = [], [], "", ""
    in_refs, in_abstract, bullets = False, False, []

    def flush():
        nonlocal bullets
        if bullets:
            content.append({"type": "bulletList", "content": [{"type": "listItem", "content": [paragraph(b)]} for b in bullets]})
            bullets = []

    for p in d.paragraphs:
        text = p.text.strip()
        style = (p.style.name if p.style is not None else "") or ""
        if not text:
            continue
        if in_refs:
            if style.startswith("Heading") and not REF_HEADINGS.match(text):
                in_refs = False                         # e.g. an appendix after the references
            else:
                refs.append(text)
                continue
        if REF_HEADINGS.match(text) and (style.startswith("Heading") or len(text) < 30):
            flush()
            in_refs = True
            continue
        if style == "Title" and not title:
            title = text
            continue
        level = None
        m = re.match(r"Heading (\d)", style)
        if m:
            level = min(int(m.group(1)) + 1, 4)
        elif SECTION_NAMES.match(text) and len(text) < 60:
            level = 2
        if level:
            flush()
            if not title and level == 2 and not content and not SECTION_NAMES.match(text):
                title = text
                continue
            content.append(heading(text, level))
            in_abstract = text.lower().strip(" .0123456789") == "abstract"
            continue
        if "List" in style:
            bullets.append(text)
            continue
        flush()
        content.append(paragraph(text))
        if in_abstract and len(abstract) < 3000:
            abstract += " " + text
    flush()
    return _finish(title, abstract, content, refs)


def _pdf(data: bytes) -> dict:
    from services.fulltext import pdf_pages, pdf_title
    try:
        pages = pdf_pages(data)
    except Exception as e:
        raise ValueError(f"Couldn't read text from that PDF ({e}).")
    title = pdf_title(data)
    text = "\n".join(pages)
    content, refs, abstract = [], [], ""
    in_refs, in_abstract = False, False
    # PDF text has a line break at the end of every line: rebuild paragraphs
    # from blank lines and from lines that end a sentence.
    blocks, cur = [], []
    for line in text.splitlines():
        s = line.strip()
        if not s:
            if cur:
                blocks.append(" ".join(cur))
                cur = []
            continue
        if (SECTION_NAMES.match(s) or REF_HEADINGS.match(s)) and len(s) < 60:
            if cur:
                blocks.append(" ".join(cur))
                cur = []
            blocks.append(s)
            continue
        cur.append(s)
        if re.search(r"[.!?:]$", s) and len(" ".join(cur)) > 300:
            blocks.append(" ".join(cur))
            cur = []
    if cur:
        blocks.append(" ".join(cur))

    for b in blocks:
        if in_refs:
            refs.append(b)
            continue
        if REF_HEADINGS.match(b):
            in_refs = True
            continue
        if SECTION_NAMES.match(b) and len(b) < 60:
            content.append(heading(b, 2))
            in_abstract = b.lower().strip(" .0123456789") == "abstract"
            continue
        if not title and not content and 20 <= len(b) <= 250:
            title = b
            continue
        content.append(paragraph(b))
        if in_abstract and len(abstract) < 3000:
            abstract += " " + b
    return _finish(title, abstract, content, refs)


def _finish(title: str, abstract: str, content: list[dict], refs: list[str]) -> dict:
    if not abstract:
        first = next((n for n in content if n["type"] == "paragraph" and n["content"]), None)
        abstract = first["content"][0]["text"][:1500] if first else ""
    doc = {"type": "doc", "content": ([heading(title, 1)] if title else []) + content or [paragraph("")]}
    return {"title": title.strip(), "abstract": abstract.strip(), "doc": doc, "references_text": "\n".join(refs)}


# ──────────────────────────────────────────────
# In-text citations → citation nodes
# ──────────────────────────────────────────────

_NUMERIC = re.compile(r"\[(\d+(?:\s*[-–,]\s*\d+)*)\]")
_AUTHOR_YEAR = re.compile(
    r"\(([A-Z][A-Za-z'’\- ]+?)(?:\s+et al\.?|\s+(?:and|&)\s+[A-Z][A-Za-z'’\-]+)?,\s*((?:19|20)\d{2})[a-z]?"
    r"((?:;\s*[A-Z][A-Za-z'’\- ]+?(?:\s+et al\.?|\s+(?:and|&)\s+[A-Z][A-Za-z'’\-]+)?,\s*(?:19|20)\d{2}[a-z]?)*)\)")


def _numbers(spec: str) -> list[int]:
    out = []
    for part in re.split(r"\s*,\s*", spec):
        if re.search(r"[-–]", part):
            a, b = [int(x) for x in re.split(r"\s*[-–]\s*", part)[:2]]
            out += list(range(a, min(b, a + 50) + 1))
        elif part.strip().isdigit():
            out.append(int(part))
    return out


def link_citations(doc: dict, numbered: dict[int, str], papers: list[dict]) -> int:
    """Replace in-text citations in `doc` (in place) with citation nodes.
    numbered: reference number → paper id; papers: the resolved paper records
    (with "id", "authors", "year") for author–year matching. Returns the count."""
    by_name_year: dict[tuple, str] = {}
    for p in papers:
        if p.get("authors") and p.get("year"):
            by_name_year.setdefault((surname(p["authors"][0]).lower(), int(p["year"])), p["id"])
    linked = 0

    def author_year_ids(m) -> Optional[list[str]]:
        ids = []
        for chunk in re.split(r";\s*", m.group(0).strip("()")):
            mm = re.match(r"([A-Z][A-Za-z'’\-]+)[^,]*,\s*((?:19|20)\d{2})", chunk.strip())
            if not mm:
                return None
            pid = by_name_year.get((mm.group(1).lower(), int(mm.group(2))))
            if not pid:
                return None
            ids.append(pid)
        return ids

    def split(text: str) -> list[dict]:
        nonlocal linked
        out, pos = [], 0
        matches = [(m, [numbered[n] for n in _numbers(m.group(1)) if n in numbered]) for m in _NUMERIC.finditer(text)] \
            if numbered else []
        matches += [(m, author_year_ids(m)) for m in _AUTHOR_YEAR.finditer(text)]
        for m, ids in sorted(matches, key=lambda x: x[0].start()):
            if not ids or m.start() < pos:
                continue
            if m.start() > pos:
                out.append({"type": "text", "text": text[pos:m.start()]})
            out.append({"type": "citation", "attrs": {"ids": list(dict.fromkeys(ids))}})
            linked += 1
            pos = m.end()
        if pos < len(text):
            out.append({"type": "text", "text": text[pos:]})
        return [n for n in out if n["type"] != "text" or n["text"]]

    def walk(node: dict):
        if node.get("type") in ("paragraph", "heading"):
            new = []
            for n in node.get("content") or []:
                new += split(n["text"]) if n.get("type") == "text" and not n.get("marks") else [n]
            node["content"] = new
        for c in node.get("content") or []:
            if isinstance(c, dict) and c.get("type") not in ("text", "citation"):
                walk(c)

    walk(doc)
    return linked
