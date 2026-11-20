# storage

- `base.py`: the `Store` interface for papers, attempts, responses and reports.
- `memory.py`: `InMemoryStore` for tests and local runs.
- `firestore.py`: `FirestoreStore` for Cloud Run (Firestore Native mode). Responses live at
  `attempts/{id}/responses/{question_id}`, so saving twice is safe.
- `factory.py`: picks the backend from `TELESCORE_STORE` (`memory` or `firestore`).
- `data_files.py`: loads and validates the question bank and blueprint; any bad record stops
  startup with a message naming the record and field.

AlloyDB is the production plan; it would be one more `Store` implementation.
