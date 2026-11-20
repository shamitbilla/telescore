/**
 * The student's report, shown on the phone right after submit.
 *
 * The report exists the moment the attempt is submitted (written by code from the Analyzer's
 * numbers). In English, Gemini may then rewrite the wording in the background; while that is
 * "pending" this view polls and swaps the text in when it arrives. Marathi is always the
 * rule-based text: instant, no model call, the same numbers.
 *
 * Sections, top to bottom: score, JEE Physics estimate, where marks were lost, fix first,
 * time per question, what to do next, question review.
 * Every number on screen comes from StudentMetrics; nothing is computed from text.
 */
import { useEffect, useState, type CSSProperties, type ReactNode } from "react";
import { api, type Lang, type Outcome, type StudentInsights, type QuestionResult, type StudentMetrics, type StudentPaper, type StudentReport } from "../lib/api";
import { MathText } from "../lib/MathText";
import { fmt, LABELS, type Labels } from "../i18n";
import { ErrorBox, Skeleton } from "./ui";

const UPGRADE_POLL_MS = 2000;
const ERROR_RETRY_MS = 4000;

export function StudentReportView({ paper, attemptId, nickname }: { paper: StudentPaper; attemptId: string; nickname: string }) {
  const [lang, setLang] = useState<Lang>("en");
  const [reports, setReports] = useState<Partial<Record<Lang, StudentReport>>>({});
  const [error, setError] = useState<string | null>(null);
  const report = reports[lang];
  const t = LABELS[lang];

  useEffect(() => {
    const have = reports[lang];
    if (have && (have.language !== "en" || have.upgrade !== "pending")) return;
    let cancelled = false;
    let timer: number | undefined;
    const load = async () => {
      try {
        const r = await api.studentReport(attemptId, lang);
        if (cancelled) return;
        setError(null);
        setReports((prev) => ({ ...prev, [lang]: r }));
        if (r.language === "en" && r.upgrade === "pending") timer = window.setTimeout(load, UPGRADE_POLL_MS);
      } catch (e) {
        if (cancelled) return;
        setError(e instanceof Error ? e.message : String(e));
        timer = window.setTimeout(load, ERROR_RETRY_MS);
      }
    };
    void load();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- reload only when the language or attempt changes
  }, [attemptId, lang]);

  return (
    <div className="flex min-h-0 flex-1 flex-col bg-white">
      <header className="flex items-center justify-between gap-3 border-b border-line px-4 py-2.5">
        <p className="min-w-0 truncate font-semibold">{nickname}</p>
        <LangToggle lang={lang} onChange={setLang} label={t.languageGroup} />
      </header>
      <main className="min-h-0 flex-1 overflow-y-auto" lang={lang}>
        {error && !report && (
          <div className="p-4">
            <ErrorBox>{fmt(t.loadError, { error })}</ErrorBox>
          </div>
        )}
        {report ? (
          <ReportBody report={report} paper={paper} t={t} />
        ) : (
          !error && (
            <div role="status" className="space-y-4 p-5">
              <span className="sr-only">{t.loading}…</span>
              <Skeleton className="h-28 w-full" />
              <Skeleton className="h-6 w-5/6" />
              <Skeleton className="h-4 w-2/3" />
              <Skeleton className="h-32 w-full" />
            </div>
          )
        )}
      </main>
    </div>
  );
}

function LangToggle({ lang, onChange, label }: { lang: Lang; onChange: (l: Lang) => void; label: string }) {
  const options: { value: Lang; label: string }[] = [
    { value: "en", label: "English" },
    { value: "mr", label: "मराठी" },
  ];
  return (
    <div role="group" aria-label={label} className="flex shrink-0 rounded-full bg-slate-100 p-1">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          aria-pressed={lang === o.value}
          lang={o.value}
          onClick={() => onChange(o.value)}
          className={`min-h-11 min-w-11 rounded-full px-4 text-sm font-semibold ${
            lang === o.value ? "bg-brand text-white" : "text-brand hover:bg-white"
          }`}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

function ReportBody({ report, paper, t }: { report: StudentReport; paper: StudentPaper; t: Labels }) {
  const m = report.metrics;
  const polishing = report.language === "en" && report.upgrade === "pending";
  return (
    <>
      <ScoreBand m={m} t={t} />
      <div className="space-y-10 px-5 pb-12 pt-6">
        <Rise i={0}>
          {/* key = the text: when Gemini's wording replaces the rules' wording it fades in instead of jumping */}
          <p key={report.report.headline} className="fade-in text-xl font-semibold leading-snug" aria-live="polite">
            {report.report.headline}
          </p>
          {report.insights && (
            <p className="mt-2 text-[0.95rem] text-muted">
              {report.insights.rank_text} {report.insights.average_text}
            </p>
          )}
        </Rise>
        <Rise i={1}>
          <Estimate m={m} t={t} />
        </Rise>
        <Rise i={2}>
          <Section id="actions" title={t.actionsTitle}>
            <ol className="space-y-4" aria-live="polite">
              {report.report.actions.map((a, i) => (
                <li key={a} className="fade-in flex gap-3">
                  <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-brand text-sm font-bold text-white" aria-hidden="true">
                    {i + 1}
                  </span>
                  <span>{a}</span>
                </li>
              ))}
            </ol>
            {polishing && <p className="mt-3 text-sm text-muted">{t.polishing}</p>}
          </Section>
        </Rise>
        <Rise i={3}>
          <MarksLost m={m} t={t} insights={report.insights} />
        </Rise>
        <Rise i={4}>
          <FixFirst m={m} t={t} />
        </Rise>
        <Rise i={5}>
          <TimeChart m={m} t={t} />
        </Rise>
        <Review paper={paper} results={m.question_results} insights={report.insights} t={t} />
      </div>
    </>
  );
}

/** Fades and rises into place, a little after the block above it. */
function Rise({ i, children }: { i: number; children: ReactNode }) {
  return (
    <div className="rise" style={{ "--i": i } as CSSProperties}>
      {children}
    </div>
  );
}

function Section({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section aria-labelledby={`${id}-title`}>
      <h2 id={`${id}-title`} className="mb-3 text-lg font-bold">
        {title}
      </h2>
      {children}
    </section>
  );
}

// --------------------------------------------------------------------------- score

function ScoreBand({ m, t }: { m: StudentMetrics; t: Labels }) {
  const parts: { outcome: Outcome; n: number }[] = [
    { outcome: "correct", n: m.correct },
    { outcome: "wrong", n: m.wrong },
    { outcome: "skipped", n: m.skipped },
  ];
  return (
    <section aria-labelledby="score-title" className="bg-brand px-4 pb-5 pt-4 text-white">
      <h1 id="score-title" className="text-base font-medium text-white/80">
        {t.submitted}. {t.scoreTitle}
      </h1>
      <p className="mt-1 flex items-baseline gap-2">
        <span className="text-6xl font-bold leading-none">
          <span className="count-up" style={{ "--target": m.score } as CSSProperties} aria-hidden="true" />
          <span className="sr-only">{m.score}</span>
        </span>
        <span className="text-xl font-medium text-white/85">{fmt(t.scoreOutOf, { max: m.max_score })}</span>
      </p>
      <p className="mt-3 text-base">{fmt(t.scoreBreakdown, { right: m.correct, wrong: m.wrong, skipped: m.skipped })}</p>
      <div className="mt-2 flex h-2 gap-0.5" aria-hidden="true">
        {parts
          .filter((p) => p.n > 0)
          .map((p) => (
            <span key={p.outcome} className={`rounded-full ${OUTCOME_FILL[p.outcome]}`} style={{ flexGrow: p.n }} />
          ))}
      </div>
    </section>
  );
}

// --------------------------------------------------------------------------- estimate

function Estimate({ m, t }: { m: StudentMetrics; t: Labels }) {
  const p = m.predicted;
  if (!p) {
    return (
      <Section id="estimate" title={t.estimateTitle}>
        <p className="text-muted">{t.estimateMissing}</p>
      </Section>
    );
  }
  const pct = (v: number) => `${(100 * v) / p.max_score}%`;
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => Math.round(f * p.max_score));
  const range = fmt(t.estimateRange, { low: p.low, high: p.high, max: p.max_score });
  return (
    <Section id="estimate" title={t.estimateTitle}>
      <p className="text-3xl font-bold text-brand">{range}</p>
      <div className="relative mt-4 h-4 rounded-full bg-viz-track" role="img" aria-label={range}>
        <div className="slide-in absolute inset-y-0 rounded-full bg-viz-range" style={{ left: pct(Math.max(0, p.low)), width: pct(Math.max(Math.min(p.high, p.max_score) - Math.max(0, p.low), 1)) }} />
        <div className="absolute -inset-y-1 w-0.5 rounded bg-ink" style={{ left: pct(Math.min(Math.max(0, p.median), p.max_score)) }} />
      </div>
      <div className="relative mt-1 h-5 text-xs tabular-nums text-muted" aria-hidden="true">
        {ticks.map((v, i) => (
          <span key={v} className="absolute" style={{ left: pct(v), transform: i === 0 ? "none" : i === ticks.length - 1 ? "translateX(-100%)" : "translateX(-50%)" }}>
            {v}
          </span>
        ))}
      </div>
      <p className="mt-1 text-sm text-muted">{t.estimateNote}</p>
    </Section>
  );
}

// --------------------------------------------------------------------------- marks lost

function MarksLost({ m, t, insights }: { m: StudentMetrics; t: Labels; insights: StudentInsights | null }) {
  const lost = m.chapters.filter((c) => c.marks_lost > 0).sort((a, b) => b.marks_lost - a.marks_lost);
  const max = Math.max(1, ...lost.map((c) => c.marks_lost));
  return (
    <Section id="lost" title={t.lostTitle}>
      {lost.length === 0 ? (
        <p>{t.lostNone}</p>
      ) : (
        <ul className="space-y-3">
          {lost.map((c, idx) => (
            <li key={c.unit_id} style={{ "--i": idx } as CSSProperties}>
              <p className="text-[0.95rem] font-medium leading-tight">{c.chapter}</p>
              <div className="mt-1 flex items-center gap-2">
                <div className="h-4 flex-1" aria-hidden="true">
                  <div className="grow-x h-full rounded-r bg-viz-wrong" style={{ width: `${(100 * c.marks_lost) / max}%`, minWidth: "4px" }} />
                </div>
                <span className="w-20 shrink-0 text-right text-sm font-semibold tabular-nums">{fmt(t.lostValue, { lost: c.marks_lost })}</span>
              </div>
            </li>
          ))}
        </ul>
      )}
      {insights?.style_text && <p className="mt-4 text-[0.95rem] text-muted">{insights.style_text}</p>}
      {insights && insights.chapters.length > 0 && <CompareChapters insights={insights} t={t} />}
    </Section>
  );
}

/** You against the class, per chapter: two thin bars with their percentages printed. Collapsed by default. */
function CompareChapters({ insights, t }: { insights: StudentInsights; t: Labels }) {
  return (
    <details className="group mt-3">
      <summary className="min-h-11 cursor-pointer py-2 text-[0.95rem] font-semibold text-brand">
        {t.compareTitle}
      </summary>
      <p className="mb-2 text-sm text-muted">{t.compareNote}</p>
      <ul className="space-y-3">
        {insights.chapters.map((c) => (
          <li key={c.unit_id} aria-label={`${c.chapter}: ${fmt(t.compareValue, { you: c.you_percent, cls: c.class_percent })}`}>
            <p className="text-[0.95rem] leading-tight">{c.chapter}</p>
            {(
              [
                { who: t.compareYou, value: c.you_percent, fill: "bg-viz-range" },
                { who: t.compareClass, value: c.class_percent, fill: "bg-viz-skipped" },
              ] as const
            ).map((row) => (
              <div key={row.who} className="mt-1 flex items-center gap-2" aria-hidden="true">
                <span className="w-14 shrink-0 text-xs text-muted">{row.who}</span>
                <div className="h-2.5 flex-1 rounded-r bg-viz-grid/60">
                  <div className={`grow-x h-full rounded-r ${row.fill}`} style={{ width: `${row.value}%`, minWidth: row.value ? "4px" : 0 }} />
                </div>
                <span className="w-10 shrink-0 text-right text-xs font-semibold tabular-nums">{row.value}%</span>
              </div>
            ))}
          </li>
        ))}
      </ul>
    </details>
  );
}

function FixFirst({ m, t }: { m: StudentMetrics; t: Labels }) {
  const items = m.fix_first.slice(0, 3);
  if (items.length === 0) return null;
  return (
    <Section id="fix" title={t.fixTitle}>
      <ol className="space-y-3">
        {items.map((f, i) => (
          <li key={f.unit_id} className="border-l-4 border-brand pl-3">
            <p className="font-semibold">
              <span className="sr-only">{i + 1}. </span>
              {f.chapter}
            </p>
            <p className="text-[0.95rem] text-muted">{fmt(t.fixWhy, { lost: f.marks_lost, share: f.share_of_next_paper_percent })}</p>
          </li>
        ))}
      </ol>
    </Section>
  );
}

// --------------------------------------------------------------------------- time per question

const OUTCOME_FILL: Record<Outcome, string> = {
  correct: "bg-viz-right",
  wrong: "bg-viz-wrong",
  skipped: "bg-viz-skipped",
};
const OUTCOME_GLYPH: Record<Outcome, string> = { correct: "✓", wrong: "✗", skipped: "–" };

function outcomeLabel(o: Outcome, t: Labels): string {
  return o === "correct" ? t.right : o === "wrong" ? t.wrong : t.skipped;
}

function TimeChart({ m, t }: { m: StudentMetrics; t: Labels }) {
  const results = m.question_results;
  const max = Math.max(1, ...results.map((r) => r.time_s));
  const rushedFrom = m.rushing.flagged ? results.length - m.rushing.last_questions : results.length;
  const hasGuess = results.some((r) => r.rapid_guess);
  const PLOT_PX = 120;
  return (
    <Section id="time" title={t.timeTitle}>
      <p className="mb-3 text-sm text-muted">{t.timeNote}</p>
      <ul className="mb-3 flex flex-wrap gap-x-4 gap-y-1 text-sm" aria-hidden="true">
        {(["correct", "wrong", "skipped"] as Outcome[]).map((o) => (
          <li key={o} className="flex items-center gap-1.5">
            <span className={`h-3 w-3 rounded-sm ${OUTCOME_FILL[o]}`} />
            {outcomeLabel(o, t)}
          </li>
        ))}
        {hasGuess && (
          <li className="flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-ink" />
            {t.timeGuessedLegend}
          </li>
        )}
      </ul>
      {m.rushing.flagged && (
        <div className="mb-1 flex" aria-hidden="true">
          <span style={{ flexGrow: rushedFrom }} />
          <span className="border-x-2 border-t-2 border-warn px-1 pt-0.5 text-center text-xs font-semibold leading-tight text-warn" style={{ flexGrow: m.rushing.last_questions, flexBasis: 0 }}>
            {fmt(t.timeRushed, { after: m.rushing.last_mean_time_s, before: m.rushing.early_mean_time_s })}
          </span>
        </div>
      )}
      <ol className="flex items-end gap-0.5 border-b border-viz-axis" style={{ height: PLOT_PX + 14 }}>
        {results.map((r) => {
          const label =
            fmt(t.timeBarLabel, { n: r.position, seconds: r.time_s, outcome: outcomeLabel(r.outcome, t) }) + (r.rapid_guess ? t.timeBarGuess : "");
          return (
            <li key={r.question_id} className="group relative flex h-full flex-1 flex-col items-center justify-end" tabIndex={0} aria-label={label}>
              <span className="pointer-events-none absolute bottom-full z-10 mb-1 hidden whitespace-nowrap rounded bg-ink px-2 py-1 text-xs text-white group-hover:block group-focus:block">
                {label}
              </span>
              {r.rapid_guess && <span className="mb-1 h-2 w-2 rounded-full bg-ink ring-2 ring-white" />}
              <span
                className={`grow-y w-full max-w-6 rounded-t ${OUTCOME_FILL[r.outcome]}`}
                style={{ height: Math.max(3, (PLOT_PX * r.time_s) / max), "--i": r.position } as CSSProperties}
              />
            </li>
          );
        })}
      </ol>
      <ol className="mt-1 flex gap-0.5 text-center text-xs tabular-nums text-muted" aria-hidden="true">
        {results.map((r) => (
          <li key={r.question_id} className="flex-1 leading-tight">
            <span className="block font-semibold text-ink">{OUTCOME_GLYPH[r.outcome]}</span>
            {r.position}
          </li>
        ))}
      </ol>
    </Section>
  );
}

// --------------------------------------------------------------------------- review

const OUTCOME_CHIP: Record<Outcome, string> = {
  correct: "bg-good-soft text-good",
  wrong: "bg-red-100 text-bad",
  skipped: "bg-slate-200 text-muted",
};

function optionLetter(answer: string): string {
  return String.fromCharCode(64 + Number(answer));
}

function Review({ paper, results, insights, t }: { paper: StudentPaper; results: QuestionResult[]; insights: StudentInsights | null; t: Labels }) {
  const byId = new Map(paper.questions.map((q) => [q.question_id, q]));
  const classText = new Map((insights?.questions ?? []).map((q) => [q.position, q.text]));
  return (
    <details className="group" aria-labelledby="review-title">
      <summary className="flex min-h-12 cursor-pointer items-center justify-between text-lg font-bold">
        <span id="review-title">{t.reviewTitle}</span>
        <span className="text-sm font-semibold text-brand group-open:hidden">{t.show}</span>
      </summary>
      <ol className="mt-4 space-y-8">
        {results.map((r) => {
          const q = byId.get(r.question_id);
          return (
            <li key={r.question_id}>
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <span className="font-semibold">{fmt(t.question, { n: r.position })}</span>
                <span className={`rounded-full px-2 py-0.5 font-semibold ${OUTCOME_CHIP[r.outcome]}`}>
                  {OUTCOME_GLYPH[r.outcome]} {outcomeLabel(r.outcome, t)} {r.marks > 0 ? `+${r.marks}` : r.marks < 0 ? `−${Math.abs(r.marks)}` : "0"}
                </span>
                <span className="text-muted">
                  {fmt(t.seconds, { seconds: r.time_s })}
                  {r.rapid_guess && ` · ${t.timeGuessed}`}
                </span>
              </div>
              {classText.get(r.position) && <p className="mt-1 text-sm text-muted">{classText.get(r.position)}</p>}
              {q && (
                <div className="mt-2 text-[0.95rem] leading-relaxed" lang="en">
                  <MathText text={q.text} block />
                  {q.diagram_url && (
                    <img
                      src={q.diagram_url}
                      alt={fmt(t.diagramAlt, { n: r.position })}
                      className="mx-auto mt-2 max-h-48 w-auto max-w-full rounded border border-line"
                    />
                  )}
                </div>
              )}
              {q && q.type === "MCQ" ? (
                <ul className="mt-2 space-y-1.5">
                  {q.options.map((opt, i) => {
                    const value = String(i + 1);
                    const isKey = value === r.correct_answer;
                    const isMine = value === r.answer;
                    return (
                      <li
                        key={value}
                        className={`flex items-start gap-2 rounded-lg border-2 px-3 py-2 text-sm ${
                          isKey ? "border-good bg-good-soft" : isMine ? "border-bad bg-red-50" : "border-transparent"
                        }`}
                      >
                        <span className="font-bold">{optionLetter(value)}.</span>
                        <span className="min-w-0 flex-1 break-words" lang="en">
                          <MathText text={opt} />
                        </span>
                        {isKey && <span className="shrink-0 font-semibold text-good">✓ {t.correctAnswer}</span>}
                        {isMine && !isKey && <span className="shrink-0 font-semibold text-bad">✗ {t.yourAnswer}</span>}
                      </li>
                    );
                  })}
                  {r.answer === null && <li className="px-3 text-sm text-muted">{t.notAnswered}</li>}
                </ul>
              ) : (
                <dl className="mt-2 grid grid-cols-2 gap-2 text-sm">
                  <div className="rounded-lg bg-slate-100 p-2">
                    <dt className="text-muted">{t.yourAnswer}</dt>
                    <dd className="font-mono text-base font-semibold">{r.answer ?? t.notAnswered}</dd>
                  </div>
                  <div className="rounded-lg bg-good-soft p-2">
                    <dt className="text-good">{t.correctAnswer}</dt>
                    <dd className="font-mono text-base font-semibold">{r.correct_answer}</dd>
                  </div>
                </dl>
              )}
            </li>
          );
        })}
      </ol>
    </details>
  );
}
