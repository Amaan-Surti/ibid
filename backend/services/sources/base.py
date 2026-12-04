"""
Shared plumbing for scholarly source connectors.

Every connector returns papers as plain dicts in one common shape
(see `make_paper`), so the retrieval agent can merge results from
OpenAlex, Semantic Scholar, arXiv, PubMed and Europe PMC without caring
where each paper came from.
"""

from __future__ import annotations
import re
import time
import random
import asyncio
from typing import Optional

import httpx


USER_AGENT = "Veridraft/0.2 (academic research assistant; mailto:{email})"


def make_paper(
    *,
    source: str,
    title: str,
    abstract: str = "",
    year: Optional[int] = None,
    doi: Optional[str] = None,
    url: Optional[str] = None,
    authors: Optional[list[str]] = None,
    venue: Optional[str] = None,
    citation_count: Optional[int] = None,
    oa_pdf_url: Optional[str] = None,
    external_ids: Optional[dict] = None,
) -> dict:
    """Normalise one search hit into the common paper shape."""
    return {
        "id": "",                          # citation key, assigned after dedup
        "title": clean_text(title) or "Untitled",
        "abstract": clean_text(abstract),
        "year": int(year) if year else 0,
        "source": source,
        "sources": [source],
        "doi": normalise_doi(doi),
        "url": url,
        "authors": [a for a in (authors or []) if a][:20],
        "venue": clean_text(venue) or None,
        "citation_count": int(citation_count) if citation_count is not None else None,
        "oa_pdf_url": oa_pdf_url,
        "external_ids": {k: str(v) for k, v in (external_ids or {}).items() if v},
        "relevance_score": 0.0,
    }


_TAGS = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")


def clean_text(text: Optional[str]) -> str:
    """Strip markup (JATS/HTML tags) and collapse whitespace."""
    if not text:
        return ""
    return _WS.sub(" ", _TAGS.sub(" ", text)).strip()


def normalise_doi(doi: Optional[str]) -> Optional[str]:
    if not doi:
        return None
    doi = doi.strip().lower()
    for prefix in ("https://doi.org/", "http://doi.org/", "http://dx.doi.org/", "doi:"):
        if doi.startswith(prefix):
            doi = doi[len(prefix):]
    return doi or None


# ──────────────────────────────────────────────
# Per-source politeness: minimum spacing between requests
# ──────────────────────────────────────────────

class Throttle:
    """Ensures at least `interval` seconds between requests to one API."""

    def __init__(self, interval: float):
        self.interval = interval
        self.lock = asyncio.Lock()
        self.last = 0.0

    async def wait(self) -> None:
        async with self.lock:
            delay = self.last + self.interval - time.monotonic()
            if delay > 0:
                await asyncio.sleep(delay + 0.02)
            self.last = time.monotonic()


class SourceError(RuntimeError):
    pass


_client: Optional[httpx.AsyncClient] = None


def client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(timeout=httpx.Timeout(30, connect=10),
                                    follow_redirects=True)
    return _client


async def get(throttle: Throttle, url: str, *, params: Optional[dict] = None,
              headers: Optional[dict] = None, attempts: int = 4) -> httpx.Response:
    """GET with per-source throttling and exponential backoff on 429/5xx."""
    last = ""
    for attempt in range(attempts):
        await throttle.wait()
        try:
            resp = await client().get(url, params=params, headers=headers)
        except (httpx.TimeoutException, httpx.TransportError) as e:
            last = f"{type(e).__name__}"
        else:
            if resp.status_code == 200:
                return resp
            if resp.status_code not in (429, 500, 502, 503, 504):
                raise SourceError(f"HTTP {resp.status_code}: {resp.text[:200]}")
            last = f"HTTP {resp.status_code}"
            retry_after = resp.headers.get("retry-after")
            if retry_after and retry_after.isdigit():
                await asyncio.sleep(min(int(retry_after), 20))
                continue
        await asyncio.sleep(min(2 ** attempt, 10) + random.uniform(0, 0.5))
    raise SourceError(f"gave up after {attempts} attempts ({last})")
