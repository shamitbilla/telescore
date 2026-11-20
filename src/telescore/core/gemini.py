"""GeminiClient: the only place in Telescore that calls Gemini.

- Backend from settings: "api_key" (Gemini API, key from Secret Manager) or "vertex"
  (Vertex AI, enterprise=True with application default credentials).
- Retries 429 and 5xx with exponential backoff and jitter, then falls back to a
  second model before giving up.
- Structured output: callers pass a Pydantic model; the reply is parsed and validated
  against it, so engine code only ever sees typed data.
- Optional thinking level ("minimal" for fast report writing; if a model rejects minimal it
  is asked again with "low", and remembered) and an overall time limit across all retries.

Rule: Gemini only reads (papers) and writes (reports). It never computes numbers.
No student names are ever sent; students are ids and nicknames stay in the Store.
"""

import logging
import random
import time
from collections.abc import Callable
from typing import TypeVar

import httpx  # the transport google-genai uses; a request timeout surfaces as httpx.TimeoutException
from google import genai
from google.genai import errors, types
from pydantic import BaseModel, ValidationError

from telescore.core.config import GeminiBackend, Settings
from telescore.core.errors import GeminiOutputError, GeminiRequestError, GeminiUnavailableError

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

RETRYABLE_STATUS_CODES = frozenset({429, 500, 503, 504})
THINKING_FALLBACK = {types.ThinkingLevel.MINIMAL: types.ThinkingLevel.LOW}
MIN_REQUEST_TIMEOUT_MS = 1000
BASE_DELAY_SECONDS = 1.0
MAX_DELAY_SECONDS = 20.0


def make_genai_client(settings: Settings) -> genai.Client:
    """Build the raw SDK client for the configured backend. Raises ValueError if config is missing."""
    if settings.gemini_backend is GeminiBackend.API_KEY:
        if not settings.gemini_api_key:
            raise ValueError("GEMINI_BACKEND=api_key needs GEMINI_API_KEY")
        return genai.Client(api_key=settings.gemini_api_key)
    if not settings.google_cloud_project:
        raise ValueError("GEMINI_BACKEND=vertex needs GOOGLE_CLOUD_PROJECT")
    return genai.Client(
        enterprise=True,
        project=settings.google_cloud_project,
        location=settings.google_cloud_location,
    )


def backoff_delay(attempt: int, rng: random.Random) -> float:
    """Seconds to wait before retry number `attempt` (0-based): 1, 2, 4, 8... capped, with jitter."""
    delay = min(BASE_DELAY_SECONDS * 2**attempt, MAX_DELAY_SECONDS)
    return delay * rng.uniform(0.5, 1.0)


class GeminiClient:
    """Typed, retrying wrapper around google-genai.

    Args:
        settings: app settings (backend, models, retry count).
        client: an SDK client to use instead of building one (tests pass a fake).
        sleep: function used to wait between retries (tests pass a no-op).
        rng: random source for jitter.
    """

    def __init__(
        self,
        settings: Settings,
        client: genai.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
        rng: random.Random | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._client = client if client is not None else make_genai_client(settings)
        self._models = [settings.gemini_model]
        if settings.gemini_fallback_model and settings.gemini_fallback_model != settings.gemini_model:
            self._models.append(settings.gemini_fallback_model)
        self._max_attempts = max(1, settings.gemini_max_attempts)
        self._sleep = sleep
        self._rng = rng or random.Random()
        self._clock = clock
        self._thinking_override: dict[tuple[str, types.ThinkingLevel], types.ThinkingLevel] = {}

    @property
    def models(self) -> list[str]:
        """Models tried in order: primary first, then fallback."""
        return list(self._models)

    def generate_text(self, contents: types.ContentListUnion, system_instruction: str | None = None) -> str:
        """Return Gemini's plain-text reply to `contents`."""
        config = types.GenerateContentConfig(system_instruction=system_instruction)
        response, _ = self._generate(contents, config, None, None)
        return (response.text or "").strip()

    def generate_json(
        self,
        contents: types.ContentListUnion,
        schema: type[T],
        system_instruction: str | None = None,
        thinking_level: str | None = None,
        timeout_s: float | None = None,
    ) -> T:
        """Return Gemini's reply parsed into `schema`.

        Args:
            contents: the prompt.
            schema: Pydantic model the reply must match.
            system_instruction: optional system prompt.
            thinking_level: "minimal", "low", "medium" or "high"; None leaves the model default.
            timeout_s: limit for the whole call, retries and fallback model included.

        Raises:
            GeminiUnavailableError: all models kept failing with retryable errors, or time ran out.
            GeminiRequestError: a model refused the request (non-retryable error).
            GeminiOutputError: the reply did not match the schema.
        """
        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            response_mime_type="application/json",
            response_schema=schema,
        )
        level = types.ThinkingLevel(thinking_level.upper()) if thinking_level else None
        deadline = self._clock() + timeout_s if timeout_s is not None else None
        response, model = self._generate(contents, config, level, deadline)
        if isinstance(response.parsed, schema):
            return response.parsed
        try:
            return schema.model_validate_json(response.text or "")
        except ValidationError as exc:
            raise GeminiOutputError(f"{model} reply did not match {schema.__name__}: {exc}") from exc

    def _generate(
        self,
        contents: types.ContentListUnion,
        config: types.GenerateContentConfig,
        thinking: types.ThinkingLevel | None,
        deadline: float | None,
    ) -> tuple[types.GenerateContentResponse, str]:
        """Call each model in turn, retrying retryable errors. Returns (response, model used)."""
        last_error: Exception | None = None
        for model in self._models:
            level = self._thinking_override.get((model, thinking), thinking) if thinking else None
            attempt = 0
            while attempt < self._max_attempts:
                call_config = self._with_limits(config, level, deadline)
                try:
                    response = self._client.models.generate_content(model=model, contents=contents, config=call_config)
                    return response, model
                except errors.APIError as exc:
                    if level in THINKING_FALLBACK and exc.code == 400 and "thinking" in str(exc).lower():
                        fallback = THINKING_FALLBACK[level]
                        logger.warning("Gemini %s rejected thinking level %s; using %s", model, level.value, fallback.value)
                        self._thinking_override[(model, level)] = fallback
                        level = fallback
                        continue  # same attempt number, new level
                    if exc.code not in RETRYABLE_STATUS_CODES:
                        raise GeminiRequestError(f"{model} returned {exc.code}: {exc}") from exc
                    last_error = exc
                    logger.warning("Gemini %s returned %s (attempt %d)", model, exc.code, attempt + 1)
                except httpx.TimeoutException as exc:
                    last_error = exc
                    logger.warning("Gemini %s timed out (attempt %d)", model, attempt + 1)
                attempt += 1
                if self._out_of_time(deadline):
                    raise GeminiUnavailableError(f"time limit reached; last error: {last_error}")
                if attempt < self._max_attempts:
                    self._sleep(backoff_delay(attempt - 1, self._rng))
            logger.warning("Gemini %s exhausted retries; trying next model", model)
        raise GeminiUnavailableError(f"all models failed: {', '.join(self._models)}; last error: {last_error}")

    def _out_of_time(self, deadline: float | None) -> bool:
        """True when less than a second of the time limit is left."""
        return deadline is not None and deadline - self._clock() < MIN_REQUEST_TIMEOUT_MS / 1000

    def _with_limits(
        self, config: types.GenerateContentConfig, level: types.ThinkingLevel | None, deadline: float | None
    ) -> types.GenerateContentConfig:
        """A copy of config with the thinking level and the time left as the request timeout."""
        update: dict[str, object] = {}
        if level is not None:
            update["thinking_config"] = types.ThinkingConfig(thinking_level=level)
        if deadline is not None:
            remaining_ms = max(MIN_REQUEST_TIMEOUT_MS, int((deadline - self._clock()) * 1000))
            update["http_options"] = types.HttpOptions(timeout=remaining_ms)
        return config.model_copy(update=update) if update else config
