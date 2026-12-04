"""
Which model should do Ibid's high-volume "fast" work (screening abstracts and
extracting findings)? python -m eval.fast_shootout

Each candidate runs through the production code path (the fast tier set to
that model alone) on the same inputs:
  screening  — 40 real candidates from a saved project, scored for relevance
  extraction — 8 included papers from each of 3 saved projects
Measured: quote verification (checked by code), JSON failures, agreement with
a stronger reference model (Claude Sonnet 5.5) on screening decisions and on
outcome direction, time and exact cost. Writes eval/results/fast_shootout.json
and FAST_SHOOTOUT.md.
"""
import os
import sys
import json
import time
import asyncio
from dotenv import load_dotenv
load_dotenv()

from state import init_state, bind_job
from services import store, llm, library
from agents import retrieval
from agents.extraction import _extract

CANDIDATES = ["google/gemini-3.5-flash-lite", "anthropic/claude-haiku-5.5",
              "deepseek/deepseek-v4.1-flash", "z-ai/glm-5.3-flash"]
REFERENCE = "anthropic/claude-sonnet-5.5"
SCREEN_PROJECT = "ded4095b-9d66-4bec-8e2a-60617a9fc305"
EXTRACT_PROJECTS = ["ded4095b-9d66-4bec-8e2a-60617a9fc305", "b27496f8-7001-4bcb-b46e-e1f119e4326c",
                    "3883eeaa-e46f-494d-acf4-c4178c8bb3f8"]
OUT = os.path.join(os.path.dirname(__file__), "results")


def screening_set():
    st = library.ensure(store.load(SCREEN_PROJECT))
    pool = [e for e in st["library"] if e["stage"] != "identification" and len(e.get("abstract") or "") >= 100]
    inc = [e for e in pool if e["status"] == "included"][:20]
    exc = [e for e in pool if e["status"] == "excluded"][:20]
    return st["query"], [dict(e) for e in inc + exc]


def extraction_set():
    out = []
    for pid in EXTRACT_PROJECTS:
        st = store.load(pid)
        papers = [p for p in st["papers"] if len(p.get("abstract") or "") >= 100][:8]
        out.append((st["query"], papers))
    return out


async def run_model(model: str, screen_q, screen_items, extract_sets) -> dict:
    llm.TIER_MODELS["fast"] = [model]
    meter = init_state("shootout")
    bind_job(meter, None)
    t0 = time.monotonic()
    res = {"model": model, "screen": {}, "extract": []}

    st = init_state(screen_q)
    items = [dict(e) for e in screen_items]
    try:
        await retrieval._score_relevance(st, items)
        res["screen"] = {e["lid"]: e["relevance_score"] for e in items}
        res["screen_errors"] = sum(1 for t in st["agent_trace"] if t["event"] == "relevance_error")
    except Exception as e:
        res["screen_error"] = f"{type(e).__name__}: {e}"[:200]

    async def one(q, p):
        t = time.monotonic()
        try:
            ext = await _extract(q, p, None, [])
            return {"paper": p["id"], "ok": True, "verified": ext["quote_verified"],
                    "direction": ext["outcome_direction"], "finding": ext["key_finding"],
                    "seconds": round(time.monotonic() - t, 1)}
        except Exception as e:
            return {"paper": p["id"], "ok": False, "error": f"{type(e).__name__}: {e}"[:200]}

    for q, papers in extract_sets:
        res["extract"] += await asyncio.gather(*(one(q, p) for p in papers))
    res["seconds"] = round(time.monotonic() - t0, 1)
    res["cost_usd"] = round(meter["metrics"]["cost_usd"], 4)
    return res


def summarise(results, ref):
    rows = []
    ref_inc = {k for k, v in ref["screen"].items() if v >= retrieval.MIN_RELEVANCE}
    ref_dir = {e["paper"]: e["direction"] for e in ref["extract"] if e.get("ok")}
    for r in results:
        if r["model"] == REFERENCE:
            continue
        inc = {k for k, v in r["screen"].items() if v >= retrieval.MIN_RELEVANCE}
        n = len(ref["screen"]) or 1
        agree = sum(1 for k in ref["screen"] if (k in inc) == (k in ref_inc)) / n if r["screen"] else None
        recall = len(inc & ref_inc) / len(ref_inc) if ref_inc and r["screen"] else None
        ok = [e for e in r["extract"] if e["ok"]]
        rows.append({
            "model": r["model"],
            "screen_agreement": agree, "screen_recall": recall,
            "json_failures": sum(1 for e in r["extract"] if not e["ok"]) + r.get("screen_errors", 0),
            "quotes_verified": sum(e["verified"] for e in ok) / len(ok) if ok else None,
            "direction_agreement": (sum(1 for e in ok if ref_dir.get(e["paper"]) == e["direction"])
                                    / max(1, sum(1 for e in ok if e["paper"] in ref_dir))),
            "cost_usd": r["cost_usd"], "seconds": r["seconds"], "n_extract": len(r["extract"]),
        })
    return rows


def report(rows, ref):
    pct = lambda v: "–" if v is None else f"{v:.0%}"
    lines = ["# Fast-tier model shoot-out", "",
             f"Reference for agreement: {REFERENCE} (screening decisions at relevance ≥ {retrieval.MIN_RELEVANCE}, "
             "and outcome direction). Quote verification is checked by code: the quote must appear verbatim in the abstract.", "",
             "| Model | Screening agreement | Relevant papers kept | Quotes verified | Direction agreement | Failures | Cost (40 screened + 24 extracted) | Time |",
             "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['model']} | {pct(r['screen_agreement'])} | {pct(r['screen_recall'])} | {pct(r['quotes_verified'])} | "
                     f"{pct(r['direction_agreement'])} | {r['json_failures']} | ${r['cost_usd']:.4f} | {r['seconds']:.0f} s |")
    lines += ["", f"Reference run cost ${ref['cost_usd']:.4f}.",
              "Small sample (40 screening decisions, 24 extractions): use it to rule models out, not to rank close ones."]
    return "\n".join(lines)


async def main():
    q, items = screening_set()
    ex = extraction_set()
    print(f"screening {len(items)} candidates; extracting {sum(len(p) for _, p in ex)} papers")
    # `python -m eval.fast_shootout model1 model2` re-runs just those models
    only = sys.argv[1:]
    path = os.path.join(OUT, "fast_shootout.json")
    results = [r for r in json.load(open(path, encoding="utf-8")) if r["model"] not in only]         if only and os.path.exists(path) else []
    for m in [m for m in [REFERENCE] + CANDIDATES if not only or m in only]:
        print("running", m, flush=True)
        results.append(await run_model(m, q, items, ex))
        r = results[-1]
        print(f"  ${r['cost_usd']} {r['seconds']}s  extract ok {sum(e['ok'] for e in r['extract'])}/{len(r['extract'])}"
              f"  verified {sum(e.get('verified', False) for e in r['extract'])}  {r.get('screen_error', '')}", flush=True)
        os.makedirs(OUT, exist_ok=True)
        json.dump(results, open(os.path.join(OUT, "fast_shootout.json"), "w", encoding="utf-8"), indent=1)
    order = [REFERENCE] + CANDIDATES
    results.sort(key=lambda r: order.index(r["model"]))
    json.dump(results, open(path, "w", encoding="utf-8"), indent=1)
    ref = results[0]
    rows = summarise(results, ref)
    open(os.path.join(OUT, "FAST_SHOOTOUT.md"), "w", encoding="utf-8").write(report(rows, ref))
    print(report(rows, ref))


if __name__ == "__main__":
    asyncio.run(main())
