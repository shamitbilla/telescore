# engine

Business logic as plain functions. No HTTP, no direct I/O: storage comes in as a `Store`.

- `blueprint_view.py`: the teacher's view of a blueprint. Whole-number questions per chapter
  that always sum to 25 (largest remainder), "probably none" with a chance for chapters that
  round to 0. Topics show the chance at least one question appears (Poisson split of the
  chapter's expected questions); repeated patterns are labelled as history. Never exposes
  `range` or `validation`.
- `paper_maker.py`: builds a paper (default 5, max 10 questions) from ticked units.
  Renormalised weights, floor plus remainder-weighted draw, about 20% numerical, no repeated
  pattern. Fresh questions first; when a class runs out it reuses the ones seen longest ago
  and tells the teacher. Never fails for lack of questions. Reproducible from the seed.
- `test_runner.py`: student-safe paper, attempts, idempotent responses, submit.
- `rounding.py`: largest-remainder rounding.
