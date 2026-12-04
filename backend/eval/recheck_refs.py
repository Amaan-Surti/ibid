"""Re-check saved references with the current checker (no LLM calls):
python -m eval.recheck_refs  → updates results.json and REPORT.md"""
import os
import json
import asyncio
from dotenv import load_dotenv
load_dotenv()
from eval.refcheck import check
from eval.run_eval import OUT, report


async def main():
    path = os.path.join(OUT, "results.json")
    res = json.load(open(path, encoding="utf-8"))
    groups = [b for bs in res["baseline"].values() for b in bs] + list(res["ibid_refs"].values())
    for g in groups:
        refs = g["refs"]
        new = await asyncio.gather(*(check(r) for r in refs))
        g["refs"] = [{**{k: v for k, v in r.items() if k not in ("status", "exists", "doi_ok", "matched_title", "similarity", "index")}, **c}
                     for r, c in zip(refs, new)]
    json.dump(res, open(path, "w", encoding="utf-8"), indent=1)
    open(os.path.join(OUT, "REPORT.md"), "w", encoding="utf-8").write(report(res))
    for field in res["runs"]:
        for g in res["baseline"][field] + [res["ibid_refs"][field]]:
            c = {s: sum(r["status"] == s for r in g["refs"]) for s in ("exact", "garbled", "not_found")}
            print(f"{field[:14]:15} {g['model']:26} {c}")


if __name__ == "__main__":
    asyncio.run(main())
