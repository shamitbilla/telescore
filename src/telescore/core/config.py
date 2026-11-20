"""Runtime configuration, read from environment variables only.

See .env.example for every variable. Secrets (GEMINI_API_KEY) are injected by
Cloud Run from Secret Manager and never live in code or git.
"""

import os
from dataclasses import dataclass
from enum import Enum
from functools import lru_cache
from pathlib import Path


class GeminiBackend(str, Enum):
    """How the app reaches Gemini."""

    API_KEY = "api_key"  # Gemini API with a key from Secret Manager (current default)
    VERTEX = "vertex"  # Vertex AI with application default credentials (later)


class StoreBackend(str, Enum):
    """Where papers, attempts, responses and reports are kept."""

    MEMORY = "memory"  # in-process dicts; local development and tests
    FIRESTORE = "firestore"  # Firestore Native mode; Cloud Run


class DiagramBackend(str, Enum):
    """Where question diagram images are read from."""

    LOCAL = "local"  # files in TELESCORE_DIAGRAMS_DIR; local development and tests
    GCS = "gcs"  # private Cloud Storage bucket, read with the service account; Cloud Run


@dataclass(frozen=True)
class Settings:
    """All configuration the app needs, resolved once at startup."""

    gemini_backend: GeminiBackend
    gemini_api_key: str | None
    gemini_model: str
    gemini_fallback_model: str
    gemini_max_attempts: int
    google_cloud_project: str | None
    google_cloud_location: str
    store_backend: StoreBackend
    question_bank_path: Path
    blueprint_path: Path
    diagrams_dir: Path
    diagram_backend: DiagramBackend
    diagrams_bucket: str
    web_dir: Path


def _env(name: str, default: str) -> str:
    """Return an env var, or the default when it is unset or blank."""
    value = os.environ.get(name, "").strip()
    return value or default


def load_settings() -> Settings:
    """Build Settings from the current environment. Raises ValueError on bad enum values."""
    data_dir = Path(_env("TELESCORE_DATA_DIR", "data"))
    return Settings(
        gemini_backend=GeminiBackend(_env("GEMINI_BACKEND", GeminiBackend.API_KEY.value)),
        gemini_api_key=os.environ.get("GEMINI_API_KEY") or None,
        gemini_model=_env("GEMINI_MODEL", "gemini-3.5-flash-lite"),
        gemini_fallback_model=_env("GEMINI_FALLBACK_MODEL", "gemini-3.8-flash"),
        gemini_max_attempts=int(_env("GEMINI_MAX_ATTEMPTS", "4")),
        google_cloud_project=os.environ.get("GOOGLE_CLOUD_PROJECT") or None,
        google_cloud_location=_env("GOOGLE_CLOUD_LOCATION", "global"),
        store_backend=StoreBackend(_env("TELESCORE_STORE", StoreBackend.MEMORY.value)),
        question_bank_path=Path(_env("TELESCORE_QUESTION_BANK", str(data_dir / "question_bank_clean.json"))),
        blueprint_path=Path(_env("TELESCORE_BLUEPRINT", str(data_dir / "blueprint.json"))),
        diagrams_dir=Path(_env("TELESCORE_DIAGRAMS_DIR", str(data_dir / "diagrams"))),
        diagram_backend=DiagramBackend(_env("TELESCORE_DIAGRAMS", DiagramBackend.LOCAL.value)),
        diagrams_bucket=_env("TELESCORE_DIAGRAMS_BUCKET", "telescore-diagrams-buildathon"),
        web_dir=Path(_env("TELESCORE_WEB_DIR", "web/dist")),
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide Settings, read from the environment on first call."""
    return load_settings()
