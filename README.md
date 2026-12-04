# Ibid

**Research you can check.** Ibid is a multi-agent research assistant: it searches OpenAlex, Semantic Scholar, arXiv, PubMed and Europe PMC, extracts each paper's findings with the verbatim sentence they rest on, maps consensus and controversy, drafts a literature-review section, and verifies every claim against its source — in code and with an independent critic model. Nothing reaches the user unchecked; anything that fails verification is shown, not hidden.

## Results (from `backend/eval/results/REPORT.md`)

Three research questions (computer science, climate economics, neuroscience), every reference checked against OpenAlex, Crossref and Semantic Scholar:

| | References that exist | DOIs correct |
|---|---|---|
| Gemini 3.6 Flash, no retrieval | 19/24 | 10/19 (53%) |
| GPT-5.6 Luna, no retrieval | 22/24 | 13/18 (72%) |
| **Ibid** | **28/28** | **27/27 (100%)** |

Ibid's verify-and-revise loop raised the share of claims an independent judge model rated as supported from 76% to 89% (Gemini 3.6 Flash as writer). Three questions only: indicative, not statistically powered.

## What it does

| Area | What happens |
|---|---|
| Search | An LLM plans the search per field; all sources are queried in parallel, merged (DOI / title / fuzzy author-title dedup) and screened for relevance. Every query is logged (PRISMA-style counts). |
| Extraction | One call per paper: study type, sample, population, intervention, key finding, direction (relative to the question), limitations, and 1–2 verbatim quotes. Custom columns (Elicit-style) on demand. |
| Verification | Code checks every quote appears verbatim in the source and every cited paper exists; a critic agent reviews each stage; failing work is sent back with the critique (max 2 retries). |
| Full text | Legal open access only: source OA links, Unpaywall, arXiv, Europe PMC XML; or upload your own PDF (title-checked). Passages are ranked by hybrid search (BM25 + embeddings, reciprocal rank fusion). |
| Chat with a paper | Answers only from that paper's text, with verified quotes; says so when the paper doesn't answer. |
| Draft | Outline → write → verify (code + independent model) → revise → remove what still fails. References are built from metadata, never by the model. APA 7 / IEEE; export Word, LaTeX + BibTeX, Markdown. |

## Run locally

Backend (Python 3.11):

```bash
cd backend
pip install -r requirements.txt
cp .env.example .env        # add OPENROUTER_API_KEY, OPENALEX_API_KEY, S2_API_KEY, UNPAYWALL_EMAIL
python -m uvicorn main:app --host 127.0.0.1 --port 8010
```

Frontend (Node 20+):

```bash
cd frontend
npm install
npm run dev -- --port 5174
```

Open http://localhost:5174. The frontend talks to `http://127.0.0.1:8010` (override with `VITE_API_BASE`).

## Deploy (one container)

`Dockerfile` builds the React app and serves it from FastAPI on the same origin.

```bash
docker build -t ibid .
docker run -p 8000:8000 --env-file backend/.env -v ibid-data:/data ibid
```

On Render: New → Blueprint → this repository (`render.yaml`), then enter the API keys as secrets. Use a plan with a persistent disk; on free/ephemeral storage the SQLite database is lost on every restart.

## Evaluate

From `backend/`:

```bash
python -m eval.run_eval          # references vs plain LLMs, claim support before/after the critic, 4-model shoot-out
python -m eval.labels export     # 28-paper sheet for human labels
python -m eval.labels score      # extraction accuracy vs your labels (after filling it in)
```

Results land in `backend/eval/results/REPORT.md`.

## Architecture

```
React (Vite)  ──HTTP/SSE──▶  FastAPI
                               │
                     orchestrator (state machine)
          ┌──────────────┬─────┴───────┬──────────────┐
      retrieval      extraction     synthesis       critic   ← runs after every stage
          │                                            │
   sources/* (OpenAlex, S2, arXiv,          code checks + adversarial LLM
   PubMed, Europe PMC)                       review, retries with feedback
                               │
        writer · full text · chat · columns (on demand)
                               │
                 SQLite (jobs, full texts, embeddings)
```

LLM access goes through OpenRouter (`services/llm.py`): a cheap "fast" tier for mechanical work and a "smart" tier for synthesis, critique and writing, with client-side rate limiting, retries and cost tracking per run.

## Honest limits

- Evidence is abstracts plus whatever open-access full text exists; paywalled papers need a PDF upload.
- The critic and the writer are both language models; verification catches unsupported quotes and citations mechanically, but judgement errors remain possible. Ibid drafts; the researcher remains the author.

---

Built by [Amaan Surti](https://www.linkedin.com/in/amaan-surti-14b072206/) as the CSE703 Agentic AI project at Navrachana University (2026).
