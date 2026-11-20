# api

FastAPI adapter. Routes validate input, call `engine`, and return its result; no logic here.

- `app.py`: `create_app()` factory. Loads questions and the active blueprint from the Store at
  startup and caches them; maps domain errors to HTTP codes.
- `routes.py`: the `/api` routes and their schemas, including `/api/diagrams/{question_id}`.
- `web.py`: serves the built React app (`TELESCORE_WEB_DIR`, default `web/dist`). Non-`/api` paths
  fall back to `index.html`; unknown `/api` paths stay JSON 404s.
- `state.py`: `AppState`, the loaded bank, blueprint, store, Gemini client and report jobs.
- `jobs.py`: `ReportJobs`, a small thread pool with one job per key. Submit starts the student
  report; the report endpoint joins the same job and waits up to 15 s, so on Cloud Run the
  polling request keeps CPU allocated while Gemini writes.

Run: `uvicorn --factory telescore.api.app:create_app`
