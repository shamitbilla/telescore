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
- `analyzer.py`: pure numbers, no AI. Per attempt: score (+4/-1/0 from the blueprint's marking),
  marks lost (wrong 5, skipped 4) per chapter and topic, fix-first list (marks lost x blueprint
  weight), rapid guessing (under max(5 s, 30% of the class median), or 8 s with fewer than 3
  answered times), rushing (last 40%: time below half AND accuracy down 25+ points), skips and
  answer changes, and a rough JEE Main Physics range (per-chapter Beta shrunk toward the class
  mean, 2,000 simulated 25-question papers from the blueprint, 10th-90th percentile). Per
  paper: student x chapter grid, class averages, re-teach chapter, guessers and rushers.
- `number_check.py`: every number in Gemini's text must match a metric (at the precision it is
  written, or as a percentage). Translations must keep exactly the same numbers.
- `report_writer.py`: Gemini writes `{headline, actions[3], chapters[{name, line}]}` from the
  metrics only (no nicknames, no ids). Failed number check: one retry naming the bad numbers,
  then a plain template. Gemini down: template at once. Marathi: translation of the checked
  English report.
- `report_service.py`: loads submissions (submitted ones are cached in memory), runs the
  Analyzer and Report Writer, and stores each report with the exact metrics it was checked
  against. Class reports are rewritten only when new submissions arrive.

