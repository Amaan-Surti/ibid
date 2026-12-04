"""Rebuild REPORT.md from results.json without re-running anything: python -m eval.rebuild_report"""
import os
import json
from eval.run_eval import OUT, report

if __name__ == "__main__":
    res = json.load(open(os.path.join(OUT, "results.json"), encoding="utf-8"))
    open(os.path.join(OUT, "REPORT.md"), "w", encoding="utf-8").write(report(res))
