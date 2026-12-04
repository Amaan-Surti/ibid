"""
No-LLM smoke test for the library ledger and PRISMA counts:
python -m eval.smoke_library

Simulates an initial search, an extra search, a hand-added paper and
reviewer overrides, and checks that the PRISMA arithmetic always adds up.
Also loads every saved project to check older runs backfill cleanly.
"""
import asyncio

from state import init_state
from services import library, prisma, store
from services.sources.base import make_paper
from agents import retrieval


def _word(i):
    return "".join("abcdefghij"[int(d)] for d in str(i)).title()


def fake(i, title=None, doi=None, abstract=True, year=2020, authors=None):
    p = make_paper(source="openalex", title=title or f"{_word(i)} effects on {_word(i * 7)} outcomes in {_word(i * 13)} cohorts",
                   abstract=("Long abstract text " * 10) if abstract else "", year=year,
                   doi=doi or f"10.1000/test{i}", authors=authors or [f"Ann {_word(i)}son", f"Bo {_word(i)}berg"])
    return p


async def no_llm_scores(state, candidates):
    for i, c in enumerate(candidates):
        c["relevance_score"] = 0.9 if i % 3 else 0.1      # every third is off-topic


def check(state, label):
    pr = prisma.compute(state)
    d = pr["databases"]
    assert d["identified"] == d["duplicates"] + d["removed_total"] + d["screened"], (label, d)
    assert d["screened"] == d["excluded_screening_total"] + d["sought"], (label, d)
    assert d["sought"] == d["excluded_eligibility_total"] + d["included"], (label, d)
    assert pr["included"] == len(state["papers"]), (label, pr["included"], len(state["papers"]))
    o = pr["other"]
    if o:
        assert o["identified"] == o["duplicates"] + o["removed_total"] + o["sought"], (label, o)
        assert o["sought"] == o["excluded_total"] + o["included"], (label, o)
    print(f"ok  {label}: identified {d['identified']}, screened {d['screened']}, included {pr['included']}"
          + (f", other {o['identified']}" if o else ""))
    return pr


async def main():
    retrieval._score_relevance = no_llm_scores
    state = init_state("test question", review_size="quick", criteria={"year_from": 2015})

    # initial search: 60 hits incl. duplicates, 3 without abstract, 2 too old
    hits = [fake(i) for i in range(50)] + [fake(i) for i in range(5)]          # 5 duplicates
    hits += [fake(100 + i, abstract=False) for i in range(3)] + [fake(200 + i, year=2001) for i in range(2)]
    for r, h in enumerate(hits):
        h["_rank"] = r
    s = library.new_search(state, "initial", "Initial search", ["q"], ["openalex"])
    s["by_source"] = {"openalex": len(hits)}
    await retrieval.screen_and_include(state, s, hits, origin="database", origin_detail="",
                                       screen_limit=40, include_limit=20, per_team=2)
    check(state, "initial search")

    # extra search overlapping the first
    hits2 = [fake(i) for i in range(45, 70)]
    for r, h in enumerate(hits2):
        h["_rank"] = r
    s2 = library.new_search(state, "extra", "Additional search", ["q2"], ["semantic_scholar"])
    s2["by_source"] = {"semantic_scholar": len(hits2)}
    await retrieval.screen_and_include(state, s2, hits2, origin="database", origin_detail="",
                                       screen_limit=40, include_limit=5, per_team=2)
    check(state, "extra search")

    # a paper added by hand, and one that is already in the library
    s3 = library.new_search(state, "manual", "Added by hand", [], [])
    new, dupes = library.add_records(state, [fake(999, title="My colleague's paper on the topic"), fake(1)],
                                     origin="other", origin_detail="Colleague", search=s3)
    for e in new:
        library.include(state, e, by="user")
    assert len(new) == 1 and len(dupes) == 1, (new, dupes)
    check(state, "manual add + duplicate")

    # reviewer overrides both ways
    excluded = next(e for e in state["library"] if e["stage"] == "screening")
    library.include(state, excluded, by="user")
    included = next(e for e in state["library"] if e["status"] == "included" and e["origin"] == "database" and e["decided_by"] == "ai")
    library.exclude(state, included, "eligibility", "Wrong population", by="user")
    pr = check(state, "overrides")
    assert pr["automation"]["user_decisions"] >= 3

    # every saved project backfills and adds up
    n = 0
    for row in store.list_jobs(500):
        st = store.load(row["job_id"])
        library.ensure(st)
        check(st, f"saved {row['job_id'][:8]}")
        n += 1
    print(f"all good ({n} saved projects checked)")


if __name__ == "__main__":
    asyncio.run(main())
