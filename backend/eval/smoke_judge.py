"""Sanity check that the judge model answers: python -m eval.smoke_judge"""
import asyncio
from dotenv import load_dotenv
load_dotenv()
from eval.run_eval import judge

PARA = [{"sentences": [
    {"kind": "claim", "text": "Sleep deprivation impaired emotional working memory accuracy.",
     "evidence": [{"paper_id": "A", "verified": True, "quote": "Sleep deprivation, compared with full night sleep, impaired emotional working memory accuracy, but not reaction times."}]},
    {"kind": "claim", "text": "Sleep deprivation doubled reaction times in every participant.",
     "evidence": [{"paper_id": "A", "verified": True, "quote": "Sleep deprivation, compared with full night sleep, impaired emotional working memory accuracy, but not reaction times."}]},
]}]

print(asyncio.run(judge(PARA)))
