# Telescore

An AI test engine for coaching classes. It predicts what the next exam will look like from
past papers, builds tests on that prediction, runs them on students' phones, and tells teachers
and students exactly where marks were lost and what to do next.

Prototype scope: **JEE Main Physics**. Built on Google Cloud (Cloud Run, Firestore) with Google
Gemini via the `google-genai` SDK.

**Live:** https://telescore-437523226726.asia-south1.run.app

> Status: Phase 4. The loop works end to end: blueprint, paper, phone test, Analyzer, Gemini
> reports for the student (English and Marathi) and the class, live teacher results.

## Pipeline

| Stage | Where | AI? |
|---|---|---|
| **Paper Reader**: reads official exam PDFs into the question bank | offline job (later) | Gemini reads |
| **Blueprint Predictor**: Bayesian forecast of the next paper per chapter | offline job | no |
| **Paper Maker**: builds a test that follows the blueprint | `engine/paper_maker.py` | no |
| **Test Runner**: the phone test; records answer and time per question | `engine/test_runner.py` | no |
| **Analyzer**: marks lost per chapter, guessing, rushing, predicted score range | `engine/analyzer.py` | no |
| **Report Writer**: teacher and student reports from the Analyzer's numbers | `engine/report_writer.py` | Gemini writes, `engine/number_check.py` checks every number |

Rule: the LLM never predicts or computes numbers. No student names ever reach a model.

How a report is written: the Analyzer computes every number. Gemini gets only that metrics JSON
(students are "the student" or "Student 2", never nicknames) and returns
`{headline, actions[3], chapters[{name, line}]}`. Code then checks every number in the text
against the metrics. One failure gets one retry that names the bad numbers; a second failure,
or Gemini being unavailable, falls back to a plain template built from the metrics. The path
taken (`gemini`, `gemini_retry`, `template`, `translated`) is logged and stored with the report.

## Layout

```
src/telescore/
  core/      domain models, syllabus (U1-U20), config, GeminiClient
  engine/    business logic, no HTTP: blueprint_view, paper_maker, test_runner, analyzer,
             number_check, report_writer, report_service
  storage/   Store interface (InMemoryStore, FirestoreStore) and data file loaders
  api/       FastAPI app: thin routes that call engine; also serves the built frontend
web/         React + TypeScript + Vite + Tailwind; KaTeX for maths, built into web/dist
scripts/     seed_reference_data.py: data files -> Firestore + Cloud Storage
tests/       pytest, mirrors src; tests/fixtures has synthetic data in the real formats
data/        local only, gitignored: question_bank_clean.json, blueprint.json, diagrams/
```

## Where data lives

| Data | Store | Written by |
|---|---|---|
| Questions | Firestore `questions/{question_id}` | seed script |
| Blueprints | Firestore `blueprints/{blueprint_id}`, active one in `config/active_blueprint` | seed script |
| Diagrams | private bucket `gs://telescore-diagrams-buildathon/diagrams/{question_id}`, served at `/api/diagrams/{question_id}` | seed script |
| Papers, attempts, responses | Firestore | the app |
| Reports, with the metrics they were checked against | Firestore `reports/{kind}-{subject_id}-{lang}` | the app |

The app reads questions and the active blueprint once at startup and caches them.

## Run locally

Backend:

```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/pytest                                     # all tests
# No cloud: in-memory store filled from the fixture files
TELESCORE_DATA_DIR=tests/fixtures \
  .venv/bin/uvicorn --factory telescore.api.app:create_app --reload

# Real data: seed once (safe to re-run), then run against Firestore and the bucket
.venv/bin/python scripts/seed_reference_data.py
TELESCORE_STORE=firestore TELESCORE_DIAGRAMS=gcs GOOGLE_CLOUD_PROJECT=telescore-buildathon \
  .venv/bin/uvicorn --factory telescore.api.app:create_app
```

Frontend (Node 22):

```bash
cd web && npm install
npm run dev        # http://localhost:5173, proxies /api to the backend on :8000
npm run build      # type-checks, then writes web/dist
```

After `npm run build`, the backend serves the app itself at http://localhost:8000 (`/`, `/teacher`,
`/p/{paper_id}`, `/blueprint`); any path outside `/api` falls back to `index.html`.

Configuration is env vars only; see `.env.example`. Secrets are never in the repo.

## Pages

| Path | Who | What |
|---|---|---|
| `/` | everyone | pitch and three ways in: Teacher, Student demo, How the blueprint is made |
| `/teacher` | teacher (laptop) | blueprint as chapter cards, tick taught chapters, pick 1-10 questions, make a paper, QR code and link, live results underneath |
| `/teacher/papers/{paper_id}` | teacher | reopen a paper: QR code, live results grid, class report |
| `/p/{paper_id}` | student (phone) | nickname, one question per screen, timer, saved on the phone and synced as they go, submit, then the report (English / मराठी) with a question-by-question review |
| `/blueprint` | everyone | how the blueprint is made (placeholder for now) |

## Deploy

One container image (`Dockerfile`, multi-stage: Node builds `web/`, then a slim Python image serves
the API and `web/dist`). Cloud Build builds it from source; no local Docker needed.

```bash
gcloud run deploy telescore \
  --source . --region asia-south1 \
  --service-account telescore-run@telescore-buildathon.iam.gserviceaccount.com \
  --set-secrets GEMINI_API_KEY=gemini-api-key:latest \
  --set-env-vars GEMINI_BACKEND=api_key,TELESCORE_STORE=firestore,TELESCORE_DIAGRAMS=gcs,TELESCORE_DIAGRAMS_BUCKET=telescore-diagrams-buildathon,GOOGLE_CLOUD_PROJECT=telescore-buildathon \
  --allow-unauthenticated
```

The `telescore-run` service account has `roles/datastore.user` (Firestore), `roles/storage.objectViewer`
on the diagrams bucket, and `roles/secretmanager.secretAccessor` on `gemini-api-key` only.

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | liveness and loaded data summary |
| GET | `/api/blueprint` | teacher view of the blueprint |
| POST | `/api/papers` | make a paper: `{"unit_ids": [...], "n": 5, "class_id": "demo-class"}` (n 1-10, class_id optional) |
| GET | `/api/papers/{id}` | student-safe paper (no answers) |
| POST | `/api/papers/{id}/attempts` | join with a nickname, returns `attempt_id` |
| PUT | `/api/attempts/{id}/responses` | save answer, time_ms, answer_changes (idempotent) |
| POST | `/api/attempts/{id}/submit` | lock the attempt (idempotent) and start its report |
| GET | `/api/attempts/{id}/report?lang=en\|mr` | `status` pending or ready, metrics, report; Marathi translated on first request |
| GET | `/api/papers/{id}/results` | submissions so far, in-progress count, class metrics, cached class report |
| POST | `/api/papers/{id}/report` | write the class report, or return it if no new submissions arrived |
| GET | `/api/diagrams/{question_id}` | a question's diagram, read from the private bucket |
