/**
 * The student's report, shown on the phone right after submit.
 *
 * Polls GET /api/attempts/{id}/report until it is ready (the server writes it in the
 * background after submit). Then: score, rough JEE Main Physics estimate, marks lost by
 * chapter, guessing or rushing explained kindly, Gemini's 3 actions, an English / मराठी
 * toggle, and a question-by-question review with the correct answer.
 *
 * Every number on screen comes from the Analyzer's metrics; the written text was checked
 * against the same metrics on the server.
 */
import { useEffect, useState } from "react";
import { api, type Lang, type QuestionResult, type StudentMetrics, type StudentPaper, type StudentReport } from "../lib/api";
import { MathText } from "../lib/MathText";
import { ErrorBox } from "./ui";

const POLL_MS = 2000;

const TEXT = {
  en: {
    preparing: "Preparing your report",
    preparingMarathi: "Preparing the Marathi report",
    submitted: "Submitted.",
    yourScore: "Your score",
    outOf: "out of",
    right: "right",
    wrong: "wrong",
    skipped: "skipped",
    estimate: "JEE Main Physics: rough estimate",
    estimateNote: "From this test only. It gets more accurate with every test you take.",
    nextSteps: "What to do next",
    chapters: "Where marks were lost",
    marksLost: "marks lost",
    noneLost: "no marks lost",
    guessTitle: "Some answers were very fast",
    rushTitle: "The end of the test was rushed",
    review: "Question by question",
    yourAnswer: "Your answer",
    correctAnswer: "Correct answer",
    notAnswered: "Not answered",
    seconds: "s",
    fast: "very fast",
    question: "Question",
  },
  mr: {
    preparing: "तुमचा अहवाल तयार होत आहे",
    preparingMarathi: "मराठी अहवाल तयार होत आहे",
    submitted: "सबमिट झाले.",
    yourScore: "तुमचे गुण",
    outOf: "पैकी",
    right: "बरोबर",
    wrong: "चूक",
    skipped: "सोडले",
    estimate: "JEE Main Physics: अंदाजे गुण",
    estimateNote: "फक्त या टेस्टवरून. प्रत्येक टेस्टनंतर हा अंदाज अधिक अचूक होतो.",
    nextSteps: "पुढे काय करायचे",
    chapters: "गुण कुठे गेले",
    marksLost: "गुण गेले",
    noneLost: "एकही गुण गेला नाही",
    guessTitle: "काही उत्तरे खूप घाईत दिली",
    rushTitle: "टेस्टचा शेवट घाईत झाला",
    review: "प्रश्नानुसार",
    yourAnswer: "तुमचे उत्तर",
    correctAnswer: "बरोबर उत्तर",
    notAnswered: "उत्तर दिले नाही",
    seconds: "सेकंद",
    fast: "खूप जलद",
    question: "प्रश्न",
  },
} as const;

type Text = (typeof TEXT)[Lang];

function guessingText(m: StudentMetrics, lang: Lang): string {
  const { rapid_guesses: n, rapid_guesses_wrong: w } = m.guessing;
  return lang === "mr"
    ? `${n} उत्तरे काही सेकंदांतच दिली, आणि त्यापैकी ${w} चुकली. चुकीच्या उत्तराने गुण कमी होतात. प्रश्न सुटत नसेल तर तो सोडणे पूर्णपणे ठीक आहे.`
    : `${n} answers came in just a few seconds, and ${w} of them were wrong. A wrong answer costs marks, so a quick guess usually hurts. If you can't work a question out, it is fine to skip it.`;
}

function rushingText(m: StudentMetrics, lang: Lang): string {
  const r = m.rushing;
  return lang === "mr"
    ? `शेवटच्या ${r.last_questions} प्रश्नांना प्रत्येकी सुमारे ${r.last_mean_time_s} सेकंद मिळाले (आधी ${r.early_mean_time_s} सेकंद), आणि बरोबर उत्तरे ${r.early_accuracy_percent}% वरून ${r.last_accuracy_percent}% वर आली. शेवटपर्यंत एकसारख्या वेगाने सोडवण्याचा प्रयत्न करा.`
    : `Your last ${r.last_questions} questions got about ${r.last_mean_time_s} s each, against ${r.early_mean_time_s} s before, and right answers fell from ${r.early_accuracy_percent}% to ${r.last_accuracy_percent}%. Try to keep a steady pace right to the end.`;
}

export function StudentReportView({ paper, attemptId, nickname }: { paper: StudentPaper; attemptId: string; nickname: string }) {
  const [lang, setLang] = useState<Lang>("en");
  const [reports, setReports] = useState<Partial<Record<Lang, StudentReport>>>({});
  const [error, setError] = useState<string | null>(null);
  const current = reports[lang];
  const t = TEXT[lang];

  useEffect(() => {
    if (reports[lang]?.status === "ready") return;
    let cancelled = false;
    let timer: number | undefined;
    const poll = async () => {
      try {
        const r = await api.studentReport(attemptId, lang);
        if (cancelled) return;
        setError(null);
        setReports((prev) => ({ ...prev, [lang]: r }));
        if (r.status !== "ready") timer = window.setTimeout(poll, POLL_MS);
      } catch (e) {
        if (cancelled) return;
        setError(e instanceof Error ? e.message : String(e));
        timer = window.setTimeout(poll, POLL_MS * 2);
      }
    };
    void poll();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- re-run only when the language or attempt changes
  }, [attemptId, lang]);

  const ready = current?.status === "ready" && current.metrics && current.report;

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <header className="flex items-center justify-between gap-3 border-b border-line px-4 py-3">
        <p className="truncate font-semibold">{nickname}</p>
        <LangToggle lang={lang} onChange={setLang} />
      </header>
      <main className="min-h-0 flex-1 overflow-y-auto px-4 py-5" lang={current?.lang ?? lang}>
        {error && !ready && (
          <div className="mb-4">
            <ErrorBox>Could not load the report yet: {error}. Retrying…</ErrorBox>
          </div>
        )}
        {!ready ? (
          <Preparing label={lang === "mr" && reports.en?.status === "ready" ? t.preparingMarathi : t.preparing} t={t} />
        ) : (
          <ReportBody report={current} paper={paper} t={TEXT[current.lang]} />
        )}
      </main>
    </div>
  );
}

function LangToggle({ lang, onChange }: { lang: Lang; onChange: (l: Lang) => void }) {
  const options: { value: Lang; label: string }[] = [
    { value: "en", label: "English" },
    { value: "mr", label: "मराठी" },
  ];
  return (
    <div role="group" aria-label="Report language" className="flex rounded-xl border-2 border-brand p-0.5">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          aria-pressed={lang === o.value}
          lang={o.value}
          onClick={() => onChange(o.value)}
          className={`min-h-11 rounded-lg px-3 text-sm font-semibold ${
            lang === o.value ? "bg-brand text-white" : "text-brand hover:bg-brand-soft"
          }`}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

function Preparing({ label, t }: { label: string; t: Text }) {
  return (
    <div className="flex flex-col items-center justify-center py-16 text-center" role="status" aria-live="polite">
      <div className="flex h-20 w-20 items-center justify-center rounded-full bg-good-soft text-4xl text-good" aria-hidden="true">
        ✓
      </div>
      <h1 className="mt-6 text-3xl font-bold">{t.submitted}</h1>
      <p className="mt-3 flex items-center gap-3 text-lg">
        <span className="h-5 w-5 animate-spin rounded-full border-[3px] border-brand border-t-transparent" aria-hidden="true" />
        {label}…
      </p>
    </div>
  );
}

function ReportBody({ report, paper, t }: { report: StudentReport; paper: StudentPaper; t: Text }) {
  const m = report.metrics!;
  const content = report.report!;
  const lines = new Map(content.chapters.map((c, i) => [i, c.line]));
  return (
    <div className="space-y-6">
      {report.notice && <p className="rounded-xl bg-warn-soft p-3 text-sm text-warn">{report.notice}</p>}

      <section aria-labelledby="score-title" className="rounded-2xl bg-brand p-5 text-white">
        <h1 id="score-title" className="text-sm font-semibold uppercase tracking-widest opacity-80">
          {t.yourScore}
        </h1>
        <p className="mt-1 text-5xl font-bold tabular-nums">
          {m.score} <span className="text-2xl font-semibold opacity-80">{t.outOf} {m.max_score}</span>
        </p>
        <p className="mt-2 text-base opacity-90">
          {m.correct} {t.right} · {m.wrong} {t.wrong} · {m.skipped} {t.skipped}
        </p>
      </section>

      <p className="text-lg font-semibold leading-snug">{content.headline}</p>

      {m.predicted && (
        <section aria-labelledby="estimate-title" className="rounded-2xl border-2 border-line bg-white p-4">
          <h2 id="estimate-title" className="font-semibold">
            {t.estimate}
          </h2>
          <p className="mt-1 text-3xl font-bold tabular-nums text-brand">
            {m.predicted.low} – {m.predicted.high}{" "}
            <span className="text-lg font-semibold text-muted">
              {t.outOf} {m.predicted.max_score}
            </span>
          </p>
          <p className="mt-1 text-sm text-muted">{t.estimateNote}</p>
        </section>
      )}

      {m.guessing.flagged && (
        <Callout title={t.guessTitle}>{guessingText(m, report.lang)}</Callout>
      )}
      {m.rushing.flagged && <Callout title={t.rushTitle}>{rushingText(m, report.lang)}</Callout>}

      <section aria-labelledby="actions-title">
        <h2 id="actions-title" className="text-xl font-bold">
          {t.nextSteps}
        </h2>
        <ol className="mt-3 space-y-3">
          {content.actions.map((a, i) => (
            <li key={i} className="flex gap-3 rounded-xl bg-brand-soft p-3">
              <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-brand text-sm font-bold text-white" aria-hidden="true">
                {i + 1}
              </span>
              <span>{a}</span>
            </li>
          ))}
        </ol>
      </section>

      <section aria-labelledby="chapters-title">
        <h2 id="chapters-title" className="text-xl font-bold">
          {t.chapters}
        </h2>
        <ul className="mt-3 space-y-3">
          {m.chapters.map((c, i) => {
            const max = c.questions * 5;
            const name = content.chapters[i]?.name ?? c.chapter;
            return (
              <li key={c.unit_id} className="rounded-xl border border-line bg-white p-3">
                <div className="flex items-baseline justify-between gap-3">
                  <h3 className="font-semibold">{name}</h3>
                  <p className={`shrink-0 text-sm font-semibold ${c.marks_lost ? "text-bad" : "text-good"}`}>
                    {c.marks_lost ? `−${c.marks_lost} ${t.marksLost}` : t.noneLost}
                  </p>
                </div>
                <div className="mt-2 h-2.5 overflow-hidden rounded-full bg-slate-200" aria-hidden="true">
                  <div className="h-full rounded-full bg-bad" style={{ width: `${Math.min(100, (100 * c.marks_lost) / max)}%` }} />
                </div>
                <p className="mt-1 text-sm text-muted">
                  {c.correct}/{c.questions} {t.right}
                </p>
                {lines.get(i) && <p className="mt-1 text-base">{lines.get(i)}</p>}
              </li>
            );
          })}
        </ul>
      </section>

      <Review paper={paper} results={m.question_results} t={t} />
    </div>
  );
}

function Callout({ title, children }: { title: string; children: string }) {
  return (
    <section className="rounded-2xl border-2 border-warn/30 bg-warn-soft p-4 text-ink">
      <h2 className="font-semibold text-warn">{title}</h2>
      <p className="mt-1">{children}</p>
    </section>
  );
}

const OUTCOME_STYLE: Record<QuestionResult["outcome"], string> = {
  correct: "bg-good-soft text-good",
  wrong: "bg-red-100 text-bad",
  skipped: "bg-slate-200 text-muted",
};

function optionLabel(answer: string): string {
  return String.fromCharCode(64 + Number(answer));
}

function Review({ paper, results, t }: { paper: StudentPaper; results: QuestionResult[]; t: Text }) {
  const byId = new Map(paper.questions.map((q) => [q.question_id, q]));
  return (
    <section aria-labelledby="review-title">
      <h2 id="review-title" className="text-xl font-bold">
        {t.review}
      </h2>
      <ol className="mt-3 space-y-4">
        {results.map((r) => {
          const q = byId.get(r.question_id);
          const outcomeText = r.outcome === "correct" ? t.right : r.outcome === "wrong" ? t.wrong : t.skipped;
          return (
            <li key={r.question_id} className="rounded-xl border border-line bg-white p-3">
              <div className="flex flex-wrap items-center gap-2 text-sm">
                <span className="font-semibold">
                  {t.question} {r.position}
                </span>
                <span className={`rounded-full px-2 py-0.5 font-semibold ${OUTCOME_STYLE[r.outcome]}`}>
                  {outcomeText} {r.marks > 0 ? `+${r.marks}` : r.marks < 0 ? `−${Math.abs(r.marks)}` : "0"}
                </span>
                <span className="text-muted">
                  {r.time_s} {t.seconds}
                  {r.rapid_guess && ` · ${t.fast}`}
                </span>
              </div>
              {q && (
                <div className="mt-2 text-[0.95rem] leading-relaxed">
                  <MathText text={q.text} block />
                  {q.diagram_url && (
                    <img src={q.diagram_url} alt={`Diagram for question ${r.position}`} className="mx-auto mt-2 max-h-48 w-auto max-w-full rounded border border-line" />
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
                        <span className="font-bold">{optionLabel(value)}.</span>
                        <span className="min-w-0 flex-1 break-words">
                          <MathText text={opt} />
                        </span>
                        {isKey && <span className="shrink-0 font-semibold text-good">✓ {t.correctAnswer}</span>}
                        {isMine && !isKey && <span className="shrink-0 font-semibold text-bad">{t.yourAnswer}</span>}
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
    </section>
  );
}
