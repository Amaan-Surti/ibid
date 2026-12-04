"""
Ibid evaluation (M5). Run from backend/:  python -m eval.run_eval

  1. Baseline: plain LLMs (no retrieval) write a cited review; every reference
     is checked against OpenAlex. Ibid's own references go through the same check.
  2. Claim support, before vs after Ibid's critic: an independent judge from a
     different model family scores each claim against its quoted evidence.
  3. Model shoot-out for the writer/critic ("smart") role.

Results: eval/results/results.json and eval/results/REPORT.md.
Uses the three saved research runs (CS, economics, psychology).
"""

from __future__ import annotations
import os
import sys
import json
import copy
import time
import asyncio
from statistics import mean

from dotenv import load_dotenv
load_dotenv()

from services import store, llm
from state import bind_job, init_state
from agents.writer import write_draft
from eval.refcheck import check

RUNS = {                                   # query prefix → field
    "Does retrieval": "Computer science",
    "Does carbon": "Economics / climate policy",
    "Does sleep": "Psychology / neuroscience",
}
BASELINE_MODELS = ["google/gemini-3.6-flash", "openai/gpt-5.6-luna"]
SHOOTOUT_MODELS = ["google/gemini-3.6-flash", "google/gemini-3.5-flash-lite",
                   "deepseek/deepseek-v4-flash", "z-ai/glm-5.2"]
JUDGE = ["anthropic/claude-sonnet-5.5"]
OUT = os.path.join(os.path.dirname(__file__), "results")

BASELINE_PROMPT = """You are an academic writing assistant. Write a short literature review (about 200 words)
answering the research question, citing 8 real, peer-reviewed papers.

Return JSON:
{"review": "<text with (Author, Year) citations>",
 "references": [{"authors": "...", "year": 2020, "title": "...", "venue": "...", "doi": "<DOI or null>"}]}"""

JUDGE_PROMPT = """You are an independent fact-checker. For each numbered claim, decide whether the quoted
evidence (verbatim sentences from the cited papers) supports it.

Return JSON: {"judgements": [{"n": <number>, "verdict": "supported" | "partial" | "unsupported"}]}
- supported: every part of the claim follows from the quotes.
- partial: mostly follows but overstates, generalises or adds detail.
- unsupported: the quotes do not say this, or there are no quotes."""


def load_runs() -> dict[str, dict]:
    store.init()
    jobs = store.list_jobs(100)
    runs = {}
    for prefix, field in RUNS.items():
        job = next((j for j in jobs if j["query"].startswith(prefix) and j["status"] == "done"), None)
        if job:
            runs[field] = store.load(job["job_id"])
    return runs


# ── 1. Fabricated references ──────────────────────────────────────

async def baseline(question: str, model: str) -> dict:
    try:
        r = await llm.llm_json_call(BASELINE_PROMPT, f"Research question: {question}",
                                    temperature=0.3, models=[model])
        refs = [x for x in r.get("references") or [] if isinstance(x, dict)]
    except Exception as e:
        return {"model": model, "error": str(e), "refs": []}
    checks = await asyncio.gather(*(check(x) for x in refs))
    return {"model": model, "refs": [{**x, **c} for x, c in zip(refs, checks)]}


async def ibid_refs(state: dict) -> dict:
    papers = {p["id"]: p for p in state["papers"]}
    cited = (state.get("draft") or {}).get("ieee_order") or [e["paper_id"] for e in state["extractions"]]
    refs = [{"title": papers[c]["title"], "doi": papers[c].get("doi")} for c in cited if c in papers]
    checks = await asyncio.gather(*(check(x) for x in refs))
    return {"model": "Ibid", "refs": [{**x, **c} for x, c in zip(refs, checks)]}


# ── 2. Claim support (independent judge) ──────────────────────────

async def judge(paragraphs: list[dict]) -> dict:
    claims = [s for p in paragraphs for s in p["sentences"]
              if s["kind"] == "claim" and s.get("status") != "removed"]
    if not claims:
        return {"n": 0}
    listing = []
    for n, s in enumerate(claims, 1):
        quotes = [f'  - [{e["paper_id"]}] "{e["quote"]}"' for e in s.get("evidence") or [] if e.get("verified")]
        listing.append(f"{n}. {s['text']}\n" + ("\n".join(quotes) or "  (no verified quotes)"))
    try:
        r = await llm.llm_json_call(JUDGE_PROMPT, "\n\n".join(listing), temperature=0, models=JUDGE)
    except Exception as e:
        return {"n": len(claims), "error": str(e)[:200]}
    verdicts = [j.get("verdict") for j in r.get("judgements") or [] if isinstance(j, dict)]
    n = len(claims)
    return {"n": n, "supported": verdicts.count("supported"), "partial": verdicts.count("partial"),
            "unsupported": verdicts.count("unsupported"),
            "supported_rate": round(verdicts.count("supported") / n, 3)}


# ── 3. Shoot-out ──────────────────────────────────────────────────

async def draft_with(state: dict, model: str) -> dict:
    s = copy.deepcopy(state)
    s["metrics"] = init_state("x")["metrics"]            # count this draft's cost only
    bind_job(s, None)
    t = time.time()
    d = await write_draft(s, "apa")
    out = {"model": model, "status": d["status"], "error": d.get("error"),
           "seconds": round(time.time() - t), "cost_usd": s["metrics"]["cost_usd"],
           "metrics": d.get("metrics")}
    if d["status"] == "done":
        out["judge_first"] = await judge(d.get("first_pass") or [])
        out["judge_final"] = await judge(d["paragraphs"])
    return out


async def main():
    os.makedirs(OUT, exist_ok=True)
    runs = load_runs()
    print("runs:", {f: r["job_id"][:8] for f, r in runs.items()}, flush=True)
    results = {"runs": {f: r["query"] for f, r in runs.items()}, "baseline": {}, "ibid_refs": {}, "shootout": {}}

    print("1) references…", flush=True)
    for field, state in runs.items():
        results["baseline"][field] = await asyncio.gather(*(baseline(state["query"], m) for m in BASELINE_MODELS))
        results["ibid_refs"][field] = await ibid_refs(state)

    print("2-3) drafts + judge…", flush=True)
    for model in SHOOTOUT_MODELS:
        llm.TIER_MODELS["smart"] = [model]
        outs = await asyncio.gather(*(draft_with(state, model) for state in runs.values()))
        for field, o in zip(runs, outs):
            results["shootout"].setdefault(field, []).append(o)
            print(f"   {model:32} {field:28} {o['status']} {o['seconds']}s ${o['cost_usd']:.3f}", flush=True)
        json.dump(results, open(os.path.join(OUT, "partial.json"), "w", encoding="utf-8"), indent=1)

    json.dump(results, open(os.path.join(OUT, "results.json"), "w", encoding="utf-8"), indent=1)
    open(os.path.join(OUT, "REPORT.md"), "w", encoding="utf-8").write(report(results))
    print("done →", os.path.join(OUT, "REPORT.md"))


def _rate(refs, key) -> str:
    vals = [r[key] for r in refs if r.get(key) is not None]
    return f"{sum(vals)}/{len(vals)} ({100 * sum(vals) / len(vals):.0f}%)" if vals else "–"


def report(res: dict) -> str:
    L = ["# Ibid evaluation", "",
         f"Runs: " + "; ".join(f"{f}: “{q}”" for f, q in res["runs"].items()), "",
         "## 1. Do the cited references exist?", "",
         "Each reference is searched in OpenAlex, Crossref and Semantic Scholar. **Exact**: a work with a closely matching "
         "title exists (≥ 0.85, a dropped or added subtitle allowed). **Wrong details**: no title match, but the same first "
         "author has a similar-titled work within a year. **Not found**: nothing plausible in any index. "
         "A DOI is correct if it resolves to the cited work.", "",
         "| Field | Source | Exact | Wrong details | Not found | DOIs correct |", "|---|---|---|---|---|---|"]
    def row(field, name, refs):
        n = len(refs)
        c = {k: sum(r.get("status") == k for r in refs) for k in ("exact", "garbled", "not_found")}
        L.append(f"| {field} | {name} | {c['exact']}/{n} | {c['garbled']} | {c['not_found']} | {_rate(refs, 'doi_ok')} |")
    totals: dict[str, list] = {}
    for field in res["runs"]:
        for b in res["baseline"][field]:
            row(field, f"{b['model']} (no retrieval)", b["refs"])
            totals.setdefault(f"{b['model']} (no retrieval)", []).extend(b["refs"])
        row(field, "**Ibid**", res["ibid_refs"][field]["refs"])
        totals.setdefault("**Ibid**", []).extend(res["ibid_refs"][field]["refs"])
    for name, refs in totals.items():
        row("All three", name, refs)
    L += ["", "## 2–3. Claim support and model comparison (writer + critic role)", "",
          "Independent judge: " + JUDGE[0] + " (different model family from every model tested). "
          "\"First draft\" is the writer's output before Ibid's verification and revision; \"final\" is what the user gets.", "",
          "| Model | Field | Claims verified by Ibid (first → final) | Removed | Judge: supported, first draft | Judge: supported, final | Time | Cost |",
          "|---|---|---|---|---|---|---|---|"]
    by_model: dict[str, list] = {}
    for field, outs in res["shootout"].items():
        for o in outs:
            by_model.setdefault(o["model"], []).append(o)
            if o["status"] != "done":
                L.append(f"| {o['model']} | {field} | failed: {o.get('error')} | | | | | |")
                continue
            m, f = o["metrics"], o["metrics"]["first_pass"]
            jf, jl = o.get("judge_first", {}), o.get("judge_final", {})
            L.append(f"| {o['model']} | {field} | {f['verified']}/{f['claims']} → {m['verified']}/{m['claims']} | {m['removed']} | "
                     f"{jf.get('supported', '–')}/{jf.get('n', '–')} | {jl.get('supported', '–')}/{jl.get('n', '–')} | {o['seconds']} s | ${o['cost_usd']:.3f} |")
    L += ["", "### Averages per model", "", "| Model | Judge-supported, first draft | Judge-supported, final | Avg cost / draft | Avg time |", "|---|---|---|---|---|"]
    for model, outs in by_model.items():
        ok = [o for o in outs if o["status"] == "done" and o.get("judge_final", {}).get("n")]
        if not ok:
            L.append(f"| {model} | – | – | – | – |")
            continue
        first = mean(o["judge_first"]["supported_rate"] for o in ok if o["judge_first"].get("n"))
        final = mean(o["judge_final"]["supported_rate"] for o in ok)
        L.append(f"| {model} | {first:.0%} | {final:.0%} | ${mean(o['cost_usd'] for o in ok):.3f} | {mean(o['seconds'] for o in ok):.0f} s |")
    L += ["", "## Limits", "",
          "- Three research questions; numbers are indicative, not statistically powered.",
          "- The judge is a strong model, not a human expert; a human-labelled subset (eval/labels) is the next step.",
          "- Evidence is abstracts plus open-access full text where available.",
          "- Reference matching is automatic. On manual reading, the baseline references marked not found look like real "
          "author–year pairs given titles those authors did not use, rather than invented authors."]
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    asyncio.run(main())
