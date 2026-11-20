"""FastAPI application factory.

Run locally against Firestore and the bucket (after scripts/seed_reference_data.py):
    TELESCORE_STORE=firestore TELESCORE_DIAGRAMS=gcs GOOGLE_CLOUD_PROJECT=telescore-buildathon \\
        uvicorn --factory telescore.api.app:create_app

Run locally with no cloud at all (in-memory store, filled from the data files at startup):
    TELESCORE_DATA_DIR=tests/fixtures uvicorn --factory telescore.api.app:create_app

The built frontend (web/dist, see TELESCORE_WEB_DIR) is served at every non-/api path.

Questions and the active blueprint are read from the Store once at startup and cached.
Missing or invalid reference data stops the app with a clear error.
"""

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from telescore.api.routes import router
from telescore.api.state import AppState
from telescore.api.web import mount_web_app
from telescore.core.config import Settings, StoreBackend, get_settings
from telescore.core.gemini import GeminiClient
from telescore.core.errors import ConflictError, InvalidRequestError, NotFoundError, TelescoreError
from telescore.engine.report_writer import JsonModel
from telescore.storage.base import Store
from telescore.storage.diagrams import DiagramStore, make_diagram_store
from telescore.storage.factory import make_store
from telescore.storage.reference_data import load_reference_data, prepare_reference_data, write_reference_data

logger = logging.getLogger(__name__)

ERROR_STATUS: dict[type[TelescoreError], int] = {
    NotFoundError: 404,
    ConflictError: 409,
    InvalidRequestError: 422,
}


async def _handle_domain_error(_: Request, exc: Exception) -> JSONResponse:
    """Turn engine errors into JSON responses with the right status code."""
    code = next((c for t, c in ERROR_STATUS.items() if isinstance(exc, t)), 500)
    return JSONResponse(status_code=code, content={"detail": str(exc)})


def _bootstrap_memory_store(store: Store, settings: Settings) -> None:
    """Local development only: fill an empty in-memory store from the data files."""
    if store.list_questions():
        return
    logger.info("In-memory store is empty; loading reference data from %s", settings.question_bank_path.parent)
    data = prepare_reference_data(settings.question_bank_path, settings.blueprint_path, settings.diagrams_dir)
    write_reference_data(store, data.questions, data.blueprint)


def _make_gemini(settings: Settings) -> JsonModel | None:
    """The Gemini client for reports, or None (reports then use the plain template)."""
    try:
        return GeminiClient(settings)
    except ValueError as exc:
        logger.warning("Gemini is not configured (%s); reports will use the plain template", exc)
        return None


def _configure_logging() -> None:
    """Send telescore.* INFO logs to stdout (Cloud Logging picks them up). Safe to call twice."""
    app_logger = logging.getLogger("telescore")
    app_logger.setLevel(logging.INFO)
    if not app_logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
        app_logger.addHandler(handler)
        app_logger.propagate = False


def create_app(
    settings: Settings | None = None,
    store: Store | None = None,
    diagrams: DiagramStore | None = None,
    gemini: JsonModel | None = None,
) -> FastAPI:
    """Build the app. Stores and the Gemini client not passed in are built from settings (tests pass fakes)."""
    _configure_logging()
    settings = settings or get_settings()
    store = store or make_store(settings)
    if settings.store_backend is StoreBackend.MEMORY:
        _bootstrap_memory_store(store, settings)
    questions, blueprint = load_reference_data(store)

    app = FastAPI(title="Telescore API", version="0.4.0")
    app.state.telescore = AppState(
        settings=settings,
        store=store,
        diagrams=diagrams or make_diagram_store(settings),
        bank=questions,
        blueprint=blueprint,
        gemini=gemini if gemini is not None else _make_gemini(settings),
    )
    app.include_router(router)
    for error_type in ERROR_STATUS:
        app.add_exception_handler(error_type, _handle_domain_error)
    # Registered last so /api routes always win over the frontend's catch-all.
    if not mount_web_app(app, settings.web_dir):
        logger.info("No built frontend at %s; serving the API only", settings.web_dir)
    return app
