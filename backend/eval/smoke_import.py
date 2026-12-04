"""
No-network smoke test for manuscript import: python -m eval.smoke_import

Builds a small Word manuscript (title, abstract, sections, numeric and
author–year citations, a reference list), parses it, and checks the editor
document, the reference split and citation linking. Also renders the parsed
document back to Markdown and Word.
"""
import io
import json

from docx import Document

from services import manuscript_import as mi
from services import manuscript_export as mx
from services.resolve import parse_citations


def sample() -> bytes:
    d = Document()
    d.add_paragraph("Sleep loss and working memory in young adults", style="Title")
    d.add_heading("Abstract", level=1)
    d.add_paragraph("We examined whether one night without sleep impairs working memory.")
    d.add_heading("Introduction", level=1)
    d.add_paragraph("Sleep deprivation impairs attention [1] and emotional memory [2, 3]. "
                    "Accuracy drops more than speed (Gerhardsson et al., 2019).")
    d.add_paragraph("Open questions remain.", style="List Bullet")
    d.add_heading("Methods", level=1)
    d.add_paragraph("Twenty-six adults completed an n-back task.")
    d.add_heading("References", level=1)
    d.add_paragraph("[1] Lim J, Dinges DF. A meta-analysis of the impact of short-term sleep deprivation on cognitive variables. Psychol Bull. 2010.")
    d.add_paragraph("[2] Gerhardsson A, et al. Effect of sleep deprivation on emotional working memory. J Sleep Res. 2019.")
    d.add_paragraph("[3] Walker MP. The role of sleep in cognition and emotion. Ann N Y Acad Sci. 2009.")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def main():
    parsed = mi.parse(sample(), "draft.docx")
    assert parsed["title"].startswith("Sleep loss"), parsed["title"]
    assert "one night" in parsed["abstract"], parsed["abstract"]
    refs = parse_citations(parsed["references_text"])
    assert len(refs) == 3, refs
    heads = [n["content"][0]["text"] for n in parsed["doc"]["content"] if n["type"] == "heading"]
    assert heads[:4] == [parsed["title"], "Abstract", "Introduction", "Methods"], heads
    assert not any("Lim J" in json.dumps(n) for n in parsed["doc"]["content"]), "references leaked into the body"

    papers = [
        {"id": "Lim2010", "authors": ["Julian Lim", "David Dinges"], "year": 2010, "title": "A meta-analysis", "venue": "Psychol Bull", "doi": None},
        {"id": "Gerhardsson2019", "authors": ["Andreas Gerhardsson"], "year": 2019, "title": "Effect of sleep deprivation on emotional working memory", "venue": "J Sleep Res", "doi": None},
        {"id": "Walker2009", "authors": ["Matthew P. Walker"], "year": 2009, "title": "The role of sleep in cognition and emotion", "venue": "Ann N Y Acad Sci", "doi": None},
    ]
    n = mi.link_citations(parsed["doc"], {1: "Lim2010", 2: "Gerhardsson2019", 3: "Walker2009"}, papers)
    cites = [c["attrs"]["ids"] for node in parsed["doc"]["content"] for c in node.get("content") or [] if c.get("type") == "citation"]
    assert n == 3 and cites == [["Lim2010"], ["Gerhardsson2019", "Walker2009"], ["Gerhardsson2019"]], (n, cites)

    pmap = {p["id"]: p for p in papers}
    md = mx.to_markdown(parsed["doc"], pmap, "apa")
    assert "(Lim & Dinges, 2010)" in md and "## References" in md, md
    ieee = mx.to_markdown(parsed["doc"], pmap, "ieee")
    assert "[1]" in ieee and "[2], [3]" in ieee or "[2, 3]" in ieee or "[2]–[3]" in ieee, ieee
    assert len(mx.to_docx(parsed["doc"], pmap, "apa")) > 5000
    assert b"main.tex" in mx.to_latex_zip(parsed["doc"], pmap, "apa")
    print("ok  docx parsed: title, abstract, sections, 3 references, 3 citations linked; md/docx/latex export")
    print(md)


if __name__ == "__main__":
    main()
