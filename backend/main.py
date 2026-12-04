"""
FastAPI application — REST + SSE endpoints for the research pipeline.
"""

from __future__ import annotations
import io
import os
import csv
import asyncio
import json
import uuid
from contextlib import asynccontextmanager
from typing import Optional
from fastapi import FastAPI, HTTPException, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, Response, FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from orchestrator import run_pipeline, _run_with_critique, MAX_RETRIES
from state import ResearchState, init_state, bind_job, add_trace
from services import store, llm, library, prisma, resolve
from services import fulltext as ft
from services.llm import LLMQuotaExhausted
from agents.columns import make_column, fill_column
from agents.writer import write_draft
from agents.extraction import extract_new
from agents.synthesis import synthesis_agent
from agents import retrieval
from agents import fulltext as fulltext_agent
from agents import chat as chat_agent
from services import draft_export, manuscript_export
from agents import manuscript as manuscript_agent
from agents import snowball as snowball_agent
from services import manuscript_import
from datetime import datetime


# ──────────────────────────────────────────────
# Job store: live jobs in memory, everything persisted to SQLite
# ──────────────────────────────────────────────

jobs: dict[str, ResearchState] = {}     # jobs started by this process
job_queues: dict[str, asyncio.Queue] = {}
_tasks: set[asyncio.Task] = set()   # keep references so tasks aren't GC'd


# ──────────────────────────────────────────────
# App setup
# ──────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan handler."""
    store.init()
    print(f"LLM: {llm.describe()}", flush=True)
    print(f"DB:  {store.DB_PATH}", flush=True)
    yield

app = FastAPI(
    title="Ibid API",
    description="Multi-agent research assistant: retrieval, extraction, synthesis, verification",
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ──────────────────────────────────────────────
# Request / response models
# ──────────────────────────────────────────────

class ResearchRequest(BaseModel):
    query: str
    review_size: str = Field(default="quick", pattern="^(quick|standard|comprehensive)$")
    year_from: Optional[int] = Field(default=None, ge=1800, le=2100)
    year_to: Optional[int] = Field(default=None, ge=1800, le=2100)
    notes: str = Field(default="", max_length=600)       # inclusion criteria in the researcher's words
    title: str = Field(default="", max_length=120)


class ProjectPatch(BaseModel):
    title: str = Field(min_length=1, max_length=120)


class DecisionRequest(BaseModel):
    decision: str = Field(pattern="^(include|exclude)$")
    reason: str = Field(default="", max_length=200)


class SearchMoreRequest(BaseModel):
    queries: list[str] = Field(min_length=1, max_length=8)
    sources: list[str] = Field(min_length=1)
    max_new: int = Field(default=10, ge=1, le=100)


class SnowballRequest(BaseModel):
    direction: str = Field(default="both", pattern="^(backward|forward|both)$")
    max_new: int = Field(default=10, ge=1, le=50)
    paper_ids: list[str] = Field(default_factory=list, max_length=100)


class ManuscriptSave(BaseModel):
    doc: dict
    version: int = Field(ge=0)
    style: str = Field(default="apa", pattern="^(apa|ieee)$")


class CheckSentence(BaseModel):
    id: str = Field(max_length=40)
    text: str = Field(min_length=3, max_length=2000)
    citations: list[str] = Field(default_factory=list, max_length=20)


class CheckRequest(BaseModel):
    sentences: list[CheckSentence] = Field(min_length=1, max_length=60)


class SectionDraftRequest(BaseModel):
    section: str = Field(pattern="^(introduction|literature_review|discussion)$")
    instructions: str = Field(default="", max_length=1000)
    own_results: str = Field(default="", max_length=6000)


class PolishRequest(BaseModel):
    text: str = Field(min_length=10, max_length=6000)


class AddPapersRequest(BaseModel):
    text: str = Field(min_length=3, max_length=60000)    # DOIs, titles, reference list, BibTeX or RIS
    origin_detail: str = Field(default="Other source", max_length=80)


class ChatRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)


class DraftRequest(BaseModel):
    style: str = Field(default="apa", pattern="^(apa|ieee)$")


class ColumnRequest(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    instruction: str = Field(default="", max_length=400)


class ResearchJobResponse(BaseModel):
    job_id: str
    status: str
    message: str


# ──────────────────────────────────────────────
# Endpoints
# ──────────────────────────────────────────────

@app.post("/api/research", response_model=ResearchJobResponse)
async def start_research(request: ResearchRequest):
    """Kick off a new research pipeline job."""
    query = request.query.strip()
    if not query:
        raise HTTPException(status_code=400, detail="Query cannot be empty")

    criteria = {k: v for k, v in {"year_from": request.year_from, "year_to": request.year_to,
                                  "notes": request.notes.strip()}.items() if v}
    state = init_state(query, review_size=request.review_size, criteria=criteria,
                       title=request.title.strip() or query[:120])
    job_id = state["job_id"]
    queue: asyncio.Queue = asyncio.Queue()
    jobs[job_id] = state            # visible immediately, filled in as it runs
    job_queues[job_id] = queue
    store.save(state)

    task = asyncio.create_task(_run_job(state, queue))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)

    return ResearchJobResponse(
        job_id=job_id,
        status="queued",
        message="Research pipeline started",
    )


async def _run_job(state: ResearchState, queue: asyncio.Queue):
    """Run the pipeline, streaming every trace event into the job's queue
    and checkpointing to SQLite whenever the orchestrator reports progress."""
    def on_event(event: dict):
        queue.put_nowait(event)
        trace = event.get("trace") or {}
        if trace.get("agent") == "orchestrator":
            store.save(state)

    try:
        await run_pipeline(state["query"], on_event=on_event, state=state)
        await queue.put({"type": "done", "job_id": state["job_id"],
                         "status": state["status"]})
    except Exception as e:
        state["status"] = "failed"
        await queue.put({"type": "error", "detail": str(e)})
    finally:
        store.save(state)


@app.post("/api/research/import", response_model=ResearchJobResponse)
async def import_project(
    topic: str = Form(""), references: str = Form(""), review_size: str = Form("quick"),
    year_from: Optional[int] = Form(None), year_to: Optional[int] = Form(None), notes: str = Form(""),
    manuscript: Optional[UploadFile] = File(None), pdfs: list[UploadFile] = File(default_factory=list),
):
    """Start a project from the researcher's own manuscript, references and PDFs:
    import them, then search for related work (and follow their citations)."""
    if review_size not in retrieval.PRESETS:
        raise HTTPException(status_code=400, detail="Unknown review size")
    parsed = None
    if manuscript is not None and manuscript.filename:
        data = await manuscript.read(31 * 1024 * 1024)
        if len(data) > 30 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="Manuscripts up to 30 MB")
        try:
            parsed = manuscript_import.parse(data, manuscript.filename)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))
    query = topic.strip() or (parsed or {}).get("title") or ""
    if not query:
        raise HTTPException(status_code=400, detail="Say what the paper is about, or upload a manuscript with a title")
    ref_items = resolve.parse_citations("\n\n".join(filter(None, [(parsed or {}).get("references_text", ""), references.strip()])))
    pdf_data = []
    for f in pdfs[:20]:
        b = await f.read(31 * 1024 * 1024)
        if b.startswith(b"%PDF") and len(b) <= 30 * 1024 * 1024:
            pdf_data.append((f.filename or "paper.pdf", b))

    criteria = {k: v for k, v in {"year_from": year_from, "year_to": year_to, "notes": notes.strip()}.items() if v}
    state = init_state(query[:500], review_size=review_size, criteria=criteria,
                       title=((parsed or {}).get("title") or query)[:120])
    if parsed:
        state["manuscript"] = {"doc": parsed["doc"], "style": "apa", "version": 1,
                               "updated_at": datetime.now().isoformat(timespec="seconds"), "imported": True}
    state["seed_context"] = (parsed or {}).get("abstract", "")[:2000]
    queue: asyncio.Queue = asyncio.Queue()
    jobs[state["job_id"]] = state
    job_queues[state["job_id"]] = queue
    store.save(state)
    task = asyncio.create_task(_run_import(state, queue, ref_items, pdf_data))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return ResearchJobResponse(job_id=state["job_id"], status="queued", message="Import started")


async def _run_import(state: ResearchState, queue: asyncio.Queue, ref_items: list[dict], pdf_data: list):
    """Import the researcher's references and PDFs, link the manuscript's
    citations, then run the normal pipeline and a citation search."""
    def on_event(event: dict):
        queue.put_nowait(event)
        if (event.get("trace") or {}).get("agent") == "orchestrator":
            store.save(state)

    bind_job(state, on_event)
    state["status"], state["stage"] = "retrieving", "importing"
    try:
        library.ensure(state)
        numbered: dict[int, str] = {}
        if ref_items:
            add_trace(state, "import", "references", f"Looking up {len(ref_items)} reference(s) from your manuscript", "started")
            resolved = await resolve.resolve_many(ref_items)
            search = library.new_search(state, "import", "Your manuscript's references", [], [])
            missing = 0
            for n, (item, paper) in enumerate(resolved, 1):
                if not paper:
                    missing += 1
                    continue
                entry = library.find(state, paper)
                if not entry:
                    new, _ = library.add_records(state, [paper], origin="other", origin_detail="Your manuscript's references", search=search)
                    entry = new[0]
                else:
                    search["duplicates"] += 1
                rec = library.include(state, entry, by="user")
                numbered[n] = rec["id"]
            search["included"] = len(set(numbered.values()))
            add_trace(state, "import", "references_done",
                      f"Found {len(numbered)} of {len(ref_items)} references"
                      + (f"; {missing} couldn't be matched in OpenAlex, Semantic Scholar or Crossref" if missing else ""),
                      "completed" if numbered else "failed")
        for name, data in pdf_data:
            try:
                pages = ft.pdf_pages(data)
                guess = resolve.guess_from_pdf(pages, ft.pdf_title(data))
                paper = await resolve.resolve(guess)
                if paper and not ft.looks_like(pages, paper["title"]):
                    paper = None
                paper = paper or resolve.paper_from_pdf(pages, guess["title"] or name)
                entry = library.find(state, paper)
                if not entry:
                    s = library.new_search(state, "manual", "Your PDFs", [], [])
                    new, _ = library.add_records(state, [paper], origin="other", origin_detail="Your PDFs", search=s)
                    entry = new[0]
                    s["included"] = 1
                rec = library.include(state, entry, by="user")
                store.save_fulltext(state["job_id"], rec["id"], "upload", None, pages)
                rec["fulltext"] = fulltext_agent._meta(pages, "upload", None)
                add_trace(state, "import", "pdf", f"{name}: added as {rec['id']}", "info")
            except Exception as e:
                add_trace(state, "import", "pdf_failed", f"{name}: {e}", "failed")
        if state.get("manuscript") and state["papers"]:
            n = manuscript_import.link_citations(state["manuscript"]["doc"], numbered, state["papers"])
            add_trace(state, "import", "citations", f"Linked {n} in-text citation(s) in your manuscript to the library", "info")
        if state["papers"]:
            titles = "; ".join(p["title"][:90] for p in state["papers"][:25])
            state["seed_context"] = (state.get("seed_context") or "") + f"\nPapers the author already cites: {titles}"
        store.save(state)

        await run_pipeline(state["query"], on_event=on_event, state=state)
        if state["status"] == "done" and library.user_chosen(state):
            await snowball_agent.snowball(state, sorted(library.user_chosen(state)), max_new=10)
            await extract_new(state, [p for p in state["papers"]
                                      if not any(e["paper_id"] == p["id"] for e in state["extractions"])])
            if state.get("synthesis"):
                state["stale"]["synthesis"] = True
        await queue.put({"type": "done", "job_id": state["job_id"], "status": state["status"]})
    except Exception as e:
        state["status"] = "failed"
        add_trace(state, "orchestrator", "pipeline_failed", f"Import failed: {type(e).__name__}: {e}", "failed")
        await queue.put({"type": "error", "detail": str(e)})
    finally:
        store.save(state)


@app.post("/api/research/{job_id}/snowball")
async def citation_search(job_id: str, request: SnowballRequest):
    """Follow citations from the included papers (background)."""
    state = _idle_project(job_id)
    if not state["papers"]:
        raise HTTPException(status_code=409, detail="This project has no papers yet")

    async def work():
        new = await snowball_agent.snowball(state, request.paper_ids or None, request.direction, request.max_new)
        await extract_new(state, [p for p in state["papers"] if p["id"] in new])
        return {"added": len(new)}

    return _library_task(state, "snowball", "Following citations", work)


@app.get("/api/research/{job_id}/stream")
async def stream_research(job_id: str):
    """SSE endpoint — streams live agent trace events."""
    if job_id not in job_queues:
        raise HTTPException(status_code=404, detail="Job not found")

    queue = job_queues[job_id]

    async def event_generator():
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=15)
            except asyncio.TimeoutError:
                yield f"data: {json.dumps({'type': 'heartbeat'})}\n\n"
                continue

            yield f"data: {json.dumps(event)}\n\n"
            if event.get("type") in ("done", "error"):
                break

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/api/research")
async def list_research(limit: int = 200):
    """Projects, most recently updated first (from the database)."""
    return [{**r, "title": r.get("title") or r["query"]} for r in store.list_jobs(limit)]


def _load(job_id: str) -> ResearchState:
    state = jobs.get(job_id) or store.load(job_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return library.ensure(state)


@app.patch("/api/research/{job_id}")
async def rename_project(job_id: str, request: ProjectPatch):
    state = _load(job_id)
    state["title"] = request.title.strip()
    store.save(state)
    return {"ok": True, "title": state["title"]}


@app.delete("/api/research/{job_id}")
async def delete_project(job_id: str):
    state = _load(job_id)
    if state["status"] not in ("done", "failed"):
        raise HTTPException(status_code=409, detail="This research is still running")
    jobs.pop(job_id, None)
    job_queues.pop(job_id, None)
    store.delete(job_id)
    return {"ok": True}


@app.get("/api/research/{job_id}/result")
async def get_result(job_id: str):
    """Get results for a job (complete, failed, or partial while running)."""
    state = _load(job_id)

    return {
        "job_id": state["job_id"],
        "title": state.get("title") or state["query"],
        "review_size": state.get("review_size"),
        "criteria": state.get("criteria") or {},
        "library": [library.light(e) for e in state["library"]],
        "prisma": prisma.compute(state),
        "stale": state.get("stale") or {},
        "library_job": state.get("library_job"),
        "query": state["query"],
        "status": state["status"],
        "stage": state["stage"],
        "domain": state.get("domain", ""),
        "search_log": state.get("search_log", []),
        "screening": state.get("screening"),
        "papers": state["papers"],
        "extractions": state["extractions"],
        "synthesis": state["synthesis"],
        "critic_log": state["critic_log"],
        "agent_trace": state["agent_trace"],
        "metrics": state["metrics"],
        "columns": state.get("columns", []),
        "draft": state.get("draft"),
        "fulltext_job": state.get("fulltext_job"),
    }


def _finished_job(job_id: str) -> ResearchState:
    """A job that exists and is no longer running (columns/export need stable data)."""
    state = jobs.get(job_id) or store.load(job_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Job not found")
    if state["status"] not in ("done", "failed"):
        raise HTTPException(status_code=409, detail="This research is still running")
    if not state["extractions"]:
        raise HTTPException(status_code=409, detail="This research has no extractions")
    state.setdefault("columns", [])
    return library.ensure(state)


def _idle_project(job_id: str) -> ResearchState:
    """A finished project with no library task running (library edits need a stable state)."""
    state = _load(job_id)
    if state["status"] not in ("done", "failed"):
        raise HTTPException(status_code=409, detail="This research is still running")
    if (state.get("library_job") or {}).get("status") == "running":
        raise HTTPException(status_code=409, detail="Wait for the current library task to finish")
    state.setdefault("columns", [])
    jobs[job_id] = state                    # keep the live object while tasks run
    return state


def _library_task(state: ResearchState, kind: str, label: str, work) -> dict:
    """Run `work()` in the background; progress and result in state["library_job"]."""
    job = state["library_job"] = {"id": uuid.uuid4().hex[:12], "kind": kind, "label": label, "status": "running",
                                  "error": None, "result": None}
    store.save(state)

    async def run():
        bind_job(state, None)               # model usage counts toward this project's cost
        try:
            job["result"] = await work()
            job["status"] = "done"
        except Exception as e:
            job.update(status="failed", error=f"{type(e).__name__}: {e}"[:300])
        finally:
            store.save(state)

    task = asyncio.create_task(run())
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return job


# ──────────────────────────────────────────────
# Library: every record, PRISMA, overrides, extra searches, added papers
# ──────────────────────────────────────────────

@app.get("/api/research/{job_id}/library/{lid}")
async def library_entry(job_id: str, lid: str):
    entry = library.get(_load(job_id), lid)
    if entry is None:
        raise HTTPException(status_code=404, detail="Record not found")
    return {k: v for k, v in entry.items() if k != "_rank"}


@app.post("/api/research/{job_id}/library/{lid}/decision")
async def decide(job_id: str, lid: str, request: DecisionRequest):
    """The researcher overrules (or confirms) a screening decision."""
    state = _idle_project(job_id)
    entry = library.get(state, lid)
    if entry is None:
        raise HTTPException(status_code=404, detail="Record not found")
    reason = request.reason.strip() or None
    bind_job(state, None)
    if request.decision == "include":
        if entry["status"] != "included":
            paper = library.include(state, entry, by="user", reason=reason)
            try:
                await extract_new(state, [paper])
            except LLMQuotaExhausted as e:
                raise HTTPException(status_code=429, detail=str(e))
    else:
        stage = "eligibility" if entry["status"] == "included" or entry["stage"] == "eligibility" \
            else (entry["stage"] or "screening")
        library.exclude(state, entry, stage, reason or "Excluded by reviewer", by="user")
    store.save(state)
    return {"entry": library.light(entry), "prisma": prisma.compute(state)}


@app.post("/api/research/{job_id}/search")
async def search_more(job_id: str, request: SearchMoreRequest):
    """An extra search with the researcher's own keywords and sources (background)."""
    state = _idle_project(job_id)
    queries = [q.strip() for q in request.queries if q.strip()]
    sources = [s for s in request.sources if s in retrieval.SOURCES]
    if not queries or not sources:
        raise HTTPException(status_code=400, detail="Give at least one query and one source")

    async def work():
        new_ids = await retrieval.search_more(state, queries, sources, request.max_new)
        await extract_new(state, [p for p in state["papers"] if p["id"] in new_ids])
        return {"added": len(new_ids)}

    return _library_task(state, "search", f"Searching {', '.join(sources)}", work)


@app.post("/api/research/{job_id}/papers/add")
async def add_papers(job_id: str, request: AddPapersRequest):
    """Papers the researcher found elsewhere: DOIs, titles, a reference list, BibTeX or RIS."""
    state = _idle_project(job_id)
    items = resolve.parse_citations(request.text)
    if not items:
        raise HTTPException(status_code=400, detail="No DOIs, titles or references found in that text")
    if len(items) > 100:
        raise HTTPException(status_code=400, detail="Up to 100 papers at a time")
    origin = request.origin_detail.strip() or "Other source"

    async def work():
        return await _add_resolved(state, items, origin, "manual", f"Added from {origin}")

    return _library_task(state, "add", f"Looking up {len(items)} paper(s)", work)


async def _add_resolved(state: ResearchState, items: list[dict], origin: str, kind: str, label: str) -> dict:
    resolved = await resolve.resolve_many(items)
    search = library.new_search(state, kind, label, [], [])
    added, already, unresolved = [], 0, []
    for item, paper in resolved:
        if not paper:
            unresolved.append((item.get("title") or item.get("raw") or item.get("doi") or "")[:200])
            continue
        existing = library.find(state, paper)
        if existing:
            already += 1
            search["duplicates"] += 1
            if existing["status"] != "included":       # the researcher wants it: include it
                added.append(library.include(state, existing, by="user", reason=f"Also found in {origin}"))
            continue
        new, _ = library.add_records(state, [paper], origin="other", origin_detail=origin, search=search)
        added += [library.include(state, e, by="user") for e in new]
    search["included"] = len(added)
    await extract_new(state, added)
    return {"added": len(added), "already": already, "unresolved": unresolved}


@app.post("/api/research/{job_id}/papers/add-pdf")
async def add_pdf(job_id: str, file: UploadFile = File(...), origin_detail: str = Form("Other source")):
    """A PDF of a paper the researcher has (any paper, not one already in the project)."""
    state = _idle_project(job_id)
    data = await file.read(31 * 1024 * 1024)
    if len(data) > 30 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="PDFs up to 30 MB")
    if not data.startswith(b"%PDF"):
        raise HTTPException(status_code=422, detail="That file isn't a PDF.")
    origin = origin_detail.strip()[:80] or "Other source"

    async def work():
        pages, meta_title = ft.pdf_pages(data), ft.pdf_title(data)
        guess = resolve.guess_from_pdf(pages, meta_title)
        paper = await resolve.resolve(guess)
        if paper and not ft.looks_like(pages, paper["title"]):
            paper = None
        if not paper:
            paper = resolve.paper_from_pdf(pages, guess["title"] or file.filename or "")
        search = library.new_search(state, "manual", f"PDF added from {origin}", [], [])
        existing = library.find(state, paper)
        if existing:
            search["duplicates"] += 1
            rec = library.include(state, existing, by="user") if existing["status"] != "included" \
                else next(p for p in state["papers"] if p["id"] == existing["paper_id"])
        else:
            new, _ = library.add_records(state, [paper], origin="other", origin_detail=origin, search=search)
            rec = library.include(state, new[0], by="user")
            search["included"] = 1
        try:
            info = await fulltext_agent.upload(state, rec, data)
        except ValueError as e:
            info = {"error": str(e)}
        if not any(e["paper_id"] == rec["id"] for e in state["extractions"]):
            await extract_new(state, [rec])
        return {"paper_id": rec["id"], "title": rec["title"], **info}

    return _library_task(state, "add", f"Reading {file.filename or 'PDF'}", work)


@app.post("/api/research/{job_id}/papers/{paper_id}/read")
async def read_paper(job_id: str, paper_id: str):
    """A long-context model reads one paper's whole full text (background)."""
    state = _idle_project(job_id)
    paper = next((p for p in state["papers"] if p["id"] == paper_id), None)
    if paper is None:
        raise HTTPException(status_code=404, detail="Paper not found in this research")
    if (paper.get("fulltext") or {}).get("status") != "available":
        raise HTTPException(status_code=409, detail="Find open-access full text or upload the PDF first")

    async def work():
        replaced = await fulltext_agent.read_in_full(state, paper)
        return {"paper_id": paper_id, "replaced": replaced}

    return _library_task(state, "read", f"Reading {paper_id} in full", work)


# ──────────────────────────────────────────────
# Manuscript: the researcher's own paper, written in Ibid
# ──────────────────────────────────────────────

@app.get("/api/research/{job_id}/manuscript")
async def get_manuscript(job_id: str):
    return _load(job_id).get("manuscript") or {"doc": None, "version": 0, "style": "apa"}


@app.put("/api/research/{job_id}/manuscript")
async def save_manuscript(job_id: str, request: ManuscriptSave):
    """Autosave. `version` must match the stored one, so two open tabs can't overwrite each other."""
    state = _load(job_id)
    current = state.get("manuscript") or {"version": 0}
    if request.version != current.get("version", 0):
        raise HTTPException(status_code=409, detail="This manuscript was changed in another tab. Reload to get the latest version.")
    state["manuscript"] = {"doc": request.doc, "style": request.style, "version": current.get("version", 0) + 1,
                           "updated_at": datetime.now().isoformat(timespec="seconds")}
    store.save(state)
    return {"version": state["manuscript"]["version"], "updated_at": state["manuscript"]["updated_at"]}


@app.post("/api/research/{job_id}/manuscript/check")
async def check_manuscript(job_id: str, request: CheckRequest):
    """Check sentences the author wrote or edited against the papers they cite."""
    state = _load(job_id)
    if not state["papers"]:
        raise HTTPException(status_code=409, detail="This project has no papers yet")
    bind_job(state, None)
    try:
        results = await manuscript_agent.check(state, [s.model_dump() for s in request.sentences])
    except LLMQuotaExhausted as e:
        raise HTTPException(status_code=429, detail=str(e))
    store.save(state)
    return {"results": results, "metrics": state["metrics"]}


@app.post("/api/research/{job_id}/manuscript/draft")
async def draft_manuscript_section(job_id: str, request: SectionDraftRequest):
    """Draft one section from the library (background); the result is inserted by the editor."""
    state = _idle_project(job_id)
    if not state["extractions"]:
        raise HTTPException(status_code=409, detail="This project has no extracted papers yet")

    async def work():
        return await manuscript_agent.draft_section(state, request.section, request.instructions, request.own_results)

    return _library_task(state, "write", f"Drafting the {manuscript_agent.SECTIONS[request.section]['label'].lower()}", work)


@app.post("/api/research/{job_id}/manuscript/polish")
async def polish_text(job_id: str, request: PolishRequest):
    state = _load(job_id)
    bind_job(state, None)
    try:
        out = await manuscript_agent.polish(state, request.text)
    except LLMQuotaExhausted as e:
        raise HTTPException(status_code=429, detail=str(e))
    store.save(state)
    return out


@app.get("/api/research/{job_id}/manuscript/export")
async def export_manuscript(job_id: str, format: str = "docx", style: str = "apa"):
    state = _load(job_id)
    doc = (state.get("manuscript") or {}).get("doc")
    if not doc:
        raise HTTPException(status_code=409, detail="The manuscript is empty")
    if style not in ("apa", "ieee") or format not in ("docx", "latex", "md"):
        raise HTTPException(status_code=400, detail="format must be docx|latex|md, style apa|ieee")
    papers = {p["id"]: p for p in state["papers"]}
    name = "ibid-" + "".join(ch if ch.isalnum() else "-" for ch in (state.get("title") or state["query"])[:40]).strip("-").lower()
    if format == "md":
        return Response(manuscript_export.to_markdown(doc, papers, style), media_type="text/markdown; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}.md"'})
    if format == "docx":
        return Response(manuscript_export.to_docx(doc, papers, style),
                        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        headers={"Content-Disposition": f'attachment; filename="{name}.docx"'})
    return Response(manuscript_export.to_latex_zip(doc, papers, style), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{name}-latex.zip"'})


@app.post("/api/research/{job_id}/synthesis")
async def refresh_synthesis(job_id: str):
    """Re-run synthesis (with the critic) after the library changed."""
    state = _idle_project(job_id)
    if not state["extractions"]:
        raise HTTPException(status_code=409, detail="This research has no extractions")

    async def work():
        await _run_with_critique(synthesis_agent, "synthesis", state, MAX_RETRIES)
        state["stale"]["synthesis"] = False
        return {"claims": len((state.get("synthesis") or {}).get("consensus_findings") or [])}

    return _library_task(state, "synthesis", "Refreshing the synthesis", work)


@app.post("/api/research/{job_id}/columns")
async def add_column(job_id: str, request: ColumnRequest):
    """Add a user-defined column and fill it for every paper."""
    state = _finished_job(job_id)
    if len(state["columns"]) >= 12:
        raise HTTPException(status_code=400, detail="Up to 12 custom columns per research")
    column = make_column(request.name, request.instruction)
    bind_job(state, None)                  # LLM usage is added to this job's metrics
    try:
        cells = await fill_column(state, column)
    except LLMQuotaExhausted as e:
        raise HTTPException(status_code=429, detail=str(e))
    state["columns"].append(column)
    store.save(state)
    return {"column": column, "cells": cells, "metrics": state["metrics"]}


@app.delete("/api/research/{job_id}/columns/{column_id}")
async def delete_column(job_id: str, column_id: str):
    state = _finished_job(job_id)
    state["columns"] = [c for c in state["columns"] if c["id"] != column_id]
    for ext in state["extractions"]:
        (ext.get("custom") or {}).pop(column_id, None)
    store.save(state)
    return {"ok": True}


@app.get("/api/research/{job_id}/export.csv")
async def export_csv(job_id: str):
    """The extraction table as CSV: one row per paper, core + custom columns,
    each value next to its verbatim quote and verification flag."""
    state = _finished_job(job_id)
    papers = {p["id"]: p for p in state["papers"]}
    columns = state["columns"]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["citation_key", "title", "authors", "year", "venue", "doi", "sources",
                "study_type", "sample_size", "population", "intervention", "outcome",
                "direction", "effect_size", "key_finding", "limitations",
                "quotes", "quotes_verified", "confidence"]
               + [h for c in columns for h in (c["name"], f"{c['name']} — quote", f"{c['name']} — verified")])
    for e in state["extractions"]:
        p = papers.get(e["paper_id"], {})
        row = [e["paper_id"], p.get("title", ""), "; ".join(p.get("authors", [])), p.get("year", ""),
               p.get("venue") or "", p.get("doi") or "", "; ".join(p.get("sources", [])),
               e["study_type"], e["sample_size"] or "", e.get("population") or "",
               e.get("intervention") or "", e["outcome_measured"], e["outcome_direction"],
               e.get("effect_size") or "", e.get("key_finding") or "", e.get("limitations") or "",
               " | ".join(e.get("source_quotes") or [e["source_quote"]]),
               "yes" if e["quote_verified"] else "no", f"{e['confidence']:.2f}"]
        for c in columns:
            cell = (e.get("custom") or {}).get(c["id"]) or {}
            row += [cell.get("value") or "", cell.get("quote") or "",
                    "yes" if cell.get("quote_verified") else "no"]
        w.writerow(row)
    name = "".join(ch if ch.isalnum() else "-" for ch in state["query"][:50]).strip("-").lower()
    return Response(content="\ufeff" + buf.getvalue(),  # BOM so Excel reads UTF-8
                    media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="ibid-{name}.csv"'})


@app.post("/api/research/{job_id}/draft")
async def start_draft(job_id: str, request: DraftRequest):
    """Write a verified literature-review section in the background.
    Poll /result: state["draft"]["status"] is running → done | failed."""
    state = _finished_job(job_id)
    if (state.get("draft") or {}).get("status") == "running":
        raise HTTPException(status_code=409, detail="A draft is already being written")
    jobs[job_id] = state                    # keep the live object while the task runs
    state["draft"] = {"status": "running", "stage": "planning", "style": request.style}
    store.save(state)

    async def run():
        bind_job(state, None)               # model usage counts toward this job's cost
        try:
            await write_draft(state, request.style)
        finally:
            store.save(state)

    task = asyncio.create_task(run())
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return {"status": "running"}


@app.get("/api/research/{job_id}/draft/export")
async def export_draft(job_id: str, format: str = "docx", style: str = "apa"):
    state = _finished_job(job_id)
    draft = state.get("draft")
    if not draft or draft.get("status") != "done":
        raise HTTPException(status_code=409, detail="There is no finished draft to export")
    if style not in ("apa", "ieee") or format not in ("docx", "latex", "md"):
        raise HTTPException(status_code=400, detail="format must be docx|latex|md, style apa|ieee")
    papers = {p["id"]: p for p in state["papers"]}
    name = "ibid-review-" + "".join(ch if ch.isalnum() else "-" for ch in state["query"][:40]).strip("-").lower()
    if format == "md":
        return Response(draft_export.to_markdown(draft, papers, style), media_type="text/markdown; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}.md"'})
    if format == "docx":
        return Response(draft_export.to_docx(draft, papers, style),
                        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        headers={"Content-Disposition": f'attachment; filename="{name}.docx"'})
    return Response(draft_export.to_latex_zip(draft, papers, style), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{name}-latex.zip"'})


@app.post("/api/research/{job_id}/fulltext")
async def start_fulltext(job_id: str):
    """Find legal open-access PDFs for every paper and re-extract from them (background)."""
    state = _finished_job(job_id)
    if (state.get("fulltext_job") or {}).get("status") == "running":
        raise HTTPException(status_code=409, detail="Already fetching full text")
    jobs[job_id] = state
    state["fulltext_job"] = {"status": "running", "stage": "fetching", "done": 0, "total": len(state["papers"]), "found": 0}
    store.save(state)

    async def run():
        bind_job(state, None)
        try:
            await fulltext_agent.fetch_all(state)
        finally:
            store.save(state)

    task = asyncio.create_task(run())
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return {"status": "running"}


@app.post("/api/research/{job_id}/papers/{paper_id}/pdf")
async def upload_pdf(job_id: str, paper_id: str, file: UploadFile = File(...)):
    """Use a PDF the researcher has access to (e.g. via their library) for one paper."""
    state = _finished_job(job_id)
    paper = next((p for p in state["papers"] if p["id"] == paper_id), None)
    if paper is None:
        raise HTTPException(status_code=404, detail="Paper not found in this research")
    data = await file.read(31 * 1024 * 1024)
    if len(data) > 30 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="PDFs up to 30 MB")
    jobs[job_id] = state
    bind_job(state, None)
    try:
        info = await fulltext_agent.upload(state, paper, data)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except LLMQuotaExhausted as e:
        raise HTTPException(status_code=429, detail=str(e))
    store.save(state)
    return {**info, "paper": paper}


@app.post("/api/research/{job_id}/papers/{paper_id}/chat")
async def chat_with_paper(job_id: str, paper_id: str, request: ChatRequest):
    """Answer a question from one paper's own text, with verified quotes."""
    state = _finished_job(job_id)
    paper = next((p for p in state["papers"] if p["id"] == paper_id), None)
    if paper is None:
        raise HTTPException(status_code=404, detail="Paper not found in this research")
    jobs[job_id] = state
    bind_job(state, None)
    try:
        entry = await chat_agent.ask(state, paper, request.question.strip())
    except LLMQuotaExhausted as e:
        raise HTTPException(status_code=429, detail=str(e))
    store.save(state)
    return {"entry": entry, "chat": paper["chat"], "metrics": state["metrics"]}


@app.get("/api/health")
async def health():
    """Health check."""
    running = sum(1 for s in jobs.values() if s["status"] not in ("done", "failed"))
    return {"status": "ok", "active_jobs": running}


# ──────────────────────────────────────────────
# Deployed mode: serve the built frontend from the same origin
# ──────────────────────────────────────────────

_STATIC = os.getenv("STATIC_DIR", os.path.join(os.path.dirname(__file__), "static"))
if os.path.isdir(_STATIC):
    app.mount("/assets", StaticFiles(directory=os.path.join(_STATIC, "assets")), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str):
        file = os.path.join(_STATIC, path)
        if path and os.path.isfile(file):
            return FileResponse(file)
        return FileResponse(os.path.join(_STATIC, "index.html"))

# ──────────────────────────────────────────────
# Run
# ──────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8010)
