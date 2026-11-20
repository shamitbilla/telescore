/**
 * "/p/:paperId": the student's test on a phone.
 *
 * Flow: nickname -> one question per screen -> confirm -> submitted.
 * Time per question counts only while the page is visible. Every change is kept in
 * localStorage at once and synced to the API every few seconds, on every move between
 * questions, and when the page is hidden. The API save is idempotent, so resending is safe.
 */
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { useParams } from "react-router";
import { ApiError, api, type StudentPaper, type StudentQuestion } from "../lib/api";
import { MathText } from "../lib/MathText";
import { plainMath } from "../lib/plainText";
import { PhoneFrame } from "../components/PhoneFrame";
import { Button, ErrorBox, Loading } from "../components/ui";
import {
  emptyQuestion,
  formatClock,
  isNumericAnswer,
  loadTestState,
  pendingResponses,
  saveTestState,
  withAnswer,
  type TestState,
} from "../lib/testState";

const TICK_MS = 1000;
const SYNC_EVERY_MS = 8000;
/** A longer gap between ticks means the phone slept; don't count that as thinking time. */
const MAX_TICK_GAP_MS = 5000;
const NICKNAME_MAX = 30;
/** Numerical answers save this long after the student stops typing. */
const NUM_SAVE_DEBOUNCE_MS = 600;

type SyncStatus = "saved" | "saving" | "offline";

export function StudentTest() {
  const { paperId = "" } = useParams();
  const [paper, setPaper] = useState<StudentPaper | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [state, setState] = useState<TestState | null>(() => loadTestState(paperId));

  useEffect(() => {
    api.paper(paperId).then(setPaper, (e: Error) =>
      setLoadError(e instanceof ApiError && e.status === 404 ? "This test link is not valid." : e.message),
    );
  }, [paperId]);

  useEffect(() => {
    if (state) saveTestState(paperId, state);
  }, [paperId, state]);

  let body;
  if (loadError) body = <div className="p-5"><ErrorBox>{loadError}</ErrorBox></div>;
  else if (!paper) body = <Loading label="Loading your test" />;
  else if (!state) body = <NicknameScreen paper={paper} onStarted={setState} />;
  else if (state.submitted) body = <SubmittedScreen paper={paper} state={state} />;
  else body = <TestScreen paper={paper} state={state} setState={setState} />;

  return <PhoneFrame>{body}</PhoneFrame>;
}

// --------------------------------------------------------------------------- nickname

function NicknameScreen({ paper, onStarted }: { paper: StudentPaper; onStarted: (s: TestState) => void }) {
  const [nickname, setNickname] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const clean = nickname.trim();

  async function start(e: FormEvent) {
    e.preventDefault();
    if (!clean) return;
    setBusy(true);
    setError(null);
    try {
      const attempt = await api.startAttempt(paper.paper_id, clean);
      onStarted({
        attemptId: attempt.attempt_id,
        nickname: attempt.nickname,
        current: 0,
        responses: {},
        synced: {},
        submitted: false,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  const types = new Set(paper.questions.map((q) => q.type));
  return (
    <form onSubmit={start} className="flex flex-1 flex-col overflow-y-auto p-6">
      <p className="text-sm font-semibold uppercase tracking-widest text-muted">Telescore test</p>
      <h1 className="mt-1 text-3xl font-bold text-brand">{paper.total_questions} questions</h1>
      <ul className="mt-4 space-y-1 text-base">
        {paper.marking
          .filter((m) => types.has(m.type))
          .map((m) => (
            <li key={m.type}>
              {m.type === "MCQ" ? "Multiple choice" : "Numerical answer"}: +{m.correct} if right,{" "}
              {m.wrong === 0 ? "0" : `−${Math.abs(m.wrong)}`} if wrong
            </li>
          ))}
        <li>Skipped questions get 0.</li>
      </ul>
      <label htmlFor="nickname" className="mt-8 text-lg font-semibold">
        Your nickname
      </label>
      <p id="nickname-help" className="text-sm text-muted">
        Use a nickname, not your real name.
      </p>
      <input
        id="nickname"
        value={nickname}
        onChange={(e) => setNickname(e.target.value)}
        maxLength={NICKNAME_MAX}
        autoComplete="off"
        aria-describedby="nickname-help"
        className="mt-2 min-h-14 rounded-xl border-2 border-line px-4 text-lg focus:border-brand"
      />
      {error && (
        <div className="mt-4">
          <ErrorBox>Could not start: {error}</ErrorBox>
        </div>
      )}
      <div className="mt-auto pt-8">
        <Button type="submit" disabled={!clean || busy} className="w-full text-lg">
          {busy ? "Starting…" : "Start test"}
        </Button>
      </div>
    </form>
  );
}

// --------------------------------------------------------------------------- test

function TestScreen({
  paper,
  state,
  setState,
}: {
  paper: StudentPaper;
  state: TestState;
  setState: React.Dispatch<React.SetStateAction<TestState | null>>;
}) {
  const [sync, setSync] = useState<SyncStatus>("saved");
  const [confirming, setConfirming] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const stateRef = useRef(state);
  stateRef.current = state;
  const inFlight = useRef<Promise<boolean> | null>(null);

  const total = paper.questions.length;
  const index = Math.min(state.current, total - 1);
  const question = paper.questions[index];
  const qs = state.responses[question.question_id] ?? emptyQuestion();

  const update = useCallback(
    (fn: (s: TestState) => TestState) => setState((s) => (s ? fn(s) : s)),
    [setState],
  );

  /** Send unsynced responses. Resolves true when the server has everything. */
  const flush = useCallback((): Promise<boolean> => {
    if (inFlight.current) return inFlight.current.then(() => flush());
    const snapshot = stateRef.current;
    const pending = pendingResponses(snapshot);
    if (pending.length === 0) {
      setSync("saved");
      return Promise.resolve(true);
    }
    setSync("saving");
    const run = api
      .saveResponses(snapshot.attemptId, pending)
      .then(() => {
        update((s) => {
          const synced = { ...s.synced };
          for (const r of pending) {
            synced[r.question_id] = JSON.stringify({ answer: r.answer, time_ms: r.time_ms, answer_changes: r.answer_changes });
          }
          return { ...s, synced };
        });
        setSync("saved");
        return true;
      })
      .catch((e: unknown) => {
        if (e instanceof ApiError && e.status === 409) {
          update((s) => ({ ...s, submitted: true }));
          return true;
        }
        setSync("offline");
        return false;
      })
      .finally(() => {
        inFlight.current = null;
      });
    inFlight.current = run;
    return run;
  }, [update]);

  // Count time on the question on screen, only while the page is visible.
  useEffect(() => {
    let last = Date.now();
    const id = window.setInterval(() => {
      const now = Date.now();
      const gap = now - last;
      last = now;
      if (document.visibilityState !== "visible" || gap > MAX_TICK_GAP_MS) return;
      update((s) => {
        const qid = paper.questions[Math.min(s.current, total - 1)].question_id;
        const q = s.responses[qid] ?? emptyQuestion();
        return { ...s, responses: { ...s.responses, [qid]: { ...q, time_ms: q.time_ms + gap } } };
      });
    }, TICK_MS);
    return () => window.clearInterval(id);
  }, [paper, total, update]);

  // Periodic sync, and sync when the student switches away from the browser.
  useEffect(() => {
    const id = window.setInterval(() => void flush(), SYNC_EVERY_MS);
    const onHide = () => {
      if (document.visibilityState === "hidden") void flush();
    };
    document.addEventListener("visibilitychange", onHide);
    return () => {
      window.clearInterval(id);
      document.removeEventListener("visibilitychange", onHide);
    };
  }, [flush]);

  function goTo(i: number) {
    update((s) => ({ ...s, current: Math.max(0, Math.min(total - 1, i)) }));
    void flush();
  }

  function setAnswer(answer: string | null) {
    update((s) => {
      const q = s.responses[question.question_id] ?? emptyQuestion();
      return { ...s, responses: { ...s.responses, [question.question_id]: withAnswer(q, answer) } };
    });
  }

  async function submit() {
    setSubmitting(true);
    setSubmitError(null);
    // Every question gets a record, even ones never opened (0 ms, skipped).
    const responses = { ...stateRef.current.responses };
    for (const q of paper.questions) responses[q.question_id] ??= emptyQuestion();
    stateRef.current = { ...stateRef.current, responses };
    setState(stateRef.current);
    const ok = await flush();
    if (!ok) {
      setSubmitError("You seem to be offline. Your answers are safe on this phone. Try again in a moment.");
      setSubmitting(false);
      return;
    }
    try {
      await api.submit(stateRef.current.attemptId);
      update((s) => ({ ...s, submitted: true }));
    } catch (e) {
      setSubmitError(e instanceof Error ? e.message : String(e));
      setSubmitting(false);
    }
  }

  const elapsed = Object.values(state.responses).reduce((sum, q) => sum + q.time_ms, 0);
  const answered = paper.questions.filter((q) => state.responses[q.question_id]?.answer != null).length;
  const isLast = index === total - 1;
  const hasAnswer = qs.answer !== null;

  return (
    <div className="relative flex min-h-0 flex-1 flex-col">
      {/* header: progress, timer, save status */}
      <header className="border-b border-line px-4 pb-3 pt-3">
        <div className="flex items-center justify-between gap-3">
          <p className="text-base font-semibold">
            Question {index + 1} <span className="font-normal text-muted">of {total}</span>
          </p>
          <p className="font-mono text-lg font-semibold tabular-nums" aria-label={`Time taken ${formatClock(elapsed)}`}>
            {formatClock(elapsed)}
          </p>
        </div>
        <nav aria-label="Questions" className="mt-2 flex flex-wrap gap-1.5">
          {paper.questions.map((q, i) => {
            const done = state.responses[q.question_id]?.answer != null;
            return (
              <button
                key={q.question_id}
                type="button"
                onClick={() => goTo(i)}
                aria-current={i === index ? "step" : undefined}
                aria-label={`Question ${i + 1}, ${done ? "answered" : "not answered"}${i === index ? ", on screen" : ""}`}
                className={`h-9 min-w-9 rounded-lg text-sm font-semibold ${
                  i === index
                    ? "bg-brand text-white"
                    : done
                      ? "bg-brand-soft text-brand"
                      : "border border-line bg-white text-muted"
                }`}
              >
                {i + 1}
              </button>
            );
          })}
        </nav>
        <p className="mt-1.5 text-xs text-muted" role="status" aria-live="polite">
          {state.nickname} · {sync === "saved" ? "All answers saved" : sync === "saving" ? "Saving…" : "Offline, will retry"}
        </p>
      </header>

      {/* question */}
      <main className="min-h-0 flex-1 overflow-y-auto px-4 py-4" key={question.question_id}>
        <QuestionView question={question} answer={qs.answer} onAnswer={setAnswer} />
      </main>

      {/* navigation */}
      <footer className="border-t border-line bg-white px-3 py-3">
        <div className="flex gap-2">
          <Button variant="secondary" onClick={() => goTo(index - 1)} disabled={index === 0} className="flex-1 px-2">
            Previous
          </Button>
          {isLast ? (
            <Button onClick={() => setConfirming(true)} className="flex-[1.4] px-2">
              Submit
            </Button>
          ) : (
            <Button
              variant={hasAnswer ? "primary" : "secondary"}
              onClick={() => goTo(index + 1)}
              className="flex-[1.4] px-2"
            >
              {hasAnswer ? "Next" : "Skip"}
            </Button>
          )}
        </div>
        {!isLast && (
          <button
            type="button"
            onClick={() => setConfirming(true)}
            className="mt-2 min-h-11 w-full rounded-lg text-sm font-semibold text-brand hover:bg-brand-soft"
          >
            Finish and submit
          </button>
        )}
      </footer>

      {confirming && (
        <ConfirmSubmit
          answered={answered}
          total={total}
          busy={submitting}
          error={submitError}
          onCancel={() => {
            setConfirming(false);
            setSubmitError(null);
          }}
          onConfirm={submit}
        />
      )}
    </div>
  );
}

function QuestionView({
  question,
  answer,
  onAnswer,
}: {
  question: StudentQuestion;
  answer: string | null;
  onAnswer: (a: string | null) => void;
}) {
  return (
    <div>
      <div className="text-[1.05rem] leading-relaxed">
        <MathText text={question.text} block />
      </div>
      {question.diagram_url && (
        <img
          src={question.diagram_url}
          alt={`Diagram for question ${question.position}`}
          className="mx-auto mt-4 max-h-72 w-auto max-w-full rounded-lg border border-line bg-white object-contain"
        />
      )}
      <div className="mt-5">
        {question.type === "MCQ" ? (
          <McqOptions options={question.options} answer={answer} onAnswer={onAnswer} />
        ) : (
          <NumericAnswer answer={answer} onAnswer={onAnswer} />
        )}
      </div>
    </div>
  );
}

function McqOptions({
  options,
  answer,
  onAnswer,
}: {
  options: string[];
  answer: string | null;
  onAnswer: (a: string | null) => void;
}) {
  return (
    <fieldset>
      <legend className="sr-only">Choose one answer</legend>
      <div role="radiogroup" aria-label="Options" className="flex flex-col gap-3">
        {options.map((opt, i) => {
          const value = String(i + 1);
          const chosen = answer === value;
          return (
            <button
              key={value}
              type="button"
              role="radio"
              aria-checked={chosen}
              aria-label={`Option ${String.fromCharCode(65 + i)}: ${plainMath(opt)}`}
              onClick={() => onAnswer(value)}
              className={`flex min-h-14 items-start gap-3 rounded-xl border-2 px-4 py-3 text-left text-base transition-colors ${
                chosen ? "border-brand bg-brand-soft" : "border-line bg-white hover:border-slate-400"
              }`}
            >
              <span
                className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-sm font-bold ${
                  chosen ? "bg-brand text-white" : "border-2 border-slate-400 text-muted"
                }`}
                aria-hidden="true"
              >
                {String.fromCharCode(65 + i)}
              </span>
              <span className="min-w-0 flex-1 break-words">
                <MathText text={opt} />
              </span>
            </button>
          );
        })}
      </div>
      {answer !== null && (
        <button
          type="button"
          onClick={() => onAnswer(null)}
          className="mt-3 min-h-11 rounded-lg px-3 text-sm font-semibold text-muted underline underline-offset-4"
        >
          Clear answer
        </button>
      )}
    </fieldset>
  );
}

function NumericAnswer({ answer, onAnswer }: { answer: string | null; onAnswer: (a: string | null) => void }) {
  const [draft, setDraft] = useState(answer ?? "");
  const valid = draft.trim() === "" || isNumericAnswer(draft);

  // Save once typing pauses (so a refresh never loses it), and on blur or Enter.
  // Answer changes are counted per saved value, not per keystroke. Empty means skipped.
  function commit() {
    const v = draft.trim();
    if (v === "") onAnswer(null);
    else if (isNumericAnswer(v)) onAnswer(v);
  }

  useEffect(() => {
    const id = window.setTimeout(commit, NUM_SAVE_DEBOUNCE_MS);
    return () => window.clearTimeout(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- re-arm only when the draft changes
  }, [draft]);

  return (
    <div>
      <label htmlFor="num-answer" className="text-base font-semibold">
        Your answer (a number)
      </label>
      <input
        id="num-answer"
        inputMode="decimal"
        autoComplete="off"
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => {
          if (e.key === "Enter") commit();
        }}
        aria-invalid={!valid}
        aria-describedby="num-help"
        className={`mt-2 min-h-14 w-full rounded-xl border-2 px-4 font-mono text-xl ${
          valid ? "border-line focus:border-brand" : "border-bad"
        }`}
      />
      <p id="num-help" className={`mt-1 text-sm ${valid ? "text-muted" : "text-bad"}`}>
        {valid ? (answer !== null ? `Saved: ${answer}` : "Type a number. It saves as you type.") : "Please type a number, e.g. 12 or 0.5"}
      </p>
    </div>
  );
}

function ConfirmSubmit({
  answered,
  total,
  busy,
  error,
  onCancel,
  onConfirm,
}: {
  answered: number;
  total: number;
  busy: boolean;
  error: string | null;
  onCancel: () => void;
  onConfirm: () => void;
}) {
  const unanswered = total - answered;
  return (
    <div className="absolute inset-0 z-10 flex items-end bg-black/50 md:items-center" role="presentation">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="confirm-title"
        className="w-full rounded-t-3xl bg-white p-6 md:m-4 md:rounded-3xl"
      >
        <h2 id="confirm-title" className="text-2xl font-bold">
          Submit your test?
        </h2>
        <p className="mt-2 text-base">
          You answered <strong>{answered}</strong> of {total}.
          {unanswered > 0 && ` ${unanswered} ${unanswered === 1 ? "question is" : "questions are"} not answered.`} You
          can't change answers after submitting.
        </p>
        {error && (
          <div className="mt-4">
            <ErrorBox>{error}</ErrorBox>
          </div>
        )}
        <div className="mt-6 flex gap-3">
          <Button variant="secondary" onClick={onCancel} disabled={busy} className="flex-1" autoFocus>
            Go back
          </Button>
          <Button onClick={onConfirm} disabled={busy} className="flex-1">
            {busy ? "Submitting…" : "Submit"}
          </Button>
        </div>
      </div>
    </div>
  );
}

// --------------------------------------------------------------------------- submitted

function SubmittedScreen({ paper, state }: { paper: StudentPaper; state: TestState }) {
  const answered = paper.questions.filter((q) => state.responses[q.question_id]?.answer != null).length;
  return (
    <div className="flex flex-1 flex-col items-center justify-center p-8 text-center" role="status">
      <div className="flex h-20 w-20 items-center justify-center rounded-full bg-good-soft text-4xl text-good" aria-hidden="true">
        ✓
      </div>
      <h1 className="mt-6 text-3xl font-bold">Submitted.</h1>
      <p className="mt-2 text-lg">Your report is being prepared.</p>
      <p className="mt-6 text-muted">
        {state.nickname}, you answered {answered} of {paper.total_questions} questions.
      </p>
    </div>
  );
}
