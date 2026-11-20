"""Serves the built React app (web/dist) from the same service as the API.

- /assets/* are Vite's hashed bundles: cached for a year.
- Other files at the top of web/dist (favicon.svg) are served as they are.
- Any other path that is not under /api returns index.html, so the React router
  handles /teacher, /p/{paper_id} and the rest. Unknown /api paths stay JSON 404s.
"""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

API_PREFIX = "api"
ASSET_CACHE = "public, max-age=31536000, immutable"
INDEX_CACHE = "no-cache"


def mount_web_app(app: FastAPI, web_dir: Path) -> bool:
    """Serve the built frontend from `web_dir`. Returns False (and mounts nothing) if it is not built."""
    index = web_dir / "index.html"
    if not index.is_file():
        return False
    root = web_dir.resolve()

    assets = web_dir / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

        @app.middleware("http")
        async def _cache_assets(request, call_next):  # type: ignore[no-untyped-def]
            """Hashed asset names never change content, so browsers can keep them."""
            response = await call_next(request)
            if request.url.path.startswith("/assets/") and response.status_code == 200:
                response.headers["Cache-Control"] = ASSET_CACHE
            return response

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        """A top-level static file if one exists, otherwise index.html for the React router."""
        if path == API_PREFIX or path.startswith(f"{API_PREFIX}/"):
            raise HTTPException(status_code=404, detail="Not Found")
        if path:
            candidate = (web_dir / path).resolve()
            if candidate.is_file() and candidate.is_relative_to(root):
                return FileResponse(candidate)
        return FileResponse(index, headers={"Cache-Control": INDEX_CACHE})

    return True
