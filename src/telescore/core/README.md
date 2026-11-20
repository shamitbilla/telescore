# core

Shared building blocks with no business logic.

- `models.py`: Pydantic models. `Question` (bank format A), `Blueprint` (format B), and the
  runtime records `Paper`, `Attempt`, `Response`, `Report`. Strict: unknown fields fail.
- `syllabus.py`: the 20 JEE Main Physics units, `U1`-`U20`.
- `config.py`: `Settings` from env vars (see `.env.example`).
- `gemini.py`: `GeminiClient`, the only code that calls Gemini. Backend from `GEMINI_BACKEND`
  (`api_key` or `vertex`), retries 429/5xx with backoff, falls back to a second model,
  returns validated Pydantic objects for structured output.
- `errors.py`: domain errors; the API maps them to 404/409/422.
