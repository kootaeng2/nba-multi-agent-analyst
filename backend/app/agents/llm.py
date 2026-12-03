"""LLM access behind a small interface so the pipeline can run against a fake in tests."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from dataclasses import dataclass, field
from typing import Protocol

import anthropic

import app.config  # noqa: F401  (loads .env before any os.getenv below)

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "claude-opus-5-5"
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class LLMError(RuntimeError):
    pass


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_input_tokens: int = 0
    calls: int = 0


class LLM(Protocol):
    usage: Usage

    async def complete_json(self, *, system: str, user: str, schema: dict, effort: str) -> dict: ...


@dataclass
class AnthropicLLM:
    """Claude via the official SDK.

    - JSON-schema structured output, so every agent reply parses.
    - The shared system prompt (rules + FACTS) is cached; all agents of one game reuse it.
    - fallbacks="default": if a safety classifier declines, the API re-runs the request on
      Anthropic's recommended fallback model instead of returning a refusal.
    """
    model: str = field(default_factory=lambda: os.getenv("AGENT_MODEL", DEFAULT_MODEL))
    max_tokens: int = 16000
    usage: Usage = field(default_factory=Usage)

    def __post_init__(self):
        self.client = anthropic.AsyncAnthropic(max_retries=3)

    async def complete_json(self, *, system: str, user: str, schema: dict, effort: str) -> dict:
        try:
            response = await self.client.beta.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                betas=[FALLBACK_BETA],
                fallbacks="default",
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": user}],
                output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
            )
        except anthropic.AuthenticationError as exc:
            raise LLMError("Anthropic API key missing or invalid (set ANTHROPIC_API_KEY in .env)") from exc
        except anthropic.RateLimitError as exc:
            raise LLMError(f"rate limited after retries: {exc.message}") from exc
        except anthropic.APIStatusError as exc:
            raise LLMError(f"API error {exc.status_code}: {exc.message} (request {exc.request_id})") from exc
        except anthropic.APIConnectionError as exc:
            raise LLMError(f"could not reach the Anthropic API: {exc}") from exc

        u = response.usage
        self.usage.calls += 1
        self.usage.input_tokens += u.input_tokens
        self.usage.output_tokens += u.output_tokens
        self.usage.cache_read_input_tokens += u.cache_read_input_tokens or 0

        if response.stop_reason == "refusal":
            raise LLMError("request declined by the model and its fallback")
        if response.stop_reason == "max_tokens":
            raise LLMError("response truncated at max_tokens")
        text = next((b.text for b in response.content if b.type == "text"), None)
        if text is None:
            raise LLMError("no text block in response")
        return json.loads(text)


# ---- Gemini ---------------------------------------------------------------

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"  # full game run verified 2026-11-04; override with GEMINI_MODEL
GEMINI_RETRIES = 5
GEMINI_BACKOFF_SECONDS = 5.0


def gemini_schema(schema: dict) -> dict:
    """Adapt our JSON schemas for Gemini: integer enums become min/max ranges."""
    if isinstance(schema, list):
        return [gemini_schema(s) for s in schema]
    if not isinstance(schema, dict):
        return schema
    out = {k: gemini_schema(v) for k, v in schema.items()}
    enum = out.get("enum")
    if out.get("type") == "integer" and enum and all(isinstance(e, int) for e in enum):
        del out["enum"]
        out["minimum"], out["maximum"] = min(enum), max(enum)
    return out


@dataclass
class GeminiLLM:
    """Gemini via the google-genai SDK (works on the free tier).

    Free-tier limits are tight, so calls go through a semaphore (GEMINI_MAX_CONCURRENCY, default 2)
    and 429/5xx responses are retried with exponential backoff. There is no refusal fallback and no
    explicit prompt caching here; `effort` only selects the model (see strong_model).
    """
    model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL))
    max_tokens: int = 16384
    max_concurrency: int = field(default_factory=lambda: int(os.getenv("GEMINI_MAX_CONCURRENCY", "2")))
    # Optional stronger model for effort="high" calls (the chief). Quotas are counted per model,
    # so this also moves that call off the main model's requests-per-minute budget.
    strong_model: str | None = field(default_factory=lambda: os.getenv("GEMINI_MODEL_STRONG") or None)
    usage: Usage = field(default_factory=Usage)

    def _model_for(self, effort: str) -> str:
        return self.strong_model if effort == "high" and self.strong_model else self.model

    def __post_init__(self):
        from google import genai  # imported lazily so Anthropic-only setups don't need the package
        key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        if not key:
            raise LLMError("GEMINI_API_KEY is not set (add it to .env)")
        self.client = genai.Client(api_key=key)
        self._sem = asyncio.Semaphore(self.max_concurrency)

    async def complete_json(self, *, system: str, user: str, schema: dict, effort: str) -> dict:
        from google.genai import errors, types

        config = types.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",
            response_json_schema=gemini_schema(schema),
            max_output_tokens=self.max_tokens,
        )
        last: Exception | None = None
        for attempt in range(1, GEMINI_RETRIES + 1):
            try:
                async with self._sem:
                    response = await self.client.aio.models.generate_content(
                        model=self._model_for(effort), contents=user, config=config)
                return self._parse(response)
            except errors.ClientError as exc:
                if exc.code != 429:
                    raise LLMError(f"Gemini API error {exc.code}: {exc.message}") from exc
                last = exc
            except errors.ServerError as exc:
                last = exc
            except json.JSONDecodeError as exc:
                last = exc
            if attempt == GEMINI_RETRIES:
                break
            wait = GEMINI_BACKOFF_SECONDS * 2 ** (attempt - 1)
            logger.warning("Gemini call failed (attempt %d/%d): %s; retrying in %.0fs",
                           attempt, GEMINI_RETRIES, last, wait)
            await asyncio.sleep(wait)
        hint = (" (a daily free-tier quota cannot be fixed by retrying)"
                if getattr(last, "code", None) == 429 else "")
        raise LLMError(f"Gemini call failed after {GEMINI_RETRIES} attempts: {last}{hint}")

    def _parse(self, response) -> dict:
        u = response.usage_metadata
        if u is not None:
            self.usage.calls += 1
            self.usage.input_tokens += u.prompt_token_count or 0
            self.usage.output_tokens += (u.candidates_token_count or 0) + (u.thoughts_token_count or 0)
            self.usage.cache_read_input_tokens += u.cached_content_token_count or 0
        if not response.candidates:
            raise LLMError(f"Gemini returned no candidates (prompt feedback: {response.prompt_feedback})")
        finish = response.candidates[0].finish_reason
        finish_name = getattr(finish, "name", str(finish))
        if finish_name == "MAX_TOKENS":
            raise LLMError("response truncated at max output tokens")
        if finish_name in ("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII"):
            raise LLMError(f"response blocked by Gemini safety filter ({finish_name})")
        text = response.text
        if not text:
            raise LLMError(f"empty Gemini response (finish_reason={finish_name})")
        return json.loads(text)


# ---- provider selection ---------------------------------------------------

def make_llm(provider: str | None = None) -> LLM:
    """LLM_PROVIDER=anthropic|gemini. Unset: Anthropic if its key exists, else Gemini if its key exists."""
    provider = (provider or os.getenv("LLM_PROVIDER") or "").lower()
    if not provider:
        if os.getenv("ANTHROPIC_API_KEY"):
            provider = "anthropic"
        elif os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"):
            provider = "gemini"
        else:
            raise LLMError("no LLM key found: set ANTHROPIC_API_KEY or GEMINI_API_KEY in .env")
    if provider == "anthropic":
        return AnthropicLLM()
    if provider == "gemini":
        return GeminiLLM()
    raise LLMError(f"unknown LLM_PROVIDER {provider!r} (use 'anthropic' or 'gemini')")
