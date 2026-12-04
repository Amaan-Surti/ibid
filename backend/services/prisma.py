"""
PRISMA 2020 flow counts, computed from the project's library and searches.

Two columns, as in the PRISMA 2020 template for new reviews that include
searches of databases and other sources:
  databases — records from the database searches Ibid ran
  other     — records from other methods: citation searching, the
              researcher's own manuscript, papers they added by hand

Every number is derived, never stored, so the diagram always matches the
library — add a paper or overrule a screening decision and it updates.
By construction:
  identified = duplicates + removed before screening + screened
  screened   = excluded at screening + sought
  sought     = excluded at eligibility + included
"""

from __future__ import annotations
from collections import Counter

from services.library import SOURCE_LABELS
from services import llm


def _reasons(entries: list[dict]) -> dict[str, int]:
    return dict(Counter(e.get("reason") or "Other" for e in entries).most_common())


def _add(into: dict, extra: dict) -> dict:
    out = dict(into)
    for k, v in extra.items():
        if v:
            out[k] = out.get(k, 0) + v
    return out


def compute(state: dict) -> dict:
    lib = state.get("library") or []
    searches = state.get("searches") or []
    papers = {p["id"]: p for p in state.get("papers") or []}
    db_search_ids = {s["id"] for s in searches if s["kind"] in ("initial", "extra")}

    def is_db(e):
        return e.get("origin") == "database" or (e.get("origin") is None and e.get("search_id") in db_search_ids)

    db = [e for e in lib if is_db(e)]
    other = [e for e in lib if not is_db(e)]

    # ── Databases ──
    by_source: dict[str, int] = {}
    duplicates = 0
    legacy = Counter()
    for s in searches:
        if s["id"] not in db_search_ids:
            continue
        for src, n in (s.get("by_source") or {}).items():
            label = SOURCE_LABELS.get(src, src)
            by_source[label] = by_source.get(label, 0) + n
        duplicates += s.get("duplicates", 0)
        legacy.update(s.get("legacy") or {})
    legacy.pop("duplicates", None)

    removed = [e for e in db if e["status"] == "excluded" and e["stage"] == "identification"]
    ex_screen = [e for e in db if e["status"] == "excluded" and e["stage"] == "screening"]
    ex_elig = [e for e in db if e["status"] == "excluded" and e["stage"] == "eligibility"]
    inc_db = [e for e in db if e["status"] == "included"]

    removed_reasons = _add(_reasons(removed), {"No abstract": legacy["no_abstract"],
                                               "Ranked below the screening limit": legacy["below_limit"]})
    screen_reasons = _add(_reasons(ex_screen), {"Not relevant (AI screening)": legacy["excluded_screening"]})
    elig_reasons = _add(_reasons(ex_elig), {"Beyond the review-size limit or off-topic": legacy["excluded_eligibility"]})

    n_removed = sum(removed_reasons.values())
    screened = len(db) - len(removed) + legacy["excluded_screening"] + legacy["excluded_eligibility"]
    n_ex_screen = sum(screen_reasons.values())
    sought = screened - n_ex_screen
    no_fulltext = sum(1 for e in inc_db
                      if (papers.get(e.get("paper_id")) or {}).get("fulltext", {}).get("status") != "available")

    databases = {
        "identified_by_source": by_source,
        "identified": sum(by_source.values()),
        "duplicates": duplicates,
        "removed": removed_reasons,
        "removed_total": n_removed,
        "screened": screened,
        "excluded_screening": screen_reasons,
        "excluded_screening_total": n_ex_screen,
        "sought": sought,
        "abstract_only": no_fulltext,
        "assessed": sought,
        "excluded_eligibility": elig_reasons,
        "excluded_eligibility_total": sum(elig_reasons.values()),
        "included": len(inc_db),
    }

    # ── Other methods ──
    o_removed = [e for e in other if e["status"] == "excluded" and e["stage"] == "identification"]
    o_ex = [e for e in other if e["status"] == "excluded" and e["stage"] in ("screening", "eligibility")]
    o_inc = [e for e in other if e["status"] == "included"]
    o_dupes = sum(s.get("duplicates", 0) for s in searches if s["id"] not in db_search_ids)
    by_origin = dict(Counter(e.get("origin_detail") or "Other" for e in other).most_common())
    other_counts = {
        "identified_by_origin": by_origin,
        "identified": len(other) + o_dupes,
        "duplicates": o_dupes,
        "removed": _reasons(o_removed),
        "removed_total": len(o_removed),
        "sought": len(other) - len(o_removed),
        "abstract_only": sum(1 for e in o_inc
                             if (papers.get(e.get("paper_id")) or {}).get("fulltext", {}).get("status") != "available"),
        "assessed": len(other) - len(o_removed),
        "excluded": _reasons(o_ex),
        "excluded_total": len(o_ex),
        "included": len(o_inc),
    }

    overrides = sum(1 for e in lib if e.get("decided_by") == "user")
    return {
        "databases": databases,
        "other": other_counts if other or o_dupes else None,
        "included": len(inc_db) + len(o_inc),
        "with_extraction": len(state.get("extractions") or []),
        "automation": {"screening_model": (llm.TIER_MODELS.get("fast") or ["?"])[0],
                       "user_decisions": overrides},
        "searches": [{k: s.get(k) for k in ("id", "kind", "label", "created_at", "queries", "sources",
                                             "by_source", "duplicates", "screened", "included")}
                     for s in searches],
        "criteria": state.get("criteria") or {},
    }
