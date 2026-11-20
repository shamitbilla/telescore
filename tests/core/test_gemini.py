"""Tests for GeminiClient retry, fallback and structured output, using a fake SDK client."""

from dataclasses import dataclass, field, replace
from typing import Any

import pytest
from google.genai import errors
from pydantic import BaseModel

from telescore.core.config import GeminiBackend, Settings
from telescore.core.errors import GeminiOutputError, GeminiRequestError, GeminiUnavailableError
from telescore.core.gemini import GeminiClient, backoff_delay, make_genai_client


class Greeting(BaseModel):
    reply: str
    words: int


@dataclass
class FakeResponse:
    text: str
    parsed: Any = None


@dataclass
class FakeModels:
    """Plays back a script: each item is a response or an exception to raise."""

    script: list[Any]
    calls: list[str] = field(default_factory=list)

    def generate_content(self, model: str, contents: Any, config: Any) -> FakeResponse:
        self.calls.append(model)
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@dataclass
class FakeClient:
    models: FakeModels


def _api_error(code: int) -> errors.APIError:
    return errors.APIError(code, {"error": {"code": code, "message": "test", "status": "TEST"}})


def _client(settings: Settings, script: list[Any]) -> tuple[GeminiClient, FakeModels, list[float]]:
    models = FakeModels(script)
    sleeps: list[float] = []
    client = GeminiClient(replace(settings, gemini_max_attempts=3), client=FakeClient(models), sleep=sleeps.append)
    return client, models, sleeps


def test_returns_text(settings: Settings) -> None:
    client, models, _ = _client(settings, [FakeResponse(" hi there ")])
    assert client.generate_text("hello") == "hi there"
    assert models.calls == [settings.gemini_model]


def test_retries_503_then_succeeds(settings: Settings) -> None:
    client, models, sleeps = _client(settings, [_api_error(503), _api_error(429), FakeResponse("ok")])
    assert client.generate_text("hello") == "ok"
    assert models.calls == [settings.gemini_model] * 3
    assert len(sleeps) == 2 and sleeps[1] > sleeps[0] * 0.5


def test_falls_back_to_second_model(settings: Settings) -> None:
    client, models, _ = _client(settings, [_api_error(503)] * 3 + [FakeResponse("from fallback")])
    assert client.generate_text("hello") == "from fallback"
    assert models.calls == [settings.gemini_model] * 3 + [settings.gemini_fallback_model]


def test_gives_up_after_all_models(settings: Settings) -> None:
    client, models, _ = _client(settings, [_api_error(503)] * 6)
    with pytest.raises(GeminiUnavailableError):
        client.generate_text("hello")
    assert len(models.calls) == 6


def test_non_retryable_error_raises_immediately(settings: Settings) -> None:
    client, models, _ = _client(settings, [_api_error(400)])
    with pytest.raises(GeminiRequestError):
        client.generate_text("hello")
    assert len(models.calls) == 1


def test_generate_json_uses_parsed(settings: Settings) -> None:
    client, _, _ = _client(settings, [FakeResponse("", parsed=Greeting(reply="hi", words=1))])
    assert client.generate_json("hello", Greeting) == Greeting(reply="hi", words=1)


def test_generate_json_parses_text(settings: Settings) -> None:
    client, _, _ = _client(settings, [FakeResponse('{"reply": "hi", "words": 1}')])
    assert client.generate_json("hello", Greeting).words == 1


def test_generate_json_bad_output_raises(settings: Settings) -> None:
    client, _, _ = _client(settings, [FakeResponse('{"reply": "hi"}')])
    with pytest.raises(GeminiOutputError):
        client.generate_json("hello", Greeting)


def test_no_duplicate_fallback(settings: Settings) -> None:
    same = replace(settings, gemini_fallback_model=settings.gemini_model)
    assert GeminiClient(same, client=FakeClient(FakeModels([]))).models == [settings.gemini_model]


def test_backoff_grows_and_is_capped() -> None:
    import random

    rng = random.Random(0)
    assert backoff_delay(0, rng) <= 1.0
    assert 4.0 <= backoff_delay(3, rng) <= 8.0
    assert backoff_delay(20, rng) <= 20.0


def test_missing_config_raises(settings: Settings) -> None:
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        make_genai_client(replace(settings, gemini_api_key=None))
    with pytest.raises(ValueError, match="GOOGLE_CLOUD_PROJECT"):
        make_genai_client(replace(settings, gemini_backend=GeminiBackend.VERTEX, google_cloud_project=None))
