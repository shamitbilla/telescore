"""FastAPI application factory.

Run locally:
    uvicorn --factory telescore.api.app:create_app --reload

Data files are loaded and validated at startup; a bad file stops the app with a clear error.
"""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from telescore.api.routes import router
from telescore.api.state import AppState
from telescore.core.config import Settings, get_settings
from telescore.core.errors import ConflictError, InvalidRequestError, NotFoundError, TelescoreError
from telescore.core.models import Blueprint, Question
from telescore.storage.base import Store
from telescore.storage.data_files import load_blueprint, load_question_bank
from telescore.storage.factory import make_store

ERROR_STATUS: dict[type[TelescoreError], int] = {
    NotFoundError: 404,
    ConflictError: 409,
    InvalidRequestError: 422,
}


async def _handle_domain_error(_: Request, exc: Exception) -> JSONResponse:
    """Turn engine errors into JSON responses with the right status code."""
    code = next((c for t, c in ERROR_STATUS.items() if isinstance(exc, t)), 500)
    return JSONResponse(status_code=code, content={"detail": str(exc)})


def create_app(
    settings: Settings | None = None,
    store: Store | None = None,
    bank: list[Question] | None = None,
    blueprint: Blueprint | None = None,
) -> FastAPI:
    """Build the app. Anything not passed in is built from settings (tests pass their own)."""
    settings = settings or get_settings()
    state = AppState(
        settings=settings,
        store=store or make_store(settings),
        bank=bank if bank is not None else load_question_bank(settings.question_bank_path),
        blueprint=blueprint or load_blueprint(settings.blueprint_path),
    )

    app = FastAPI(title="Telescore API", version="0.1.0")
    app.state.telescore = state
    app.include_router(router)
    for error_type in ERROR_STATUS:
        app.add_exception_handler(error_type, _handle_domain_error)
    app.mount("/diagrams", StaticFiles(directory=settings.diagrams_dir, check_dir=False), name="diagrams")
    return app
