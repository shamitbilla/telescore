/** "/teacher": the blueprint as chapter cards, chapter selection, and paper making. */
import { useEffect, useRef, useState } from "react";
import { api, type BlueprintView, type PaperCreated } from "../lib/api";
import { examTitle } from "../lib/plainText";
import { ChapterCard } from "../components/ChapterCard";
import { PaperReady } from "../components/PaperReady";
import { ResultsPanel } from "../components/ResultsPanel";
import { loadRecentPapers, rememberPaper, type RecentPaper } from "../lib/recentPapers";
import { Link } from "react-router";
import { Button, ErrorBox, Loading, TopBar } from "../components/ui";

const DEFAULT_COUNT = 5;
const MAX_COUNT = 10;
const TAUGHT_KEY = "telescore:taught";

function loadTaught(): Set<string> {
  try {
    return new Set(JSON.parse(localStorage.getItem(TAUGHT_KEY) ?? "[]") as string[]);
  } catch {
    return new Set();
  }
}

export function Teacher() {
  const [blueprint, setBlueprint] = useState<BlueprintView | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [taught, setTaught] = useState<Set<string>>(loadTaught);
  const [count, setCount] = useState(DEFAULT_COUNT);
  const [making, setMaking] = useState(false);
  const [makeError, setMakeError] = useState<string | null>(null);
  const [made, setMade] = useState<PaperCreated | null>(null);
  const [recent, setRecent] = useState<RecentPaper[]>(loadRecentPapers);
  const readyRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    api.blueprint().then(setBlueprint, (e: Error) => setLoadError(e.message));
  }, []);

  useEffect(() => {
    localStorage.setItem(TAUGHT_KEY, JSON.stringify([...taught]));
  }, [taught]);

  useEffect(() => {
    if (made) readyRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [made]);

  function toggle(unitId: string) {
    setTaught((prev) => {
      const next = new Set(prev);
      if (next.has(unitId)) next.delete(unitId);
      else next.add(unitId);
      return next;
    });
  }

  async function makePaper() {
    if (!blueprint) return;
    setMaking(true);
    setMakeError(null);
    try {
      const ids = blueprint.chapters.map((c) => c.unit_id).filter((id) => taught.has(id));
      const created = await api.makePaper(ids, count);
      setMade(created);
      setRecent(rememberPaper(created));
    } catch (e) {
      setMakeError(e instanceof Error ? e.message : String(e));
    } finally {
      setMaking(false);
    }
  }

  const taughtCount = blueprint ? blueprint.chapters.filter((c) => taught.has(c.unit_id)).length : 0;

  return (
    <>
      <TopBar>
        <span className="text-sm text-muted">Teacher</span>
      </TopBar>
      <main className="mx-auto max-w-5xl px-4 pb-40 pt-6">
        {loadError && <ErrorBox>Could not load the blueprint: {loadError}</ErrorBox>}
        {!blueprint && !loadError && <Loading label="Loading the blueprint" />}
        {blueprint && (
          <>
            <h1 className="text-3xl font-bold text-brand">
              {examTitle(blueprint.target, blueprint.subject)}: next paper forecast
            </h1>
            <p className="mt-2 max-w-3xl text-muted">
              Predicted questions per chapter out of {blueprint.total_questions}, biggest first. {blueprint.history_note}
            </p>

            <div ref={readyRef} className="scroll-mt-4">
              {made && (
                <div className="mt-6 space-y-4">
                  <PaperReady
                    paperId={made.paper.paper_id}
                    questionCount={made.paper.question_ids.length}
                    notes={made.paper.notes}
                    onClose={() => setMade(null)}
                  />
                  <ResultsPanel paperId={made.paper.paper_id} />
                </div>
              )}
              {!made && recent.length > 0 && <RecentPapers papers={recent} />}
            </div>

            <div className="mt-6 flex flex-wrap items-center gap-3">
              <h2 className="mr-auto text-xl font-semibold">Tick the chapters you have taught</h2>
              <Button variant="secondary" onClick={() => setTaught(new Set(blueprint.chapters.map((c) => c.unit_id)))}>
                Select all
              </Button>
              <Button variant="secondary" onClick={() => setTaught(new Set())}>
                Clear all
              </Button>
            </div>

            <div className="mt-4 grid gap-4 md:grid-cols-2">
              {blueprint.chapters.map((c) => (
                <ChapterCard key={c.unit_id} chapter={c} taught={taught.has(c.unit_id)} onToggle={toggle} />
              ))}
            </div>
          </>
        )}
      </main>

      {blueprint && (
        <div className="fixed inset-x-0 bottom-0 border-t border-line bg-white/95 backdrop-blur">
          <div className="mx-auto flex max-w-5xl flex-wrap items-center gap-3 px-4 py-3">
            <p className="mr-auto text-base">
              <strong>{taughtCount}</strong> of {blueprint.chapters.length} chapters taught
            </p>
            <label htmlFor="question-count" className="font-medium">
              Questions
            </label>
            <select
              id="question-count"
              value={count}
              onChange={(e) => setCount(Number(e.target.value))}
              className="min-h-12 rounded-xl border-2 border-line bg-white px-3 text-base font-semibold"
            >
              {Array.from({ length: MAX_COUNT }, (_, i) => i + 1).map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
            <Button onClick={makePaper} disabled={making || taughtCount === 0}>
              {making ? "Making…" : "Make paper"}
            </Button>
            {taughtCount === 0 && <p className="w-full text-sm text-muted">Tick at least one chapter to make a paper.</p>}
            {makeError && (
              <div className="w-full">
                <ErrorBox>Could not make the paper: {makeError}</ErrorBox>
              </div>
            )}
          </div>
        </div>
      )}
    </>
  );
}

function RecentPapers({ papers }: { papers: RecentPaper[] }) {
  return (
    <section aria-labelledby="recent-title" className="mt-8 rounded-2xl bg-white p-5 shadow-sm ring-1 ring-slate-200">
      <h2 id="recent-title" className="text-lg font-semibold">
        Recent papers
      </h2>
      <ul className="mt-2 divide-y divide-line">
        {papers.map((p) => (
          <li key={p.paper_id}>
            <Link
              to={`/teacher/papers/${encodeURIComponent(p.paper_id)}`}
              className="flex min-h-12 items-center justify-between gap-3 py-2 font-medium text-brand hover:underline"
            >
              <span>
                {p.questions} {p.questions === 1 ? "question" : "questions"} · {new Date(p.created_at).toLocaleString()}
              </span>
              <span aria-hidden="true">Results →</span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
