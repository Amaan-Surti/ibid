"""
Unified LLM abstraction layer.

Two providers behind one interface:
  - "openrouter": one OpenAI-compatible API in front of Gemini, DeepSeek, GLM,
    Claude, GPT and free models. OpenRouter itself fails over between the
    models we list, and reports the real cost of every call.
  - "gemini": Google's API directly (google-genai SDK), with our own
    per-model pool, kept because it already works and needs no extra account.

Calls are routed by *tier*:
  - "fast"  → mechanical, high-volume work (query planning, relevance,
              extraction) on a cheap model
  - "smart" → judgement work (synthesis, critic, writing) on a stronger model.
              The critic deliberately runs on a different, stronger model than
              the one whose output it reviews.

Every call goes through a client-side rate limiter and a retry loop, and its
token usage and cost are added to the current job's metrics.
"""

from __future__ import annotations
import os
import re
import json
import time
import random
import asyncio
from collections import deque
from typing import Literal, Optional

import httpx
from dotenv import load_dotenv

from state import add_trace, current_state

load_dotenv()

Tier = Literal["fast", "smart", "deep"]


class LLMQuotaExhausted(RuntimeError):
    """Raised when the API quota/credit cannot be recovered by waiting a short time."""


# ──────────────────────────────────────────────
# Configuration
# ──────────────────────────────────────────────

def _models(var: str, default: str) -> list[str]:
    return [m.strip() for m in os.getenv(var, default).split(",") if m.strip()]


_OPENROUTER_KEY = os.getenv("OPENROUTER_API_KEY", "")
_GEMINI_KEY = os.getenv("GEMINI_API_KEY", "")
PROVIDER = os.getenv("LLM_PROVIDER") or ("openrouter" if _OPENROUTER_KEY else "gemini")

if PROVIDER == "openrouter":
    TIER_MODELS: dict[str, list[str]] = {
        # Screening + extraction (high volume). Haiku 5.5 matched Flash-Lite's
        # screening and extraction at about half the cost (eval/results/FAST_SHOOTOUT.md).
        "fast": _models("LLM_FAST_MODELS", "anthropic/claude-haiku-5.5,google/gemini-3.5-flash-lite"),
        "smart": _models("LLM_SMART_MODELS", "google/gemini-3.6-flash,deepseek/deepseek-v4-flash"),
        # Reading one paper's whole full text (long context, on demand).
        "deep": _models("LLM_DEEP_MODELS", "google/gemini-3.8-flash,google/gemini-3.6-flash"),
    }
else:
    # Gemini direct keeps the original variable names working.
    _primary = os.getenv("LLM_MODEL", "gemini-3.5-flash-lite")
    _fallback = _models("LLM_FALLBACK_MODELS", "")
    TIER_MODELS = {
        "fast": list(dict.fromkeys([_primary] + _fallback)),
        "smart": list(dict.fromkeys(_models("LLM_SMART_MODELS", ",".join([_primary] + _fallback)))),
    }
    TIER_MODELS["deep"] = TIER_MODELS["smart"]

# Requests per minute we allow ourselves (per model for Gemini, overall for
# OpenRouter). Gemini free tier = 5; OpenRouter free models = 20; paid = high.
_RPM = max(1, int(os.getenv("LLM_RPM", "150" if PROVIDER == "openrouter" else "5")))
_MAX_ATTEMPTS = max(1, int(os.getenv("LLM_MAX_ATTEMPTS", "6")))
# Never sleep longer than this for a single retry; beyond it the quota is
# effectively gone and waiting would just hang the UI.
_MAX_WAIT_S = float(os.getenv("LLM_MAX_WAIT_SECONDS", "90"))
_MAX_OUTPUT_TOKENS = int(os.getenv("LLM_MAX_OUTPUT_TOKENS", "8192"))
# "deny" = only route to providers that don't train on / retain prompts.
# Free models usually need "allow".
_DATA_COLLECTION = os.getenv("OPENROUTER_DATA_COLLECTION", "deny")

# Gemini-direct price table (USD per 1M tokens: input, output) for cost
# estimates. OpenRouter reports exact cost, so it doesn't need this.
_GEMINI_PRICES = {
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-3.1-flash-lite": (0.25, 1.50),
    "gemini-3.6-flash": (0.75, 3.75),
    "gemini-3.5-flash": (0.75, 3.75),     # alias served as 3.6-flash
    "gemini-2.5-flash-lite": (0.10, 0.40),
}


def describe() -> str:
    """One-line summary of the active LLM setup (logged at startup)."""
    return (f"provider={PROVIDER} fast={TIER_MODELS['fast']} "
            f"smart={TIER_MODELS['smart']} rpm={_RPM}")


# ──────────────────────────────────────────────
# Rate limiting (sliding 60s window)
# ──────────────────────────────────────────────

class _Slot:
    """A rate-limited lane: one Gemini model, or the whole OpenRouter account."""

    def __init__(self, name: str):
        self.name = name
        self.calls: deque[float] = deque()
        self.blocked_until = 0.0     # after a 429 / 503, rest this lane a while
        self.exhausted = False       # daily quota / credit gone — skip for this process

    def free_at(self, now: float) -> float:
        """Earliest time this lane may be called again."""
        while self.calls and now - self.calls[0] >= 60:
            self.calls.popleft()
        t = self.blocked_until
        if len(self.calls) >= _RPM:
            t = max(t, self.calls[0] + 60.5)
        return t


class _Pool:
    def __init__(self):
        self.slots: dict[str, _Slot] = {}
        self.lock = asyncio.Lock()

    def slot(self, name: str) -> _Slot:
        if name not in self.slots:
            self.slots[name] = _Slot(name)
        return self.slots[name]

    async def acquire(self, names: list[str]) -> _Slot:
        """Reserve a call on the first lane (in priority order) that has
        capacity; if none has, wait for the earliest one to free up."""
        async with self.lock:
            announced = False
            while True:
                live = [self.slot(n) for n in names if not self.slot(n).exhausted]
                if not live:
                    raise LLMQuotaExhausted(
                        f"Quota/credit is used up for every configured model ({', '.join(names)}). "
                        + ("Top up OpenRouter credit, or switch to free models."
                           if PROVIDER == "openrouter" else
                           "Try again tomorrow, use another API key, or add LLM_FALLBACK_MODELS.")
                    )
                now = time.monotonic()
                for s in live:
                    if s.free_at(now) <= now:
                        s.calls.append(now)
                        return s
                soonest = min(live, key=lambda s: s.free_at(now))
                wait = soonest.free_at(now) - now
                if wait > _MAX_WAIT_S:
                    raise LLMQuotaExhausted(
                        f"All models are rate limited for another {wait:.0f}s "
                        f"(> LLM_MAX_WAIT_SECONDS={_MAX_WAIT_S:.0f})."
                    )
                # Announce each real wait once (not on every re-check), and
                # never spin: timers can fire a few ms early on Windows.
                if wait >= 1 and not announced:
                    _notify_wait(f"Pacing to stay under {_RPM} requests/min — "
                                 f"next LLM call in {wait:.0f}s")
                    announced = True
                await asyncio.sleep(max(wait, 0.05) + 0.02)


_pool = _Pool()


# ──────────────────────────────────────────────
# Metrics + trace helpers
# ──────────────────────────────────────────────

def _notify_wait(detail: str) -> None:
    state = current_state()
    if state is not None:
        state["metrics"]["rate_limit_waits"] += 1
        add_trace(state, "llm", "rate_limit_wait", detail, "waiting")


def _record_usage(model: str, tokens_in: int, tokens_out: int, cost: float) -> None:
    state = current_state()
    if state is None:
        return
    m = state["metrics"]
    m["llm_calls"] += 1
    m["tokens_in"] += tokens_in
    m["tokens_out"] += tokens_out
    m["cost_usd"] = round(m["cost_usd"] + cost, 6)
    m["calls_by_model"][model] = m["calls_by_model"].get(model, 0) + 1


class _Retryable(Exception):
    """A failure worth retrying after `wait` seconds (or on another lane)."""

    def __init__(self, reason: str, wait: float, lane_wide: bool = True,
                 exhausted: bool = False):
        super().__init__(reason)
        self.reason = reason
        self.wait = wait
        self.lane_wide = lane_wide   # rest the lane, not just this call
        self.exhausted = exhausted   # the lane will not recover today


_RETRY_DELAY_RE = re.compile(r"retry(?:Delay'?\"?:\s*'?\"?| in )([\d.]+)s", re.I)


# ──────────────────────────────────────────────
# Provider: OpenRouter
# ──────────────────────────────────────────────

_OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
_http: Optional[httpx.AsyncClient] = None


def _http_client() -> httpx.AsyncClient:
    global _http
    if _http is None:
        _http = httpx.AsyncClient(timeout=httpx.Timeout(180, connect=15))
    return _http


async def _call_openrouter(models: list[str], system_prompt: str, user_prompt: str,
                           json_mode: bool, temperature: float, strict_json: bool = True) -> str:
    body = {
        # OpenRouter tries these in order and fails over between them.
        "models": models,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": temperature,
        "max_tokens": _MAX_OUTPUT_TOKENS,
        "usage": {"include": True},
        # Pipeline tiers require native JSON mode; explicitly named models (eval
        # judges, e.g. Claude) may not offer it, so the parser handles their output.
        "provider": {"data_collection": _DATA_COLLECTION, "require_parameters": json_mode and strict_json},
    }
    if json_mode:
        body["response_format"] = {"type": "json_object"}

    try:
        resp = await _http_client().post(
            _OPENROUTER_URL,
            headers={
                "Authorization": f"Bearer {_OPENROUTER_KEY}",
                "HTTP-Referer": "http://localhost:5174",
                "X-Title": "Veridraft",
            },
            json=body,
        )
    except (httpx.TimeoutException, httpx.TransportError) as e:
        raise _Retryable(f"Network error ({type(e).__name__})", 3, lane_wide=False)

    data: dict = {}
    try:
        data = resp.json()
    except ValueError:
        pass
    err = data.get("error") if isinstance(data, dict) else None
    status = resp.status_code if resp.status_code != 200 or not err else int(err.get("code") or 500)

    if status == 200:
        choice = (data.get("choices") or [{}])[0]
        text = (choice.get("message") or {}).get("content") or ""
        usage = data.get("usage") or {}
        _record_usage(data.get("model", models[0]),
                      int(usage.get("prompt_tokens") or 0),
                      int(usage.get("completion_tokens") or 0),
                      float(usage.get("cost") or 0.0))
        if not text.strip():
            raise _Retryable("Empty response", 2, lane_wide=False)
        return text

    message = (err or {}).get("message") or resp.text[:300]
    if status == 402:
        raise _Retryable(f"OpenRouter credit exhausted (402): {message}", 0, exhausted=True)
    if status == 429:
        wait = float(resp.headers.get("retry-after") or 10)
        raise _Retryable(f"Rate limited (429): {message}", wait + 1)
    if status in (408, 500, 502, 503, 504, 520, 524, 529):
        raise _Retryable(f"Upstream unavailable ({status}): {message}", 3)
    if status == 401:
        raise RuntimeError("OPENROUTER_API_KEY is invalid (401). Check backend/.env.")
    raise RuntimeError(f"OpenRouter request failed ({status}): {message}")


# ──────────────────────────────────────────────
# Provider: Gemini direct
# ──────────────────────────────────────────────

_genai_client = None


def _gemini():
    global _genai_client
    if _genai_client is None:
        from google import genai
        from google.genai import types
        _genai_client = genai.Client(
            api_key=_GEMINI_KEY,
            http_options=types.HttpOptions(
                timeout=120_000,  # ms — stop a single hung request from freezing the job
                retry_options=types.HttpRetryOptions(attempts=1),  # we retry ourselves
            ),
        )
    return _genai_client


async def _call_gemini(model: str, system_prompt: str, user_prompt: str,
                       json_mode: bool, temperature: float) -> str:
    from google.genai import types, errors

    config = types.GenerateContentConfig(
        system_instruction=system_prompt,
        temperature=temperature,
        max_output_tokens=_MAX_OUTPUT_TOKENS,
    )
    if json_mode:
        config.response_mime_type = "application/json"

    try:
        # Run the synchronous genai call in a thread pool
        response = await asyncio.to_thread(
            _gemini().models.generate_content,
            model=model, contents=user_prompt, config=config,
        )
    except errors.APIError as e:
        text = str(e)
        if e.code == 429 and ("PerDay" in text or "per day" in text.lower()):
            raise _Retryable(f"Daily quota used up for {model}", 0, exhausted=True)
        if e.code == 429:
            m = _RETRY_DELAY_RE.search(text)
            raise _Retryable(f"Rate limited (429) on {model}", (float(m.group(1)) if m else 20) + 1)
        if e.code in (500, 502, 503, 504):
            raise _Retryable(f"{model} unavailable ({e.code})", 3)
        raise

    u = response.usage_metadata
    tin = (u.prompt_token_count or 0) if u else 0
    tout = ((u.candidates_token_count or 0) + (u.thoughts_token_count or 0)) if u else 0
    pin, pout = _GEMINI_PRICES.get(model, (0.0, 0.0))
    _record_usage(model, tin, tout, (tin * pin + tout * pout) / 1e6)

    if not response.text:
        raise _Retryable("Empty response", 2, lane_wide=False)
    return response.text


# ──────────────────────────────────────────────
# Core LLM call
# ──────────────────────────────────────────────

async def llm_call(
    system_prompt: str,
    user_prompt: str,
    json_mode: bool = False,
    temperature: float = 0.3,
    tier: Tier = "fast",
    models: Optional[list[str]] = None,
) -> str:
    """
    Make one LLM call on the given tier, rate-limited and retried on
    429 / 5xx / network errors, failing over between the tier's models.

    Args:
        system_prompt: The system instruction for the model.
        user_prompt: The user message / task.
        json_mode: If True, requests JSON output from the model.
        temperature: Sampling temperature (lower = more deterministic).
        tier: "fast" (cheap, mechanical) or "smart" (judgement, writing).

    Returns:
        The model's text response.
    """
    explicit = bool(models)                 # evaluation: a named judge / model under test
    models = models or TIER_MODELS[tier]
    # OpenRouter has no Anthropic endpoint for native JSON mode; Claude models
    # follow the JSON instruction and parse_json handles fenced output.
    strict_json = not explicit and not any(m.startswith("anthropic/") for m in models)
    if PROVIDER == "openrouter" and not _OPENROUTER_KEY:
        raise RuntimeError("OPENROUTER_API_KEY not set. Add it to backend/.env "
                           "(https://openrouter.ai/keys) or set LLM_PROVIDER=gemini.")
    if PROVIDER == "gemini" and not _GEMINI_KEY:
        raise RuntimeError("GEMINI_API_KEY not set. Add it to backend/.env "
                           "(https://aistudio.google.com/apikey).")

    # OpenRouter: one lane per tier (it fails over between models itself).
    # Gemini: one lane per model (each has its own quota).
    lanes = [f"openrouter:{'custom' if explicit else tier}"] if PROVIDER == "openrouter" else models

    last: Exception | None = None
    for attempt in range(1, _MAX_ATTEMPTS + 1):
        slot = await _pool.acquire(lanes)
        try:
            if PROVIDER == "openrouter":
                return await _call_openrouter(models, system_prompt, user_prompt,
                                              json_mode, temperature, strict_json=strict_json)
            return await _call_gemini(slot.name, system_prompt, user_prompt,
                                      json_mode, temperature)
        except _Retryable as e:
            last = e
            if e.exhausted:
                slot.exhausted = True
                _notify_wait(f"{e.reason} — trying a fallback if one is configured")
                continue
            backoff = e.wait * (1 if e.lane_wide and "429" in e.reason else attempt)
            backoff += random.uniform(0, 1)
            if backoff > _MAX_WAIT_S:
                raise LLMQuotaExhausted(f"{e.reason}: would need to wait {backoff:.0f}s") from e
            if e.lane_wide:
                slot.blocked_until = time.monotonic() + backoff
            if attempt < _MAX_ATTEMPTS:
                _notify_wait(f"{e.reason} — retrying in {backoff:.0f}s "
                             f"(attempt {attempt + 1}/{_MAX_ATTEMPTS})")
                if not e.lane_wide:
                    await asyncio.sleep(backoff)

    if all(_pool.slot(n).exhausted for n in lanes):
        raise LLMQuotaExhausted(str(last))
    raise RuntimeError(f"LLM call failed after {_MAX_ATTEMPTS} attempts: {last}")


async def llm_json_call(
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.2,
    tier: Tier = "fast",
    models: Optional[list[str]] = None,
) -> dict | list:
    """
    Make an LLM call and parse the response as JSON.
    Falls back to extracting JSON from markdown code fences if needed.
    """
    for attempt in range(2):
        raw = await llm_call(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            json_mode=True,
            temperature=temperature,
            tier=tier,
            models=models,
        )
        try:
            return parse_json(raw)
        except (ValueError, json.JSONDecodeError):
            if attempt == 1:
                raise
            _notify_wait("Model returned malformed JSON — asking again")
    raise AssertionError("unreachable")


def parse_json(raw: str) -> dict | list:
    """Parse model output as JSON, tolerating code fences and surrounding prose."""
    # Try direct parse first
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass

    # Try extracting from markdown code fence
    if "```json" in raw:
        start = raw.index("```json") + 7
        end = raw.find("```", start)
        if end != -1:
            return json.loads(raw[start:end].strip())

    if "```" in raw:
        start = raw.index("```") + 3
        end = raw.find("```", start)
        if end != -1:
            return json.loads(raw[start:end].strip())

    # Last resort: find first balanced { or [
    for i, ch in enumerate(raw):
        if ch in "{[":
            depth = 0
            opener = ch
            closer = "}" if ch == "{" else "]"
            for j in range(i, len(raw)):
                if raw[j] == opener:
                    depth += 1
                elif raw[j] == closer:
                    depth -= 1
                    if depth == 0:
                        return json.loads(raw[i:j+1])
            break

    raise ValueError(f"Could not parse JSON from LLM response: {raw[:200]}")
