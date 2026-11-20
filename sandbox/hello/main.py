"""Phase 1A smoke test: the smallest FastAPI app, to prove the Cloud Run deploy path works."""

from fastapi import FastAPI

app = FastAPI(title="telescore-hello")


@app.get("/")
def root() -> dict[str, str]:
    """Return a fixed health message."""
    return {"status": "ok", "message": "hello world"}
