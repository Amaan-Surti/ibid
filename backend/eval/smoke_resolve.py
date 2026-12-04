"""Network smoke test for services/resolve.py (no LLM): python -m eval.smoke_resolve"""
import asyncio
from dotenv import load_dotenv
load_dotenv()
from services.resolve import resolve_many, parse_citations

TEXT = """10.18653/v1/N19-1423
Attention is all you need
[3] Gerhardsson A, Akerstedt T, Axelsson J, et al. Effect of sleep deprivation on emotional working memory. J Sleep Res. 2019;28(1):e12744.
[4] Completely made up paper about quantum bananas in medieval economics, Journal of Nothing, 2031."""


async def main():
    items = parse_citations(TEXT)
    for item, paper in await resolve_many(items):
        print("OK " if paper else "-- ", (item.get("raw") or "")[:60], "->",
              (paper or {}).get("title", "")[:70], "| abstract", len((paper or {}).get("abstract") or ""))


if __name__ == "__main__":
    asyncio.run(main())
