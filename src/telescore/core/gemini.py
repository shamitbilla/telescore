"""GeminiClient: the only place in Telescore that calls Gemini.

- Backend from settings: "api_key" (Gemini API, key from Secret Manager) or "vertex"
  (Vertex AI, enterprise=True with application default credentials).
- Retries 429 and 5xx with exponential backoff and jitter, then falls back to a
  second model before giving up.
- Structured output: callers pass a Pydantic model; the reply is parsed and validated
  against it, so engine code only ever sees typed data.

Rule: Gemini only reads (papers) and writes (reports). It never computes numbers.
No student names are ever sent; students are ids and nicknames stay in the Store.
"""

import logging
import random
import time
from collections.abc import Callable
from typing import TypeVar

from google import genai
from google.genai import errors, types
from pydantic import BaseModel, ValidationError

from telescore.core.config import GeminiBackend, Settings
from telescore.core.errors import GeminiOutputError, GeminiRequestError, GeminiUnavailableError

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

RETRYABLE_STATUS_CODES = frozenset({429, 500, 503, 504})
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
    ) -> None:
        self._client = client if client is not None else make_genai_client(settings)
        self._models = [settings.gemini_model]
        if settings.gemini_fallback_model and settings.gemini_fallback_model != settings.gemini_model:
            self._models.append(settings.gemini_fallback_model)
        self._max_attempts = max(1, settings.gemini_max_attempts)
        self._sleep = sleep
        self._rng = rng or random.Random()

    @property
    def models(self) -> list[str]:
        """Models tried in order: primary first, then fallback."""
        return list(self._models)

    def generate_text(self, contents: types.ContentListUnion, system_instruction: str | None = None) -> str:
        """Return Gemini's plain-text reply to `contents`."""
        config = types.GenerateContentConfig(system_instruction=system_instruction)
        response, _ = self._generate(contents, config)
        return (response.text or "").strip()

    def generate_json(
        self,
        contents: types.ContentListUnion,
        schema: type[T],
        system_instruction: str | None = None,
    ) -> T:
        """Return Gemini's reply parsed into `schema`.

        Raises:
            GeminiUnavailableError: all models kept failing with retryable errors.
            GeminiRequestError: a model refused the request (non-retryable error).
            GeminiOutputError: the reply did not match the schema.
        """
        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            response_mime_type="application/json",
            response_schema=schema,
        )
        response, model = self._generate(contents, config)
        if isinstance(response.parsed, schema):
            return response.parsed
        try:
            return schema.model_validate_json(response.text or "")
        except ValidationError as exc:
            raise GeminiOutputError(f"{model} reply did not match {schema.__name__}: {exc}") from exc

    def _generate(
        self, contents: types.ContentListUnion, config: types.GenerateContentConfig
    ) -> tuple[types.GenerateContentResponse, str]:
        """Call each model in turn, retrying retryable errors. Returns (response, model used)."""
        last_error: errors.APIError | None = None
        for model in self._models:
            for attempt in range(self._max_attempts):
                try:
                    response = self._client.models.generate_content(model=model, contents=contents, config=config)
                    return response, model
                except errors.APIError as exc:
                    if exc.code not in RETRYABLE_STATUS_CODES:
                        raise GeminiRequestError(f"{model} returned {exc.code}: {exc}") from exc
                    last_error = exc
                    is_last = attempt == self._max_attempts - 1
                    logger.warning("Gemini %s returned %s (attempt %d)", model, exc.code, attempt + 1)
                    if not is_last:
                        self._sleep(backoff_delay(attempt, self._rng))
            logger.warning("Gemini %s exhausted retries; trying next model", model)
        raise GeminiUnavailableError(f"all models failed: {', '.join(self._models)}; last error: {last_error}")
