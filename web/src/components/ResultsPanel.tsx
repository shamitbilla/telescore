/**
 * Live results for one paper, for the teacher. Polls GET /api/papers/{id}/results every 5 s (paused while the tab is hidden, stopped after 30 minutes).
 *
 * Top to bottom: a summary strip (submissions, class average, highest, lowest), a students x
 * chapters heatmap coloured by accuracy (every cell also prints "right/asked", so colour is
 * never the only signal), the chapter to re-teach, students to talk to (guessers and
 * rushers), the hardest question, and the class report.
 *
 * The class report is written by code the moment a submission arrives and may be reworded
 * by Gemini in the background. Reports name students "Student 1", "Student 2"... (no nickname
 * ever reaches the model); this screen adds the nickname next to each label.
 */
import { useEffect, useState, type CSSProperties, type ReactNode } from "react";
import { api, ApiError, type ClassInsights, type ClassMetrics, type ClassReport, type ClassStudent, type PaperResults, type StudentPaper } from "../lib/api";
import { MathText } from "../lib/MathText";
import { ErrorBox, Skeleton } from "./ui";

const POLL_MS = 5000;
/** Live polling stops after this long; a quiet button starts it again. */
const POLL_LIMIT_MS = 30 * 60 * 1000;

interface ResultsPanelProps {
  paperId: string;
  /** Poll interval in ms (default 5 s). */
  pollMs?: number;
  /** Narrow column (the /demo split screen): the three side cards stack. */
  compact?: boolean;
}

/** Diverging accuracy scale: red (few right) -> grey (half) -> blue (most right). */
const ACCURACY_BINS: { min: number; label: string; cell: string }[] = [
  { min: 80, label: "80% or more", cell: "bg-[#256abf] text-white" },
  { min: 60, label: "60 to 79%", cell: "bg-[#9ec5f4] text-ink" },
  { min: 40, label: "40 to 59%", cell: "bg-[#f0efec] text-ink" },
  { min: 20, label: "20 to 39%", cell: "bg-[#f2b8b5] text-ink" },
  { min: 0, label: "under 20%", cell: "bg-[#d03b3b] text-white" },
];

function accuracyCell(accuracy: number | null): string {
  if (accuracy === null) return "text-muted";
  return (ACCURACY_BINS.find((b) => accuracy >= b.min) ?? ACCURACY_BINS[ACCURACY_BINS.length - 1]).cell;
}

/** "Student 2" -> "Student 2 (Comet)", for the teacher's screen only. */
function withNicknames(text: string, metrics: ClassMetrics): string {
  const names = new Map(metrics.students.map((s) => [s.number, s.nickname]));
  return text.replace(/\bStudent (\d+)\b/g, (match, n: string) => {
    const nickname = names.get(Number(n));
    return nickname ? `${match} (${nickname})` : match;
  });
}

export function ResultsPanel({ paperId, pollMs = POLL_MS, compact = false }: ResultsPanelProps) {
  const [results, setResults] = useState<PaperResults | null>(null);
  const [paper, setPaper] = useState<StudentPaper | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [gone, setGone] = useState(false); // the paper does not exist (any more)
  const [stopped, setStopped] = useState(false); // polling ended after POLL_LIMIT_MS
  const [restart, setRestart] = useState(0); // bump to poll again

  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;
    const startedAt = Date.now();
    const poll = async () => {
      window.clearTimeout(timer);
      if (cancelled || document.hidden) return; // resumes on visibilitychange
      try {
        const r = await api.results(paperId);
        if (cancelled) return;
        setResults(r);
        setError(null);
      } catch (e) {
        if (cancelled) return;
        if (e instanceof ApiError && e.status === 404) {
          setGone(true); // the paper no longer exists (for example after a reset): stop asking
          return;
        }
        setError(e instanceof Error ? e.message : String(e));
      }
      if (cancelled) return;
      if (Date.now() - startedAt >= POLL_LIMIT_MS) setStopped(true);
      else timer = window.setTimeout(poll, pollMs);
    };
    const onVisibility = () => {
      if (!document.hidden && !cancelled) void poll(); // catch up at once when the tab comes back
    };
    setStopped(false);
    setGone(false);
    document.addEventListener("visibilitychange", onVisibility);
    void poll();
    api.paper(paperId).then((p) => !cancelled && setPaper(p), () => undefined); // only for the hardest question's text
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [paperId, pollMs, restart]);

  return (
    <section aria-labelledby="results-title" className="rounded-2xl bg-white p-5 shadow-sm ring-1 ring-slate-200 sm:p-7">
      <h2 id="results-title" className="text-2xl font-bold">
        Live results
      </h2>
      {stopped && (
        <p className="mt-3 text-sm text-muted">
          Live updates paused.{" "}
          <button type="button" onClick={() => setRestart((n) => n + 1)} className="min-h-11 rounded-lg px-3 font-semibold text-brand hover:bg-brand-soft">
            Refresh results
          </button>
        </p>
      )}
      {gone && <p className="mt-4 text-muted">This test no longer exists, so there are no results to show.</p>}
      {error && !gone && (
        <div className="mt-3">
          <ErrorBox>Could not load results: {error}. Trying again every few seconds.</ErrorBox>
        </div>
      )}
      {!results && !error && !gone && <div role="status" className="mt-4 space-y-3"><span className="sr-only">Loading results…</span><Skeleton className="h-20 w-full" /><Skeleton className="h-40 w-full" /></div>}
      {results && <Summary results={results} />}
      {results && results.submissions > 0 && <ScoreSpread insights={results.insights} />}
      {results && results.submissions === 0 && (
        <p className="mt-4 text-muted">No submissions yet. Results appear here as soon as a student submits.</p>
      )}
      {results && results.submissions > 0 && (
        <div className="mt-8 min-w-0 space-y-12">
          <Heatmap metrics={results.metrics} />
          <div className={compact ? "grid grid-cols-[minmax(0,1fr)] gap-8" : "grid grid-cols-[minmax(0,1fr)] gap-8 lg:grid-cols-3"}>
            <Reteach metrics={results.metrics} />
            <TalkTo metrics={results.metrics} />
            <Hardest metrics={results.metrics} paper={paper} insights={results.insights} />
          </div>
          {results.class_report && <ClassReportView report={results.class_report} styleText={results.insights.style_text} />}
          <QuestionTable metrics={results.metrics} insights={results.insights} />
        </div>
      )}
    </section>
  );
}

// --------------------------------------------------------------------------- summary strip

function Summary({ results }: { results: PaperResults }) {
  const m = results.metrics;
  const none = results.submissions === 0;
  const tiles: { label: string; value: string; note?: string }[] = [
    {
      label: "Submitted",
      value: String(results.submissions),
      note: results.in_progress > 0 ? `${results.in_progress} started, not submitted` : undefined,
    },
    { label: "Class average", value: none ? "–" : String(m.mean_score), note: none ? undefined : `out of ${m.max_score}` },
    { label: "Highest", value: none ? "–" : String(m.highest_score), note: none ? undefined : `out of ${m.max_score}` },
    { label: "Lowest", value: none ? "–" : String(m.lowest_score), note: none ? undefined : `out of ${m.max_score}` },
  ];
  return (
    <dl className="mt-5 grid grid-cols-2 gap-3 md:grid-cols-4" aria-live="polite">
      {tiles.map((tile) => (
        <div key={tile.label} className="rise rounded-xl bg-paper px-4 py-3">
          <dt className="text-sm text-muted">{tile.label}</dt>
          <dd className="mt-0.5">
            <span className="text-3xl font-bold">{tile.value}</span>
            {tile.note && <span className="ml-2 text-sm text-muted">{tile.note}</span>}
          </dd>
        </div>
      ))}
    </dl>
  );
}

// --------------------------------------------------------------------------- heatmap

function Heatmap({ metrics }: { metrics: ClassMetrics }) {
  return (
    <section aria-labelledby="heatmap-title" className="min-w-0">
      <h3 id="heatmap-title" className="text-xl font-bold">
        Who got what right
      </h3>
      <p className="mt-1 text-sm text-muted">Each cell is right answers out of questions asked in that chapter. Chapters are in re-teach order: most urgent first.</p>
      {/* `relative` matters: the sr-only spans in the cells are absolutely positioned and would
          otherwise escape this box and widen the whole page. Only this box scrolls sideways. */}
      <div className="relative mt-3 max-w-full overflow-x-auto">
        <table className="w-full min-w-max border-separate border-spacing-0.5 text-sm">
          <caption className="sr-only">Right answers out of questions asked, per student and chapter</caption>
          <thead>
            <tr>
              <th scope="col" className="px-2 py-1 text-left align-bottom font-semibold">
                Student
              </th>
              <th scope="col" className="px-2 py-1 text-right align-bottom font-semibold">
                Score
              </th>
              {metrics.chapters.map((c) => (
                <th key={c.unit_id} scope="col" className="w-28 max-w-28 px-2 py-1 text-left align-bottom text-xs font-semibold leading-tight">
                  {c.chapter}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {metrics.students.map((s, row) => (
              <tr key={s.attempt_id}>
                <th scope="row" className="whitespace-nowrap px-2 py-1 text-left font-medium">
                  {s.nickname} <span className="font-normal text-muted">{s.label}</span>
                </th>
                <td className="px-2 py-1 text-right font-semibold tabular-nums">{s.score}</td>
                {metrics.chapters.map((c) => {
                  const cell = c.cells[row];
                  const text = cell.questions ? `${cell.correct}/${cell.questions}` : "–";
                  const title = cell.questions
                    ? `${s.nickname}, ${c.chapter}: ${cell.correct} of ${cell.questions} right (${cell.accuracy_percent}%)`
                    : `${s.nickname}, ${c.chapter}: not asked`;
                  return (
                    <td key={c.unit_id} title={title} style={{ "--i": row } as CSSProperties} className={`fade-in rounded px-2 py-2 text-center font-semibold tabular-nums ${accuracyCell(cell.questions ? cell.accuracy_percent : null)}`}>
                      <span aria-hidden="true">{text}</span>
                      <span className="sr-only">{title}</span>
                    </td>
                  );
                })}
              </tr>
            ))}
            <tr>
              <th scope="row" className="px-2 pt-2 text-left font-semibold">
                Class
              </th>
              <td className="px-2 pt-2 text-right font-semibold tabular-nums">{metrics.mean_score}</td>
              {metrics.chapters.map((c) => (
                <td key={c.unit_id} className={`rounded px-2 py-2 text-center font-bold tabular-nums ${accuracyCell(c.class_accuracy_percent)}`}>
                  {c.class_accuracy_percent}%
                </td>
              ))}
            </tr>
          </tbody>
        </table>
      </div>
      <ul className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted" aria-label="Colour key">
        {ACCURACY_BINS.map((b) => (
          <li key={b.label} className="flex items-center gap-1.5">
            <span className={`h-3 w-5 rounded-sm ${b.cell}`} aria-hidden="true" />
            {b.label} right
          </li>
        ))}
      </ul>
    </section>
  );
}

// --------------------------------------------------------------------------- cards

function Card({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section aria-labelledby={`${id}-title`} className="min-w-0">
      <h3 id={`${id}-title`} className="text-lg font-bold">
        {title}
      </h3>
      <div className="mt-2">{children}</div>
    </section>
  );
}

function Reteach({ metrics }: { metrics: ClassMetrics }) {
  const r = metrics.reteach;
  return (
    <Card id="reteach" title="Re-teach first">
      {r ? (
        <p>
          <strong>{r.chapter}</strong>: the class got {r.class_accuracy_percent}% right and lost {r.marks_lost_total} marks, and this chapter is
          about {r.share_of_next_paper_percent}% of the real JEE paper.
        </p>
      ) : (
        <p className="text-muted">No chapter stands out. The class lost no marks that the blueprint weighs.</p>
      )}
    </Card>
  );
}

function talkLine(s: ClassStudent): string[] {
  const lines: string[] = [];
  if (s.guessing_flagged) {
    lines.push(`guessed: ${s.rapid_guesses_wrong} of ${s.rapid_guesses} very fast answers were wrong, costing ${s.marks_lost_fast_wrong} marks.`);
  }
  if (s.rushing_flagged) lines.push(`rushed the end of the paper, costing ${s.marks_lost_rushing} marks.`);
  return lines;
}

function TalkTo({ metrics }: { metrics: ClassMetrics }) {
  const flagged = metrics.students.filter((s) => s.guessing_flagged || s.rushing_flagged);
  return (
    <Card id="talk" title="Students to talk to">
      {flagged.length === 0 ? (
        <p className="text-muted">Nobody guessed or rushed.</p>
      ) : (
        <ul className="space-y-2">
          {flagged.flatMap((s) =>
            talkLine(s).map((line) => (
              <li key={`${s.attempt_id}-${line}`}>
                <strong>{s.nickname}</strong> <span className="text-muted">({s.label})</span> {line}
              </li>
            )),
          )}
        </ul>
      )}
    </Card>
  );
}

/** "12 to 15", or just "20" when the band is a single mark. */
function bandLabel(b: { low: number; high: number }): string {
  return b.low === b.high ? String(b.low) : `${b.low} to ${b.high}`;
}

/** Students per score band: a small bar chart with the count printed on each bar. */
function ScoreSpread({ insights }: { insights: ClassInsights }) {
  const bins = insights.score_distribution;
  const peak = Math.max(1, ...bins.map((b) => b.students));
  const PLOT_PX = 64;
  return (
    <figure className="mt-5" aria-label="Score distribution">
      <figcaption className="text-sm text-muted">
        Scores
        {insights.not_submitted > 0 && <> · {insights.not_submitted} started, not submitted</>}
      </figcaption>
      <ol className="mt-2 flex items-end gap-1 border-b border-viz-axis" style={{ height: PLOT_PX + 20 }}>
        {bins.map((b) => (
          <li
            key={b.low}
            className="flex h-full max-w-20 flex-1 flex-col items-center justify-end"
            aria-label={`${bandLabel(b)} marks: ${b.students} ${b.students === 1 ? "student" : "students"}`}
          >
            <span className="text-xs font-semibold tabular-nums" aria-hidden="true">
              {b.students || ""}
            </span>
            <span className="grow-y w-full rounded-t bg-viz-range" style={{ height: b.students ? Math.max(4, (PLOT_PX * b.students) / peak) : 0 }} aria-hidden="true" />
          </li>
        ))}
      </ol>
      <ol className="mt-1 flex gap-1 text-[0.65rem] tabular-nums text-muted sm:text-xs" aria-hidden="true">
        {bins.map((b) => (
          <li key={b.low} className="max-w-20 flex-1 text-center leading-tight">
            {bandLabel(b)}
          </li>
        ))}
      </ol>
    </figure>
  );
}

/** Question by question: percent right and the most chosen wrong answer. Collapsed by default. */
function QuestionTable({ metrics, insights }: { metrics: ClassMetrics; insights: ClassInsights }) {
  return (
    <details>
      <summary className="min-h-11 cursor-pointer py-2 text-lg font-bold">Show question by question</summary>
      <div className="relative max-w-full overflow-x-auto">
        <table className="w-full min-w-max text-sm">
          <caption className="sr-only">Class result for each question</caption>
          <thead>
            <tr className="text-left text-muted">
              <th scope="col" className="py-1 pr-4 font-semibold">Question</th>
              <th scope="col" className="py-1 pr-4 font-semibold">Chapter</th>
              <th scope="col" className="py-1 pr-4 text-right font-semibold">Right</th>
              <th scope="col" className="py-1 font-semibold">Most chosen wrong answer</th>
            </tr>
          </thead>
          <tbody>
            {insights.questions.map((q) => {
              const stat = metrics.question_stats.find((s) => s.position === q.position);
              return (
                <tr key={q.position} className="border-t border-line/60">
                  <th scope="row" className="py-1.5 pr-4 text-left font-medium">{q.position}</th>
                  <td className="py-1.5 pr-4">{stat?.chapter}</td>
                  <td className="py-1.5 pr-4 text-right font-semibold tabular-nums">{q.right_percent}%</td>
                  <td className="py-1.5">{q.common_wrong ? `${q.common_wrong}${q.shared_mistake ? " (shared)" : ""}` : "–"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </details>
  );
}

function Hardest({ metrics, paper, insights }: { metrics: ClassMetrics; paper: StudentPaper | null; insights: ClassInsights }) {
  const h = metrics.hardest_question;
  const shared = h && insights.questions.find((q) => q.position === h.position)?.text;
  const question = h && paper?.questions.find((q) => q.question_id === h.question_id);
  return (
    <Card id="hardest" title="Hardest question">
      {h ? (
        <>
          <p>
            <strong>Question {h.position}</strong>: {h.wrong} of {metrics.submissions} got it wrong
            {h.skipped > 0 ? ` and ${h.skipped} skipped it` : ""}. It tests {h.topic} in {h.chapter}.
            {shared ? ` ${shared}` : ""}
          </p>
          {question && (
            <details className="mt-2">
              <summary className="min-h-11 cursor-pointer py-2 text-sm font-semibold text-brand">Show the question</summary>
              <div className="max-h-48 overflow-y-auto rounded-lg bg-paper p-3 text-sm leading-relaxed">
                <MathText text={question.text} block />
              </div>
            </details>
          )}
        </>
      ) : (
        <p className="text-muted">Every question was answered right by most of the class.</p>
      )}
    </Card>
  );
}

// --------------------------------------------------------------------------- class report

function ClassReportView({ report, styleText }: { report: ClassReport; styleText: string | null }) {
  const m = report.metrics;
  const by = report.path === "rules" ? "Written by Telescore from the results above" : "Worded by Gemini; every number was filled in by code from the results above";
  return (
    <section aria-labelledby="class-report-title" className="rise">
      <h3 id="class-report-title" className="text-xl font-bold">
        Class report
      </h3>
      <p className="mt-2 text-lg font-semibold">{withNicknames(report.report.headline, m)}</p>
      <ol className="mt-3 space-y-2">
        {report.report.actions.map((a, i) => (
          <li key={i} className="flex gap-3">
            <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-brand text-sm font-bold text-white" aria-hidden="true">
              {i + 1}
            </span>
            <span>{withNicknames(a, m)}</span>
          </li>
        ))}
      </ol>
      {styleText && <p className="mt-3 text-muted">{styleText}</p>}
      <p className="mt-3 text-xs text-muted">
        {by}, based on {report.submissions} {report.submissions === 1 ? "submission" : "submissions"}.
        {report.upgrade === "pending" ? " Rewording in progress; the numbers will not change." : ""}
      </p>
    </section>
  );
}
