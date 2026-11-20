# engine

Business logic as plain functions. No HTTP, no direct I/O: storage comes in as a `Store`.

- `blueprint_view.py`: the teacher's view of a blueprint. Whole-number questions per chapter
  that always sum to 25 (largest remainder), "probably none" with a chance for chapters that
  round to 0. Never exposes `range` or `validation`.
- `paper_maker.py`: builds a paper from ticked units. Renormalised weights, floor plus
  remainder-weighted draw, about 20% numerical, no repeated pattern, no question the class has
  seen, shortfalls moved to the biggest ticked unit with a note. Reproducible from the seed.
- `test_runner.py`: student-safe paper, attempts, idempotent responses, submit.
- `rounding.py`: largest-remainder rounding.
