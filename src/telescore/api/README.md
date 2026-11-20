# api

FastAPI adapter. Routes validate input, call `engine`, and return its result; no logic here.

- `app.py`: `create_app()` factory. Loads questions and the active blueprint from the Store at
  startup and caches them; maps domain errors to HTTP codes.
- `routes.py`: the `/api` routes and their schemas, including `/api/diagrams/{question_id}`.
- `state.py`: `AppState`, the loaded bank, blueprint and store shared by requests.

Run: `uvicorn --factory telescore.api.app:create_app`
