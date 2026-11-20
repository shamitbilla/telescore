"""Domain errors. Engine code raises these; the API maps them to HTTP status codes."""


class TelescoreError(Exception):
    """Base class for all Telescore errors."""


class NotFoundError(TelescoreError):
    """A paper, attempt or question id does not exist (HTTP 404)."""


class ConflictError(TelescoreError):
    """The request clashes with current state, e.g. answering a submitted attempt (HTTP 409)."""


class InvalidRequestError(TelescoreError):
    """The request is well formed but not allowed, e.g. a ticked unit id that is not U1-U20 (HTTP 422)."""


class DataFileError(TelescoreError):
    """A data file (question bank or blueprint) is missing or has invalid records."""


class GeminiError(TelescoreError):
    """Base class for Gemini call failures."""


class GeminiUnavailableError(GeminiError):
    """Every model kept returning retryable errors (429/503) after all retries."""


class GeminiRequestError(GeminiError):
    """Gemini refused the request with a non-retryable error (e.g. 400 bad request, 403 key problem)."""


class GeminiOutputError(GeminiError):
    """Gemini answered, but the output did not match the requested schema."""
