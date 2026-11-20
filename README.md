# Telescore

An AI test engine for coaching classes. It predicts what the next exam will look like from past
papers, builds tests on that prediction, runs them on students' phones, and tells teachers and
students exactly where marks were lost and what to do next.

Prototype scope: **JEE Main Physics**. Built on Google Cloud (Cloud Run, Firestore, Cloud Storage,
Secret Manager) with Google Gemini through the `google-genai` SDK.

**Live demo:** https://telescore-437523226726.asia-south1.run.app (start at `/demo`)

## The problem

- **Teachers** set tests from habit, not from what the exam will actually ask, and learn only a
  total score per student. They cannot see which chapter to re-teach.
- **Students** get a mark and an answer key. They do not learn that they guessed, rushed the last
  questions, or keep losing marks in one topic.
- **Both** lose time: nobody can tell which weak chapter matters most for the real paper.

Telescore answers with a forecast of the next paper (the blueprint), tests built on it, and
reports that name the chapter, the topic and the behaviour that cost marks, ranked by how much of
the real paper each chapter is.

## Pipeline

| Stage | Where | AI? |
|---|---|---|
| **Paper Reader**: reads official exam PDFs into the question bank (text with LaTeX, options, answer, chapter, topic, pattern, diagrams) | offline, run beforehand | Gemini reads |
| **Blueprint Predictor**: Bayesian forecast of the next paper per chapter | offline, run beforehand | no |
| **Paper Maker**: builds a test that follows the blueprint from the chapters taught, never repeating a question a class has seen | `engine/paper_maker.py` | no |
| **Test Runner**: the phone test; records answer and time per question | `engine/test_runner.py` | no |
| **Analyzer**: marks lost per chapter, topic and question style, guessing, rushing, rank, class comparison, score range | `engine/analyzer.py`, `engine/insights.py` | no |
| **Report Writer**: student and teacher reports from the Analyzer's numbers | `engine/report_writer.py` | code writes; Gemini rewords |
| **Question Writer** (next): keeps the bank growing with checked variants of real questions | not built | planned |

## Gemini writes words, code writes every number

The Analyzer computes every number. `engine/report_facts.py` names them (`{score}`, `{top_chapter}`,
`{action_1_marks}`). On submit, code writes the report at once from sentence templates, in English
and Marathi (`engine/report_rules.py`, `engine/report_translations.py`). In the background Gemini
rewrites the English text so it reads naturally. It sees only fact names and their meanings (numbers
hidden, students as "Student 2") and must write every number as a `{placeholder}`. Code rejects the
rewrite if it contains a digit, an unknown placeholder, a field name, an exclamation mark, generic
advice ("practice more"), a word repeated after filling ("students students"), text over the length
limits, or an action that names no chapter, topic, question or behaviour. One regeneration with the
reasons, otherwise the rule-based text stays. Code fills in the values. The path (`rules`, `gemini`,
`gemini_retry`) is stored with every report. No student name ever reaches a model.

## Architecture

```mermaid
flowchart LR
    T[Teacher laptop] -->|/teacher /demo| CR
    S[Student phone] -->|/p/paper_id| CR
    subgraph GCP[Google Cloud, asia-south1]
        CR["Cloud Run service<br/>FastAPI + built React app"]
        FS[("Firestore<br/>questions, blueprints,<br/>papers, attempts, reports")]
        GCS[("Cloud Storage<br/>diagram images")]
        SM[Secret Manager<br/>Gemini API key]
        JOBS["Cloud Run Jobs (planned)<br/>Paper Reader, Blueprint Predictor"]
    end
    G{{Gemini API}}
    CR --> FS
    CR --> GCS
    CR -->|reads key at start| SM
    CR -->|reword reports| G
    JOBS -.->|read exam PDFs| G
    JOBS -.-> FS
```

One container image serves the API and the built web app. Reasons for each choice are in
[docs/architecture.md](docs/architecture.md).

## What is real, what is prepared offline, what is next

| | Status |
|---|---|
| **Real, live on the demo link** | Paper Maker, Test Runner (phone test, saved as you go), Analyzer, rule-based reports in English and Marathi, Gemini rewording with code checks, live teacher results, `/demo` split screen, `/blueprint` |
| **Prepared offline** | The question bank (53 JEE Main Physics questions from the 2024 and 2025 papers, with chapter, topic and pattern tags) and the blueprint (a Bayesian model trained on 2024 papers, tested on 2025). Both are loaded into Firestore with `scripts/seed_reference_data.py`; the Paper Reader and Blueprint Predictor are run by hand before the demo, not from the app; the dashed boxes in the diagram are the planned Cloud Run Jobs |
| **Next** | Question Writer; Cloud Run Jobs for the offline pipelines; AlloyDB; student accounts and progress over time; Gemma on GPU for under-18 students; more past papers |

Diagrams in the bank carry a third-party watermark (not from official NTA PDFs); a production bank
would use the official PDFs.

## Layout

```
src/telescore/
  core/      domain models, syllabus (U1-U20), config, GeminiClient
  engine/    business logic, no HTTP: blueprint_view, blueprint_map, paper_maker, test_runner,
             analyzer, insights, report_facts, report_translations, report_rules, report_text,
             report_writer, report_service
  storage/   Store interface (InMemoryStore, FirestoreStore), data file loaders, demo reset
  api/       FastAPI app: thin routes that call engine; also serves the built frontend
web/         React + TypeScript + Vite + Tailwind; KaTeX for maths, built into web/dist
scripts/     seed_reference_data.py, reset_demo_data.py, export_marathi_templates.py
tests/       pytest, mirrors src; tests/fixtures has synthetic data in the real formats
docs/        architecture.md, marathi_templates.md (every Marathi sentence, for proofreading)
data/        local only, gitignored: question bank, blueprint, diagrams
```

## Where data lives

| Data | Store | Written by |
|---|---|---|
| Questions | Firestore `questions/{question_id}` | seed script |
| Blueprints | Firestore `blueprints/{blueprint_id}`, active one in `config/active_blueprint` | seed script |
| Diagrams | private bucket `gs://telescore-diagrams-buildathon/diagrams/{question_id}`, served at `/api/diagrams/{question_id}` | seed script |
| Papers, attempts, responses | Firestore | the app |
| Reports, with the facts and metrics they were built from | Firestore `reports/{kind}-{subject_id}` | the app |

The app reads questions and the active blueprint once at startup and caches them. To clear demo
data (keeping questions, blueprints and config): `python scripts/reset_demo_data.py` is a dry run;
add `--yes` to delete.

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
`/demo`, `/p/{paper_id}`, `/blueprint`); any path outside `/api` falls back to `index.html`.

Configuration is env vars only; see `.env.example`. Secrets are never in the repo.

## Pages

| Path | Who | What |
|---|---|---|
| `/` | everyone | pitch; the main button is the live demo |
| `/demo` | jury, demo video | split screen: live teacher results on the left, the student's phone test on the right, same paper. "Start new demo" makes a fresh 5-question paper |
| `/teacher` | teacher (laptop) | blueprint as chapter cards, tick taught chapters, pick 1-10 questions, make a paper, QR code and link, live results underneath |
| `/teacher/papers/{paper_id}` | teacher | reopen a paper: QR code, results, class report |
| `/p/{paper_id}` | student (phone) | nickname, one question per screen, timer, then the report (English / मराठी) |
| `/blueprint` | everyone | the blueprint as one exam paper: a treemap of chapters by expected share, tap a block for details |

## Deploy

One container image (`Dockerfile`, multi-stage: Node builds `web/`, then a slim Python image serves
the API and `web/dist`). Cloud Build builds it from source; no local Docker needed.

```bash
gcloud run deploy telescore \
  --source . --region asia-south1 \
  --service-account telescore-run@telescore-buildathon.iam.gserviceaccount.com \
  --set-secrets GEMINI_API_KEY=gemini-api-key:latest \
  --set-env-vars GEMINI_BACKEND=api_key,TELESCORE_STORE=firestore,TELESCORE_DIAGRAMS=gcs,TELESCORE_DIAGRAMS_BUCKET=telescore-diagrams-buildathon,GOOGLE_CLOUD_PROJECT=telescore-buildathon \
  --min-instances 1 --no-cpu-throttling \
  --allow-unauthenticated
```

The `telescore-run` service account has `roles/datastore.user` (Firestore), `roles/storage.objectViewer`
on the diagrams bucket, and `roles/secretmanager.secretAccessor` on `gemini-api-key` only.

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | liveness and loaded data summary |
| GET | `/api/blueprint` | teacher view of the blueprint |
| GET | `/api/blueprint/map` | the `/blueprint` page: treemap layout and text for each block |
| POST | `/api/papers` | make a paper: `{"unit_ids": [...], "n": 5, "class_id": "demo-class"}` (n 1-10, class_id optional) |
| GET | `/api/papers/{id}` | student-safe paper (no answers) |
| POST | `/api/papers/{id}/attempts` | join with a nickname, returns `attempt_id` |
| PUT | `/api/attempts/{id}/responses` | save answer, time_ms, answer_changes (idempotent) |
| POST | `/api/attempts/{id}/submit` | lock the attempt (idempotent), store its rule-based report, start the Gemini rewrite |
| GET | `/api/attempts/{id}/report?lang=en\|mr` | metrics and report, ready at once; `upgrade` pending while Gemini rewords the English text; Marathi is rule-based |
| GET | `/api/papers/{id}/results?lang=en\|mr` | submissions so far, in-progress count, class metrics, class report covering every submission |
| POST | `/api/papers/{id}/report?lang=en\|mr` | the class report covering every submission (409 before the first) |
| GET | `/api/diagrams/{question_id}` | a question's diagram, read from the private bucket |
