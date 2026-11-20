/**
 * "/demo": the split screen for the jury and the demo video.
 *
 * Left: live teacher results for one paper. Right: the student's test, in a phone frame, for the
 * same paper. When the student submits, the left side picks it up on its next poll (5 s).
 *
 * The paper id lives in the URL (?paper=...), so a refresh keeps the demo. "Start new demo" makes a
 * fresh 5-question paper from every chapter in a brand-new class, so earlier demos never change
 * which questions this one uses. "Another student" lets a second nickname take the same paper on
 * this device, which is how the rank and class comparison get shown.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { api, ApiError } from "../lib/api";
import { clearTestState } from "../lib/testState";
import { EmbeddedPhone } from "../components/PhoneFrame";
import { ResultsPanel } from "../components/ResultsPanel";
import { Button, ErrorBox, TopBar } from "../components/ui";
import { StudentTestScreen } from "./StudentTest";

const DEMO_QUESTIONS = 5;
const DEMO_POLL_MS = 5000;

/** A new class id for every demo, so each demo starts with no questions "seen" by its class. */
function newDemoClass(): string {
  return `demo-${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
}

export function Demo() {
  const [params, setParams] = useSearchParams();
  const paperId = params.get("paper");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [studentRun, setStudentRun] = useState(0); // bump to remount the phone for another student
  const [verifiedId, setVerifiedId] = useState<string | null>(null); // the paper in the URL exists
  const started = useRef(false);

  const startNew = useCallback(async () => {
    setBusy(true);
    setError(null);
    try {
      const blueprint = await api.blueprint();
      const made = await api.makePaper(
        blueprint.chapters.map((c) => c.unit_id),
        DEMO_QUESTIONS,
        newDemoClass(),
        true,
      );
      setStudentRun(0);
      setParams({ paper: made.paper.paper_id });
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }, [setParams]);

  useEffect(() => {
    if (!paperId && !started.current) {
      started.current = true; // StrictMode runs effects twice; make one paper
      void startNew();
    }
  }, [paperId, startNew]);

  // After a data reset the paper in the URL is gone: quietly make a fresh one instead of showing an error.
  useEffect(() => {
    if (!paperId) return;
    let cancelled = false;
    setVerifiedId(null);
    api.paper(paperId).then(() => !cancelled && setVerifiedId(paperId)).catch((e: unknown) => {
      if (!cancelled && e instanceof ApiError && e.status === 404) void startNew();
    });
    return () => {
      cancelled = true;
    };
  }, [paperId, startNew]);

  function anotherStudent() {
    if (!paperId) return;
    clearTestState(paperId);
    setStudentRun((n) => n + 1);
  }

  return (
    <>
      <TopBar>
        <div className="flex items-center gap-3">
          <p className="hidden text-sm text-muted sm:block">Teacher on the left, student on the right</p>
          <Button onClick={startNew} disabled={busy} className="min-h-11 py-2">
            {busy ? "Making a test…" : "Start new demo"}
          </Button>
        </div>
      </TopBar>
      <main className="mx-auto max-w-[1500px] px-4 pb-10 pt-5">
        {error && (
          <div className="mb-4">
            <ErrorBox>Could not start the demo: {error}</ErrorBox>
          </div>
        )}
        {!paperId || verifiedId !== paperId ? (
          <p role="status" className="p-10 text-center text-muted">
            Making a 5-question test…
          </p>
        ) : (
          <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_400px]">
            <div className="order-2 min-w-0 lg:order-1">
              <ResultsPanel paperId={paperId} pollMs={DEMO_POLL_MS} compact />
              <p className="mt-3 text-sm text-muted">
                Students on their own phones use{" "}
                <Link to={`/p/${encodeURIComponent(paperId)}`} className="font-semibold text-brand underline">
                  this test link
                </Link>{" "}
                and show up here too.
              </p>
            </div>
            <div className="order-1 lg:sticky lg:top-4 lg:order-2">
              <EmbeddedPhone label="Student phone">
                <StudentTestScreen key={`${paperId}-${studentRun}`} paperId={paperId} />
              </EmbeddedPhone>
              <div className="mt-3 text-center">
                <button type="button" onClick={anotherStudent} className="min-h-11 rounded-lg px-4 font-semibold text-brand hover:bg-brand-soft">
                  Another student on this test
                </button>
              </div>
            </div>
          </div>
        )}
      </main>
    </>
  );
}
