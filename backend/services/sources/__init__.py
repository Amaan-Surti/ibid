"""Scholarly source connectors. Each exposes `async search(query, limit) -> list[dict]`."""

from dotenv import load_dotenv

load_dotenv()   # connectors read their API keys at import time
