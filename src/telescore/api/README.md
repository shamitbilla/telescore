# api

FastAPI adapter. Routes validate input, call `engine`, and return its result; no logic here.

- `app.py`: `create_app()` factory. Loads data at startup, maps domain errors to HTTP codes,
  serves `data/diagrams/` at `/diagrams`.
- `routes.py`: the `/api` routes and their request and response schemas.
- `state.py`: `AppState`, the loaded bank, blueprint and store shared by requests.

Run: `uvicorn --factory telescore.api.app:create_app`
