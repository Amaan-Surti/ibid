"""
Export a verified draft: Markdown, Word (.docx), or LaTeX + BibTeX (zip).

Only sentences that survived verification are exported (verified, weak and
connective); removed sentences never leave Ibid. Every export carries an
AI-assistance disclosure, because drafts get forwarded and the note has to
travel with them.
"""

from __future__ import annotations
import io
import re
import zipfile
from datetime import date

from services import citations as cite

KEEP = ("verified", "weak", "connective", "own")

DISCLOSURE = (
    "Drafted with Ibid, an AI research assistant. Every cited claim was checked against a "
    "verbatim quote from the cited paper's abstract; the author reviewed and is responsible "
    "for the final text. Evidence is drawn from abstracts only."
)


def _split_punct(text: str) -> tuple[str, str]:
    m = re.match(r"^(.*?)([.!?]+)\s*$", text.strip(), re.S)
    return (m.group(1), m.group(2)) if m else (text.strip(), ".")


def _intext(s: dict, style: str, papers: dict, order: list[str]) -> str:
    ids = [c for c in s["citations"] if c in papers]
    if not ids:
        return ""
    if style == "ieee":
        return cite.ieee_intext([order.index(c) + 1 for c in ids if c in order])
    return cite.apa_intext([papers[c] for c in ids])


def render_sentence(s: dict, style: str, papers: dict, order: list[str]) -> str:
    body, punct = _split_punct(s["text"])
    marker = _intext(s, style, papers, order)
    return f"{body} {marker}{punct}" if marker else f"{body}{punct}"


def _paragraph_text(para: dict, style: str, papers: dict, order: list[str]) -> str:
    return " ".join(render_sentence(s, style, papers, order)
                    for s in para["sentences"] if s["status"] in KEEP)


def _references(draft: dict, style: str) -> list[str]:
    return draft["references"].get(style) or []


def to_markdown(draft: dict, papers: dict, style: str) -> str:
    order = draft["ieee_order"]
    out = [f"# {draft['title']}", "", f"*{DISCLOSURE}*", ""]
    for para in draft["paragraphs"]:
        text = _paragraph_text(para, style, papers, order)
        if text:
            out += [f"## {para['heading']}", "", text, ""]
    out += ["## References", ""]
    out += [f"- {r}" if style == "apa" else r for r in _references(draft, style)]
    return "\n".join(out) + "\n"


def to_docx(draft: dict, papers: dict, style: str) -> bytes:
    from docx import Document
    from docx.shared import Pt

    doc = Document()
    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(12)
    order = draft["ieee_order"]

    doc.add_heading(draft["title"], level=1)
    note = doc.add_paragraph()
    run = note.add_run(DISCLOSURE)
    run.italic = True
    run.font.size = Pt(9)

    for para in draft["paragraphs"]:
        text = _paragraph_text(para, style, papers, order)
        if not text:
            continue
        doc.add_heading(para["heading"], level=2)
        doc.add_paragraph(text)

    doc.add_heading("References", level=2)
    for ref in _references(draft, style):
        p = doc.add_paragraph(ref)
        if style == "apa":                          # APA: hanging indent
            p.paragraph_format.left_indent = Pt(36)
            p.paragraph_format.first_line_indent = Pt(-36)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


_TEX_ESC = {"&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_",
            "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}


def _tex(text: str) -> str:
    text = text.replace("\\", r"\textbackslash{}")
    return "".join(_TEX_ESC.get(ch, ch) for ch in text)


def to_latex_zip(draft: dict, papers: dict, style: str) -> bytes:
    """main.tex (natbib for APA author–year, plain numeric for IEEE) + references.bib."""
    cited = draft["ieee_order"]
    lines = [
        "% " + DISCLOSURE,
        r"\documentclass[12pt]{article}",
        r"\usepackage[utf8]{inputenc}",
        r"\usepackage[T1]{fontenc}",
        r"\usepackage[authoryear,round]{natbib}" if style == "apa" else r"\usepackage{cite}",
        r"\begin{document}",
        r"\section*{" + _tex(draft["title"]) + "}",
    ]
    cmd = r"\citep" if style == "apa" else r"\cite"
    for para in draft["paragraphs"]:
        sentences = []
        for s in para["sentences"]:
            if s["status"] not in KEEP:
                continue
            body, punct = _split_punct(s["text"])
            ids = [c for c in s["citations"] if c in papers]
            marker = f" {cmd}{{{','.join(ids)}}}" if ids else ""
            sentences.append(f"{_tex(body)}{marker}{punct}")
        if sentences:
            lines += ["", r"\subsection*{" + _tex(para["heading"]) + "}", " ".join(sentences)]
    lines += ["", r"\bibliographystyle{" + ("apalike" if style == "apa" else "ieeetr") + "}",
              r"\bibliography{references}", r"\end{document}", ""]
    bib = "\n\n".join(cite.bibtex(papers[c]) for c in cited if c in papers) + "\n"

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("main.tex", "\n".join(lines))
        z.writestr("references.bib", bib)
        z.writestr("README.txt", f"Generated by Ibid on {date.today().isoformat()}.\n"
                                 "Compile with: pdflatex main && bibtex main && pdflatex main && pdflatex main\n"
                                 "Or upload both files to Overleaf.\n")
    return buf.getvalue()
