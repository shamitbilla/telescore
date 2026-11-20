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
- `report_facts.py`: named facts copied from the metrics (`{score}`, `{top_chapter}`...), each with
  a meaning and a kind. The only thing report writers see. Labels ("Questions 3 and 5") come in
  the report language; numbers are identical in every language.
- `report_translations.py`: every rule-based sentence and label in English and Marathi, one
  file for proofreading (`docs/marathi_templates.md` is generated from it by
  `scripts/export_marathi_templates.py`). Both languages use exactly the same placeholders.
- `report_rules.py`: the rule-based report. The headline follows one of 7 situations (all
  correct, guessing, rushing, many blanks, topic cluster, strong with one weak chapter, mixed);
  the 3 actions are the 3 causes that would win back the most marks. Class report: re-teach,
  guessers, rushers, hardest question, ranked by marks.
- `report_text.py`: checks a draft (no digits outside placeholders, known placeholders only,
  no field names, no generic advice, every action specific) and fills the values in.
- `report_writer.py`: rule-based report first (instant, English or Marathi, no model call),
  then an English-only Gemini rewrite that must pass the same checks; one regeneration with
  the reasons, otherwise the rule-based text stays. Gemini never writes a number.
- `report_service.py`: loads submissions (submitted ones are cached in memory), stores the
  rule-based report on submit and upgrades it in the background, each report with the facts
  and metrics it was built from. Class reports are refreshed when submissions change.
