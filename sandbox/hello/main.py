"""Phase 1A/1B/1C smoke test: the smallest FastAPI app, to prove the Cloud Run deploy path,
one Gemini call, and a Firestore write and read all work.

The Gemini backend is picked by the GEMINI_BACKEND env var:
- "api_key" (default): Gemini API with GEMINI_API_KEY, which Cloud Run injects from
  Secret Manager. The key is never in code or git.
- "vertex": Vertex AI with application default credentials.
"""

import os
from datetime import datetime, timezone

from fastapi import FastAPI
from google import genai
from google.cloud import firestore

PROMPT = "Reply in five words: hello from Gemini"
SMOKE_COLLECTION = "smoke_tests"
SMOKE_DOCUMENT = "hello"

app = FastAPI(title="telescore-hello")


def get_client() -> genai.Client:
    """Return a Gemini client for the backend named in GEMINI_BACKEND.

    "api_key" reads GEMINI_API_KEY. "vertex" reads GOOGLE_CLOUD_PROJECT and
    GOOGLE_CLOUD_LOCATION (default "global") and uses application default credentials.
    Raises ValueError for any other backend name.
    """
    backend = os.environ.get("GEMINI_BACKEND", "api_key")
    if backend == "api_key":
        return genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    if backend == "vertex":
        return genai.Client(
            enterprise=True,
            project=os.environ["GOOGLE_CLOUD_PROJECT"],
            location=os.environ.get("GOOGLE_CLOUD_LOCATION", "global"),
        )
    raise ValueError(f"Unknown GEMINI_BACKEND {backend!r}; use 'api_key' or 'vertex'")


@app.get("/")
def root() -> dict[str, str]:
    """Return a fixed health message."""
    return {"status": "ok", "message": "hello world"}


@app.get("/gemini")
def gemini() -> dict[str, str]:
    """Send one fixed prompt to Gemini and return the model name and reply.

    The model comes from GEMINI_MODEL (default "gemini-3.5-flash-lite").
    """
    model = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
    # Keep a reference: a temporary client can be garbage-collected (closing its
    # HTTP connection) while the request is still in flight.
    client = get_client()
    response = client.models.generate_content(model=model, contents=PROMPT)
    return {"model": model, "reply": (response.text or "").strip()}


@app.get("/db")
def db() -> dict[str, object]:
    """Write a test document to Firestore, read it back, and return what was read.

    Uses the (default) database of the project in GOOGLE_CLOUD_PROJECT, with
    application default credentials. Writes to smoke_tests/hello each time.
    """
    client = firestore.Client(project=os.environ["GOOGLE_CLOUD_PROJECT"])
    ref = client.collection(SMOKE_COLLECTION).document(SMOKE_DOCUMENT)
    written = {"message": "hello from Cloud Run", "written_at": datetime.now(timezone.utc).isoformat()}
    ref.set(written)
    read_back = ref.get().to_dict()
    return {"path": ref.path, "written": written, "read_back": read_back, "match": read_back == written}
