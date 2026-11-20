# storage

- `base.py`: the `Store` interface. Reference data (questions, blueprints, active blueprint)
  and runtime records (papers, attempts, responses, reports).
- `memory.py`: `InMemoryStore` for tests and local runs.
- `firestore.py`: `FirestoreStore` for Cloud Run (Firestore Native mode). Responses live at
  `attempts/{id}/responses/{question_id}`, so saving twice is safe.
- `factory.py`: picks the backend from `TELESCORE_STORE` (`memory` or `firestore`).
- `diagrams.py`: `DiagramStore` with `LocalDiagramStore` (a folder) and `GcsDiagramStore` (private
  bucket, objects `diagrams/{question_id}`), chosen by `TELESCORE_DIAGRAMS`.
- `reference_data.py`: validate data files, seed them into the stores (idempotent), and load them
  back at startup. Used by `scripts/seed_reference_data.py` and the app.
- `data_files.py`: loads and validates the question bank and blueprint; any bad record stops
  startup with a message naming the record and field.

AlloyDB is the production plan; it would be one more `Store` implementation.
