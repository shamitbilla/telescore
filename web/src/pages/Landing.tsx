import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { api } from "../lib/api";
import { ErrorBox } from "../components/ui";

const BUTTON =
  "flex min-h-16 w-full items-center justify-between rounded-2xl px-6 py-4 text-lg font-semibold transition-colors";

/** Student demos use their own class, so they never change which questions the teacher's class has seen. */
const STUDENT_DEMO_CLASS = "student-demo";

/** "/": what Telescore is, and the three ways in. */
export function Landing() {
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function startStudentDemo() {
    setBusy(true);
    setError(null);
    try {
      const blueprint = await api.blueprint();
      const made = await api.makePaper(
        blueprint.chapters.map((c) => c.unit_id),
        5,
        STUDENT_DEMO_CLASS,
      );
      navigate(made.student_url);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto flex min-h-[100dvh] max-w-xl flex-col justify-center px-5 py-10">
      <p className="text-sm font-semibold uppercase tracking-widest text-muted">JEE Main Physics</p>
      <h1 className="mt-2 text-5xl font-bold tracking-tight text-brand">Telescore</h1>
      <p className="mt-4 text-xl text-ink">
        Predicts what the next exam will look like, builds tests on that prediction, and shows teachers and students
        exactly where marks were lost.
      </p>
      <nav aria-label="Start" className="mt-10 flex flex-col gap-4">
        <Link to="/teacher" className={`${BUTTON} bg-brand text-white hover:bg-brand-strong`}>
          Teacher <span aria-hidden="true">→</span>
        </Link>
        <button
          type="button"
          onClick={startStudentDemo}
          disabled={busy}
          className={`${BUTTON} border-2 border-brand bg-white text-brand hover:bg-brand-soft disabled:opacity-60`}
        >
          {busy ? "Making a 5-question test…" : "Student demo"} <span aria-hidden="true">→</span>
        </button>
        <Link to="/blueprint" className={`${BUTTON} text-brand underline-offset-4 hover:bg-brand-soft hover:underline`}>
          How the blueprint is made <span aria-hidden="true">→</span>
        </Link>
      </nav>
      {error && (
        <div className="mt-6">
          <ErrorBox>Could not start the demo: {error}</ErrorBox>
        </div>
      )}
    </main>
  );
}
