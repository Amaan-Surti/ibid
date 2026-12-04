"""
Export the researcher's manuscript (the editor's document) to Word, LaTeX +
BibTeX, or Markdown.

The editor stores a ProseMirror/TipTap JSON document. Citations are inline
`citation` nodes holding paper ids; they are rendered here in APA (author,
year) or IEEE (numbered in order of first citation), and the reference list
is built from the paper records — never from text a model wrote.
"""

from __future__ import annotations
import io
import zipfile
from datetime import date

from services import citations as cite
from services.draft_export import _tex

DISCLOSURE = ("Prepared with Ibid, an AI research assistant. Sentences drafted or checked by Ibid were "
              "verified against verbatim quotes from the cited papers; the author wrote, reviewed and "
              "is responsible for the final text.")


def _runs(node: dict) -> list[tuple]:
    """Inline content → [("text", str, marks) | ("cite", [ids])]."""
    out = []
    for n in node.get("content") or []:
        if n.get("type") == "text":
            marks = {m.get("type") for m in n.get("marks") or []}
            out.append(("text", n.get("text", ""), marks))
        elif n.get("type") == "citation":
            out.append(("cite", list((n.get("attrs") or {}).get("ids") or [])))
        elif n.get("type") == "hardBreak":
            out.append(("text", "\n", set()))
    return out


def blocks(doc: dict) -> list[tuple]:
    """Flatten the document: [("heading", level, runs) | ("para", runs) | ("bullet"|"ordered", runs)]."""
    out = []

    def walk(nodes, list_kind=None):
        for n in nodes or []:
            t = n.get("type")
            if t == "heading":
                out.append(("heading", int((n.get("attrs") or {}).get("level") or 2), _runs(n)))
            elif t == "paragraph":
                out.append((list_kind, _runs(n)) if list_kind else ("para", _runs(n)))
            elif t in ("bulletList", "orderedList"):
                walk(n.get("content"), "bullet" if t == "bulletList" else "ordered")
            elif t == "listItem":
                walk(n.get("content"), list_kind)
            elif t == "blockquote":
                walk(n.get("content"), list_kind)
    walk(doc.get("content"))
    return out


def cited_order(doc_blocks: list[tuple], papers: dict) -> list[str]:
    order = []
    for b in doc_blocks:
        for r in b[-1]:
            if r[0] == "cite":
                for pid in r[1]:
                    if pid in papers and pid not in order:
                        order.append(pid)
    cite.mark_year_suffixes([papers[i] for i in order])
    return order


def _marker(ids: list[str], style: str, papers: dict, order: list[str]) -> str:
    ids = [i for i in ids if i in papers]
    if not ids:
        return ""
    if style == "ieee":
        return cite.ieee_intext([order.index(i) + 1 for i in ids])
    return cite.apa_intext([papers[i] for i in ids])


def _plain(runs, style, papers, order) -> str:
    text = ""
    for r in runs:
        if r[0] == "text":
            text += r[1]
        else:
            m = _marker(r[1], style, papers, order)
            text += (" " if text and not text.endswith(" ") else "") + m
    return text.strip()


def references(order: list[str], papers: dict, style: str) -> list[str]:
    cited = [papers[i] for i in order]
    if style == "ieee":
        return [cite.ieee_reference(p, n + 1) for n, p in enumerate(cited)]
    return [cite.apa_reference(p) for p in sorted(cited, key=cite.apa_sort_key)]


def to_markdown(doc: dict, papers: dict, style: str) -> str:
    bl = blocks(doc)
    order = cited_order(bl, papers)
    out = []
    for i, b in enumerate(bl):
        if b[0] == "heading":
            out += ["#" * b[1] + " " + _plain(b[2], style, papers, order), ""]
        elif b[0] == "para":
            text = _plain(b[1], style, papers, order)
            if text:
                out += [text, ""]
        else:
            out.append(("- " if b[0] == "bullet" else "1. ") + _plain(b[1], style, papers, order))
            if i + 1 == len(bl) or bl[i + 1][0] != b[0]:
                out.append("")
    if order:
        out += ["## References", ""] + [f"- {r}" if style == "apa" else r for r in references(order, papers, style)] + [""]
    out += [f"*{DISCLOSURE}*", ""]
    return "\n".join(out)


def to_docx(doc: dict, papers: dict, style: str) -> bytes:
    from docx import Document
    from docx.shared import Pt

    d = Document()
    normal = d.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(12)
    bl = blocks(doc)
    order = cited_order(bl, papers)
    for b in bl:
        if b[0] == "heading":
            d.add_heading(_plain(b[2], style, papers, order), level=min(b[1], 4))
            continue
        runs = b[1]
        style_name = {"bullet": "List Bullet", "ordered": "List Number"}.get(b[0])
        p = d.add_paragraph(style=style_name) if style_name else d.add_paragraph()
        for r in runs:
            if r[0] == "text":
                run = p.add_run(r[1])
                run.bold = "bold" in r[2]
                run.italic = "italic" in r[2]
            else:
                m = _marker(r[1], style, papers, order)
                if m:
                    p.add_run(" " + m)
    if order:
        d.add_heading("References", level=2)
        for ref in references(order, papers, style):
            p = d.add_paragraph(ref)
            if style == "apa":
                p.paragraph_format.left_indent = Pt(36)
                p.paragraph_format.first_line_indent = Pt(-36)
    note = d.add_paragraph()
    run = note.add_run(DISCLOSURE)
    run.italic = True
    run.font.size = Pt(9)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def to_latex_zip(doc: dict, papers: dict, style: str) -> bytes:
    bl = blocks(doc)
    order = cited_order(bl, papers)
    cmd = r"\citep" if style == "apa" else r"\cite"
    sect = {1: r"\section*", 2: r"\section", 3: r"\subsection", 4: r"\subsubsection"}

    def tex_runs(runs):
        out = ""
        for r in runs:
            if r[0] == "text":
                t = _tex(r[1])
                if "bold" in r[2]:
                    t = r"\textbf{" + t + "}"
                if "italic" in r[2]:
                    t = r"\emph{" + t + "}"
                out += t
            else:
                ids = [i for i in r[1] if i in papers]
                if ids:
                    out += f"{cmd}{{{','.join(ids)}}}"
        return out.strip()

    lines = ["% " + DISCLOSURE, r"\documentclass[12pt]{article}", r"\usepackage[utf8]{inputenc}",
             r"\usepackage[T1]{fontenc}",
             r"\usepackage[authoryear,round]{natbib}" if style == "apa" else r"\usepackage{cite}",
             r"\begin{document}"]
    in_list = None
    for b in bl:
        kind = b[0]
        if in_list and kind != in_list:
            lines.append(r"\end{itemize}" if in_list == "bullet" else r"\end{enumerate}")
            in_list = None
        if kind == "heading":
            if b[1] == 1 and lines[-1] == r"\begin{document}":
                lines += [r"\title{" + tex_runs(b[2]) + "}", r"\date{}", r"\maketitle"]
            else:
                lines += ["", sect.get(b[1], r"\subsection") + "{" + tex_runs(b[2]) + "}"]
        elif kind == "para":
            text = tex_runs(b[1])
            if text:
                lines += ["", text]
        else:
            if not in_list:
                lines.append(r"\begin{itemize}" if kind == "bullet" else r"\begin{enumerate}")
                in_list = kind
            lines.append(r"\item " + tex_runs(b[1]))
    if in_list:
        lines.append(r"\end{itemize}" if in_list == "bullet" else r"\end{enumerate}")
    lines += ["", r"\bibliographystyle{" + ("apalike" if style == "apa" else "ieeetr") + "}",
              r"\bibliography{references}", r"\end{document}", ""]
    bib = "\n\n".join(cite.bibtex(papers[i]) for i in order) + "\n"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("main.tex", "\n".join(lines))
        z.writestr("references.bib", bib)
        z.writestr("README.txt", f"Generated by Ibid on {date.today().isoformat()}.\n"
                                 "Compile with: pdflatex main && bibtex main && pdflatex main && pdflatex main\n"
                                 "Or upload both files to Overleaf.\n")
    return buf.getvalue()
