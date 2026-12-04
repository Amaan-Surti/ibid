"""
Human-labelled extraction accuracy.

  python -m eval.labels export   → eval/labels/labels.csv (one row per extracted paper)
  (fill in the human_* columns yourself, reading each abstract — not Ibid's answer)
  python -m eval.labels score    → accuracy per field + Cohen's kappa for direction

The human columns are deliberately blank: these labels have to come from a
person for the numbers to mean anything.
"""

from __future__ import annotations
import os
import sys
import csv
from collections import Counter

from dotenv import load_dotenv
load_dotenv()

from services import store
from eval.run_eval import RUNS

DIR = os.path.join(os.path.dirname(__file__), "labels")
PATH = os.path.join(DIR, "labels.csv")
FIELDS = ["field", "paper_id", "title", "abstract",
          "ibid_study_type", "ibid_direction", "ibid_sample_size", "ibid_quote",
          "human_study_type", "human_direction", "human_sample_size", "human_quote_supports (yes/no)", "notes"]
STUDY_TYPES = ("RCT, cohort, case_control, cross_sectional, in_vitro, animal_model, meta_analysis, "
               "systematic_review, review, case_study, experiment, survey, qualitative, simulation, "
               "benchmark, theoretical, other")


def export() -> None:
    store.init()
    jobs = store.list_jobs(100)
    os.makedirs(DIR, exist_ok=True)
    if os.path.exists(PATH):
        sys.exit(f"{PATH} exists — not overwriting your labels.")
    rows = []
    for prefix, field in RUNS.items():
        job = next((j for j in jobs if j["query"].startswith(prefix) and j["status"] == "done"), None)
        if not job:
            continue
        state = store.load(job["job_id"])
        papers = {p["id"]: p for p in state["papers"]}
        for e in state["extractions"]:
            p = papers.get(e["paper_id"], {})
            rows.append({"field": field, "paper_id": e["paper_id"], "title": p.get("title", ""),
                         "abstract": p.get("abstract", ""), "ibid_study_type": e["study_type"],
                         "ibid_direction": e["outcome_direction"], "ibid_sample_size": e["sample_size"] or "",
                         "ibid_quote": " | ".join(e.get("source_quotes") or [e["source_quote"]])})
    with open(PATH, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"Wrote {len(rows)} papers to {PATH}")
    print(f"Study types: {STUDY_TYPES}")
    print("Directions (relative to the research question): positive, negative, null, mixed, not_reported")


def kappa(a: list[str], b: list[str]) -> float:
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in set(a) | set(b)) / (n * n)
    return (po - pe) / (1 - pe) if pe < 1 else 1.0


def score() -> None:
    with open(PATH, encoding="utf-8-sig") as f:
        rows = [r for r in csv.DictReader(f) if r["human_direction"].strip()]
    if not rows:
        sys.exit("No labelled rows yet — fill in the human_* columns first.")
    norm = lambda s: str(s).strip().lower()
    acc = lambda key: sum(norm(r[f"ibid_{key}"]) == norm(r[f"human_{key}"]) for r in rows) / len(rows)
    sized = [r for r in rows if r["human_sample_size"].strip()]
    quoted = [r for r in rows if r["human_quote_supports (yes/no)"].strip()]
    print(f"Labelled papers: {len(rows)}")
    print(f"Study type accuracy:   {acc('study_type'):.0%}")
    print(f"Direction accuracy:    {acc('direction'):.0%}   "
          f"(Cohen's kappa {kappa([norm(r['ibid_direction']) for r in rows], [norm(r['human_direction']) for r in rows]):.2f})")
    if sized:
        print(f"Sample size exact:     {sum(norm(r['ibid_sample_size']) == norm(r['human_sample_size']) for r in sized) / len(sized):.0%} of {len(sized)}")
    if quoted:
        print(f"Quote supports claim:  {sum(norm(r['human_quote_supports (yes/no)']) == 'yes' for r in quoted) / len(quoted):.0%} of {len(quoted)}")


if __name__ == "__main__":
    {"export": export, "score": score}.get((sys.argv[1:] or ["export"])[0], export)()
