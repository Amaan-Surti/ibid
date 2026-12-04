"""
Full-text agent: deepen a finished run with each paper's full text.

  fetch_all  → for every paper, try legal open-access PDFs (services/fulltext),
               keep the text only if the PDF really is that paper, then
  deepen     → re-extract the paper from its most relevant passages; quotes are
               verified against abstract + full text. If the full-text
               extraction cannot verify its quotes, the earlier (verified,
               abstract-based) extraction is kept instead.
  upload     → the same, for a PDF the researcher supplies (their own library
               access to a paywalled paper), read in full.
  read_in_full → a long-context model ("deep" tier) reads the paper's whole
               text: extraction plus methods summary, key results and the
               authors' stated limitations, every quote checked by code.
"""

from __future__ import annotations
import asyncio
from typing import Optional

from state import ResearchState, add_trace
from services import store
from services import fulltext as ft
from services import embeddings as emb
from services.llm import LLMQuotaExhausted, TIER_MODELS
from agents.extraction import _extract

MAX_DEEP_CHARS = 250_000        # ~60k tokens; a long paper without its reference list fits easily


def _meta(pages: list[str], source: str, url: Optional[str]) -> dict:
    return {"status": "available", "source": source, "url": url,
            "pages": len(pages), "chars": sum(len(p) for p in pages), "passages": []}


async def deepen(state: ResearchState, paper: dict, pages: list[str]) -> bool:
    """Re-extract one paper from its full text. Returns True if the extraction changed."""
    ext = next((e for e in state["extractions"] if e["paper_id"] == paper["id"]), None)
    passages = ft.chunks(pages)
    query = " ".join(filter(None, [state["query"], ext and ext.get("key_finding"),
                                   ext and ext.get("outcome_measured"), ext and ext.get("intervention")]))
    top = await emb.rank(state["job_id"], paper["id"], passages, query, k=6)
    if not top:
        return False
    try:
        new = await _extract(state["query"], paper, ext, [], passages=top, fulltext="\n".join(pages))
    except LLMQuotaExhausted:
        raise
    except Exception as e:
        add_trace(state, "fulltext", "extract_error", f"{paper['id']}: {e}", "failed")
        return False

    if not new["quote_verified"]:
        add_trace(state, "fulltext", "kept_abstract",
                  f"{paper['id']}: full-text quotes didn't verify; kept the abstract-based extraction", "failed")
        return False

    # The passages that hold the quotes, so the Source pane can show them.
    shown = []
    for q in new["source_quotes"]:
        p = ft.passage_with(q, passages)
        if p and p not in shown:
            shown.append(p)
    paper["fulltext"]["passages"] = shown

    if ext:
        state["extractions"] = [new if e["paper_id"] == paper["id"] else e for e in state["extractions"]]
    else:
        state["extractions"].append(new)
    add_trace(state, "fulltext", "deepened",
              f"{paper['id']}: re-extracted from full text ({len(top)} passages), quotes verified", "completed")
    return True


async def _fetch_one(state: ResearchState, paper: dict, sem: asyncio.Semaphore) -> Optional[list[str]]:
    async with sem:
        last = "no open-access copy found"
        for url in await ft.candidate_urls(paper):
            try:
                pages = ft.pdf_pages(await ft.download_pdf(url))
            except Exception as e:
                last = str(e)[:120]
                continue
            if not ft.looks_like(pages, paper["title"]):
                last = "a PDF was found but it isn't this paper"
                continue
            store.save_fulltext(state["job_id"], paper["id"], "open_access", url, pages)
            paper["fulltext"] = _meta(pages, "open_access", url)
            add_trace(state, "fulltext", "found", f"{paper['id']}: {len(pages)} pages from {url[:70]}", "completed")
            return pages
        xml = await ft.europepmc_fulltext(paper)
        if xml and ft.looks_like([paper["title"]] + xml[0][:1], paper["title"]):
            pages, url = xml
            store.save_fulltext(state["job_id"], paper["id"], "open_access", url, pages)
            paper["fulltext"] = _meta(pages, "open_access", url)
            paper["fulltext"]["sections"] = True          # "pages" are article sections here
            add_trace(state, "fulltext", "found", f"{paper['id']}: {len(pages)} sections from Europe PMC", "completed")
            return pages
        paper["fulltext"] = {"status": "unavailable", "note": last}
        add_trace(state, "fulltext", "not_found", f"{paper['id']}: {last}", "info")
        return None


async def fetch_all(state: ResearchState) -> None:
    job = state["fulltext_job"] = {"status": "running", "stage": "fetching", "done": 0,
                                   "total": 0, "found": 0, "deepened": 0, "error": None}
    todo = [p for p in state["papers"] if (p.get("fulltext") or {}).get("status") != "available"]
    job["total"] = len(todo)
    try:
        sem = asyncio.Semaphore(3)

        async def one(p):
            pages = await _fetch_one(state, p, sem)
            job["done"] += 1
            if pages:
                job["found"] += 1
            return p, pages

        found = [(p, pages) for p, pages in await asyncio.gather(*(one(p) for p in todo)) if pages]
        job["stage"] = "extracting"
        changed = await asyncio.gather(*(deepen(state, p, pages) for p, pages in found))
        job["deepened"] = sum(changed)
        job["status"] = "done"
        add_trace(state, "fulltext", "completed",
                  f"Full text found for {job['found']}/{job['total']} papers; "
                  f"{job['deepened']} re-extracted from full text", "completed")
    except Exception as e:
        job.update(status="failed", error=f"{type(e).__name__}: {e}")
    job["stage"] = job["status"]


async def upload(state: ResearchState, paper: dict, data: bytes) -> dict:
    """Use a PDF the researcher uploads. Raises ValueError with a readable reason."""
    if not data.startswith(b"%PDF"):
        raise ValueError("That file isn't a PDF.")
    try:
        pages = ft.pdf_pages(data)
    except Exception as e:
        raise ValueError(f"Couldn't read text from that PDF ({e}).")
    if not ft.looks_like(pages, paper["title"]):
        raise ValueError(f"That PDF doesn't look like “{paper['title'][:80]}”. Check you uploaded the right paper.")
    store.save_fulltext(state["job_id"], paper["id"], "upload", None, pages)
    paper["fulltext"] = _meta(pages, "upload", None)
    changed = await read_in_full(state, paper, pages)
    return {"pages": len(pages), "deepened": changed}


async def read_in_full(state: ResearchState, paper: dict, pages: Optional[list[str]] = None) -> bool:
    """The deep-tier model reads the whole paper. Returns True if the main
    extraction was replaced; the deep notes are attached either way."""
    pages = pages or store.load_fulltext(state["job_id"], paper["id"])
    if not pages:
        raise ValueError("This paper has no full text yet. Find open-access full text or upload the PDF first.")
    passages = ft.chunks(pages, size=4000)             # drops the reference list
    text, kept = "", []
    for p in passages:
        if len(text) + len(p["text"]) > MAX_DEEP_CHARS:
            break
        text += p["text"] + "\n\n"
        kept.append(p)
    ext = next((e for e in state["extractions"] if e["paper_id"] == paper["id"]), None)
    add_trace(state, "fulltext", "reading", f"{paper['id']}: reading {len(text):,} characters in full", "started")
    new = await _extract(state["query"], paper, ext, [], passages=kept, fulltext="\n".join(pages),
                         tier="deep", deep=True)
    model = TIER_MODELS["deep"][0]
    replaced = new["quote_verified"] or not ext
    if replaced:
        new["read_in_full"] = model
        if ext:
            state["extractions"] = [new if e["paper_id"] == paper["id"] else e for e in state["extractions"]]
        else:
            state["extractions"].append(new)
        target = new
    else:
        ext["deep"], ext["read_in_full"] = new.get("deep"), model
        target = ext
    shown = []
    for q in target["source_quotes"] + [r["quote"] for r in (target.get("deep") or {}).get("key_results", []) if r["verified"]]:
        hit = ft.passage_with(q, ft.chunks(pages))
        if hit and hit not in shown:
            shown.append(hit)
    paper.setdefault("fulltext", _meta(pages, "upload", None))["passages"] = shown[:6]
    deep = target.get("deep") or {}
    n_ok = sum(r["verified"] for r in deep.get("key_results", []) + deep.get("stated_limitations", []))
    add_trace(state, "fulltext", "read_in_full",
              f"{paper['id']}: read in full by {model}; {n_ok} quoted results/limitations verified"
              + ("" if replaced else "; kept the earlier extraction (its quotes verified, the new one's didn't)"),
              "completed")
    return replaced
