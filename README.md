# Telescore

An AI test engine for coaching classes. It predicts what the next exam will look like from
past papers, builds tests on that prediction, runs them on students' phones, and tells teachers
and students exactly where marks were lost and what to do next.

Prototype scope: **JEE Main Physics**. Built on Google Cloud (Cloud Run, Firestore) with Google
Gemini via the `google-genai` SDK.

> Status: backend foundation (Phase 2). Frontend and deploy come next.

## Pipeline

| Stage | Where | AI? |
|---|---|---|
| **Paper Reader**: reads official exam PDFs into the question bank | offline job (later) | Gemini reads |
| **Blueprint Predictor**: Bayesian forecast of the next paper per chapter | offline job | no |
| **Paper Maker**: builds a test that follows the blueprint | `engine/paper_maker.py` | no |
| **Test Runner**: the phone test; records answer and time per question | `engine/test_runner.py` | no |
| **Analyzer**: marks lost per chapter, guessing, rushing | later | no |
| **Report Writer**: teacher and student reports from the Analyzer's numbers | later | Gemini writes, code checks every number |

Rule: the LLM never predicts or computes numbers. No student names ever reach a model.

## Layout

```
src/telescore/
  core/      domain models, syllabus (U1-U20), config, GeminiClient
  engine/    business logic, no HTTP: blueprint_view, paper_maker, test_runner
  storage/   Store interface (InMemoryStore, FirestoreStore) and data file loaders
  api/       FastAPI app: thin routes that call engine
tests/       pytest, mirrors src; tests/fixtures has synthetic data in the real formats
data/        question_bank_clean.json, blueprint.json, diagrams/
```

## Run locally

```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/pytest                                     # all tests
TELESCORE_DATA_DIR=tests/fixtures \
  .venv/bin/uvicorn --factory telescore.api.app:create_app --reload
curl localhost:8000/api/health
```

Configuration is env vars only; see `.env.example`. Secrets are never in the repo.

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | liveness and loaded data summary |
| GET | `/api/blueprint` | teacher view of the blueprint |
| POST | `/api/papers` | make a paper: `{"unit_ids": [...], "n": 10, "class_id": "demo-class"}` |
| GET | `/api/papers/{id}` | student-safe paper (no answers) |
| POST | `/api/papers/{id}/attempts` | join with a nickname, returns `attempt_id` |
| PUT | `/api/attempts/{id}/responses` | save answer, time_ms, answer_changes (idempotent) |
| POST | `/api/attempts/{id}/submit` | lock the attempt (idempotent) |
| GET | `/diagrams/{file}` | question diagrams |
