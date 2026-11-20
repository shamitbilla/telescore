/**
 * Live results for one paper, for the teacher. Polls GET /api/papers/{id}/results every 3 s.
 *
 * Shows: submissions so far, a student x chapter accuracy grid (colour plus the numbers, so
 * it never relies on colour alone), the chapter to re-teach, guessers and rushers, and the
 * Gemini class report on request. Reports name students "Student 1", "Student 2"... (no
 * nickname ever reaches the model); this screen adds the nickname next to each label.
 */
import { useEffect, useState } from "react";
import { api, type ClassMetrics, type ClassReport, type PaperResults } from "../lib/api";
import { Button, ErrorBox } from "./ui";

const POLL_MS = 3000;

function cellStyle(accuracy: number | null): string {
  if (accuracy === null) return "bg-slate-100 text-muted";
  if (accuracy >= 70) return "bg-good-soft text-good";
  if (accuracy >= 40) return "bg-warn-soft text-warn";
  return "bg-red-100 text-bad";
}

/** "Student 2" -> "Student 2 (Comet)", for the teacher's screen only. */
function withNicknames(text: string, metrics: ClassMetrics): string {
  const names = new Map(metrics.students.map((s) => [s.number, s.nickname]));
  return text.replace(/\bStudent (\d+)\b/g, (match, n: string) => {
    const nickname = names.get(Number(n));
    return nickname ? `${match} (${nickname})` : match;
  });
}

export function ResultsPanel({ paperId }: { paperId: string }) {
  const [results, setResults] = useState<PaperResults | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [report, setReport] = useState<ClassReport | null>(null);
  const [writing, setWriting] = useState(false);
  const [reportError, setReportError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;
    const poll = async () => {
      try {
        const r = await api.results(paperId);
        if (cancelled) return;
        setResults(r);
        setError(null);
      } catch (e) {
        if (!cancelled) setError(e instanceof Error ? e.message : String(e));
      }
      if (!cancelled) timer = window.setTimeout(poll, POLL_MS);
    };
    void poll();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [paperId]);

  async function generate() {
    setWriting(true);
    setReportError(null);
    try {
      setReport(await api.classReport(paperId));
    } catch (e) {
      setReportError(e instanceof Error ? e.message : String(e));
    } finally {
      setWriting(false);
    }
  }

  const shown = report ?? results?.class_report ?? null;
  const stale = results !== null && shown !== null && shown.submissions !== results.submissions;

  return (
    <section aria-labelledby="results-title" className="rounded-2xl border-2 border-line bg-white p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <h2 id="results-title" className="text-2xl font-bold">
          Live results
        </h2>
        {results && (
          <p className="text-base" role="status" aria-live="polite">
            <strong className="text-2xl tabular-nums">{results.submissions}</strong> submitted
            {results.in_progress > 0 && <span className="text-muted"> · {results.in_progress} still taking the test</span>}
          </p>
        )}
      </div>
      {error && (
        <div className="mt-3">
          <ErrorBox>Could not load results: {error}. Retrying…</ErrorBox>
        </div>
      )}
      {!results && !error && <p className="mt-3 text-muted">Loading results…</p>}
      {results && results.submissions === 0 && (
        <p className="mt-3 text-muted">No submissions yet. Results appear here as soon as a student submits.</p>
      )}
      {results && results.submissions > 0 && <ClassView metrics={results.metrics} />}

      {results && results.submissions > 0 && (
        <div className="mt-6 border-t border-line pt-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h3 className="text-xl font-bold">Class report</h3>
            <Button onClick={generate} disabled={writing || (shown !== null && !stale)}>
              {writing ? "Writing…" : shown ? (stale ? "Update class report" : "Class report is up to date") : "Generate class report"}
            </Button>
          </div>
          {stale && !writing && (
            <p className="mt-2 text-sm text-warn">New submissions since this report was written. Update it to include them.</p>
          )}
          {reportError && (
            <div className="mt-3">
              <ErrorBox>Could not write the class report: {reportError}</ErrorBox>
            </div>
          )}
          {shown && <ClassReportView report={shown} />}
        </div>
      )}
    </section>
  );
}

function ClassView({ metrics }: { metrics: ClassMetrics }) {
  const nickname = (label: string) => metrics.students.find((s) => s.label === label)?.nickname ?? label;
  return (
    <div className="mt-4 space-y-5">
      <p className="text-base">
        Average score <strong>{metrics.mean_score}</strong> out of {metrics.max_score} · class accuracy{" "}
        <strong>{metrics.class_accuracy_percent}%</strong>
      </p>

      {metrics.reteach && (
        <p className="rounded-xl bg-brand-soft p-4 text-base">
          <strong>Re-teach first: {metrics.reteach.chapter}.</strong> The class lost {metrics.reteach.marks_lost_total} marks here (
          {metrics.reteach.class_accuracy_percent}% right), and it is about {metrics.reteach.share_of_next_paper_percent}% of the
          next paper.
        </p>
      )}

      <div className="overflow-x-auto">
        <table className="w-full min-w-max border-separate border-spacing-1 text-sm">
          <caption className="sr-only">Accuracy per student and chapter: questions right out of questions asked</caption>
          <thead>
            <tr>
              <th scope="col" className="px-2 py-1 text-left font-semibold">
                Student
              </th>
              <th scope="col" className="px-2 py-1 text-right font-semibold">
                Score
              </th>
              {metrics.chapters.map((c) => (
                <th key={c.unit_id} scope="col" className="max-w-36 px-2 py-1 text-left align-bottom font-semibold">
                  {c.chapter}
                </th>
              ))}
              <th scope="col" className="px-2 py-1 text-left font-semibold">
                Flags
              </th>
            </tr>
          </thead>
          <tbody>
            {metrics.students.map((s, row) => (
              <tr key={s.attempt_id}>
                <th scope="row" className="whitespace-nowrap px-2 py-1 text-left font-medium">
                  {s.nickname} <span className="text-muted">({s.label})</span>
                </th>
                <td className="px-2 py-1 text-right font-semibold tabular-nums">{s.score}</td>
                {metrics.chapters.map((c) => {
                  const cell = c.cells[row];
                  return (
                    <td key={c.unit_id} className={`rounded-md px-2 py-1.5 text-center font-semibold tabular-nums ${cellStyle(cell.accuracy_percent)}`}>
                      {cell.questions ? `${cell.correct}/${cell.questions}` : "–"}
                    </td>
                  );
                })}
                <td className="whitespace-nowrap px-2 py-1">
                  {s.guessing_flagged && <span className="mr-1 rounded-full bg-warn-soft px-2 py-0.5 font-semibold text-warn">guessing</span>}
                  {s.rushing_flagged && <span className="rounded-full bg-warn-soft px-2 py-0.5 font-semibold text-warn">rushing</span>}
                </td>
              </tr>
            ))}
            <tr>
              <th scope="row" className="px-2 py-1 text-left font-semibold">
                Class average
              </th>
              <td className="px-2 py-1 text-right font-semibold tabular-nums">{metrics.mean_score}</td>
              {metrics.chapters.map((c) => (
                <td key={c.unit_id} className={`rounded-md px-2 py-1.5 text-center font-bold tabular-nums ${cellStyle(c.class_accuracy_percent)}`}>
                  {c.class_accuracy_percent}%
                </td>
              ))}
              <td />
            </tr>
          </tbody>
        </table>
      </div>
      <p className="text-xs text-muted">
        Green: 70% or more right. Amber: 40 to 69%. Red: under 40%. Each cell is right answers out of questions asked.
      </p>

      <div className="grid gap-3 md:grid-cols-2">
        <FlagList
          title="Guessing"
          empty="Nobody answered suspiciously fast."
          names={metrics.guessers.map(nickname)}
          detail="Answered many questions too fast to have worked them out."
        />
        <FlagList
          title="Rushing"
          empty="Nobody rushed the end."
          names={metrics.rushers.map(nickname)}
          detail="Spent much less time on the last questions and got fewer right."
        />
      </div>
    </div>
  );
}

function FlagList({ title, names, empty, detail }: { title: string; names: string[]; empty: string; detail: string }) {
  return (
    <div className="rounded-xl border border-line p-4">
      <h3 className="font-semibold">{title}</h3>
      {names.length === 0 ? (
        <p className="mt-1 text-sm text-muted">{empty}</p>
      ) : (
        <>
          <p className="mt-1 text-base font-semibold text-warn">{names.join(", ")}</p>
          <p className="text-sm text-muted">{detail}</p>
        </>
      )}
    </div>
  );
}

function ClassReportView({ report }: { report: ClassReport }) {
  const m = report.metrics;
  return (
    <div className="mt-4 space-y-4">
      <p className="text-lg font-semibold">{withNicknames(report.report.headline, m)}</p>
      <ol className="space-y-2">
        {report.report.actions.map((a, i) => (
          <li key={i} className="flex gap-3 rounded-xl bg-brand-soft p-3">
            <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-brand text-sm font-bold text-white" aria-hidden="true">
              {i + 1}
            </span>
            <span>{withNicknames(a, m)}</span>
          </li>
        ))}
      </ol>
      <ul className="space-y-1">
        {report.report.chapters.map((c) => (
          <li key={c.name}>
            <strong>{c.name}:</strong> {withNicknames(c.line, m)}
          </li>
        ))}
      </ul>
      <p className="text-xs text-muted">
        Written by Gemini from {report.submissions} {report.submissions === 1 ? "submission" : "submissions"}; every number was
        checked against the results above
        {report.path === "template" ? " (Gemini was unavailable, so this is the plain version)" : ""}.
      </p>
    </div>
  );
}
