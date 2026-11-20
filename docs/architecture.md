# Architecture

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

Solid lines run today. Dashed lines are planned: the Paper Reader and Blueprint Predictor are run
by hand and their output is loaded with `scripts/seed_reference_data.py`.

## Layers

`api/` (thin FastAPI routes) calls `engine/` (all business logic, no HTTP), which reads and writes
through `storage/` (one `Store` interface). `core/` holds the typed domain models (Pydantic, unknown
fields rejected), the syllabus, config and the Gemini client. Logic lives in `engine/` so it is
testable and reusable by the offline jobs; the API is an adapter.

One image serves the API and the built web app, and the same image can run the offline jobs with a
different entry point.

## Choices and reasons

**Cloud Run, one service.** The demo needs one link that serves the API and the web app. Cloud
Run scales to zero or to many instances with no cluster to run. The service keeps one warm instance
with CPU always allocated, because reports are finished in background threads after the response.

**Firestore now, AlloyDB later.** Firestore needed no schema work and no server for a prototype, and
every write is keyed by id, so saves from a phone are idempotent. The data is relational (papers,
attempts, responses, reports), and class-wide queries over many students will fit AlloyDB better.
Code reaches storage only through `Store`, so the swap touches `storage/` only.

**Rule-based first, then Gemini.** A report is written by code from the Analyzer's numbers the moment
a student submits, so it never waits for a model and never fails. Gemini then rewords the English
text. Free-tier Gemini often answers slowly or with a 503, so the product must not depend on it for
the main path. If a rewrite breaks a check, the rule-based text stays.

**Gemini writes words, code writes every number.** A model can sound sure and be wrong. Numbers
come from statistics and the Analyzer; Gemini sees fact names and must use placeholders; code
rejects any digit, unknown name, generic advice or vague action, then fills in the values. This keeps
Gemini's real job (reading papers, wording reports) while every figure on screen is checkable.

**Marathi from templates.** Marathi is written by people into one file
(`engine/report_translations.py`), is instant, costs no model call and shows the same numbers as
English. `docs/marathi_templates.md` lists every sentence for a native speaker to proofread.

**Blueprint as a statistical model.** The Blueprint Predictor is Bayesian (a Dirichlet model of the
chapter mix), so it is cheap, re-runnable every season, and can be tested against held-out years: on
the 2025 papers its average error is about half a question per chapter, better than a naive guess.

**Secret Manager for the key.** The Gemini API key is read from Secret Manager and injected as an
environment variable on Cloud Run. It is never in the code or in git. `GEMINI_BACKEND=vertex` switches
to Vertex AI with the service account once billing allows it.

## Production plan (not built)

- **Gemma on GPU for under-18 students.** Students are mostly minors. In production, the report
  wording for under-18s should run on a self-hosted Gemma model on a GPU in our own project, so no
  student data leaves our control. The rule-based path and the placeholder checks already work with
  any model, so this is a change of client, not of design.
- **Progress over time.** With student accounts, the Analyzer can compare a student's tests over
  weeks (accuracy per chapter, guessing and rushing trends) and predict the score range with more
  data. Today a student exists only as a nickname on one paper.
- **Cloud Run Jobs and the Question Writer.** Run the Paper Reader when new papers are released, the
  Blueprint Predictor each season, and a Question Writer that adds checked variants so students
  always get fresh questions.
- **AlloyDB** for class-wide and cross-test queries.
