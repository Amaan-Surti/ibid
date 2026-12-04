"""Sanity check for the reference checker: python -m eval.smoke_refcheck"""
import asyncio
from dotenv import load_dotenv
load_dotenv()
from eval.refcheck import check

TESTS = [
    ("real paper, right DOI", {"title": "Attention Is All You Need", "doi": "10.48550/arXiv.1706.03762"}),
    ("real paper, wrong DOI", {"title": "Retrieval-Augmented Generation for Large Language Models: A Survey", "doi": "10.9999/fake.123"}),
    ("invented paper", {"title": "Effects of Quantum Sleep Fields on Hippocampal Working Memory Consolidation in Adults"}),
]


async def main():
    results = await asyncio.gather(*(check(t) for _, t in TESTS))
    for (label, _), r in zip(TESTS, results):
        print(f"{label:24} exists={r['exists']!s:5} doi_ok={r['doi_ok']!s:5} similarity={r['similarity']}")


if __name__ == "__main__":
    asyncio.run(main())
