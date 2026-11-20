/** "/teacher/papers/:paperId": reopen one paper: its QR code and link, and live results. */
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router";
import { ApiError, api, type StudentPaper } from "../lib/api";
import { PaperReady } from "../components/PaperReady";
import { ResultsPanel } from "../components/ResultsPanel";
import { ErrorBox, Loading, TopBar } from "../components/ui";

export function TeacherPaper() {
  const { paperId = "" } = useParams();
  const [paper, setPaper] = useState<StudentPaper | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.paper(paperId).then(setPaper, (e: Error) =>
      setError(e instanceof ApiError && e.status === 404 ? "There is no paper with this link." : e.message),
    );
  }, [paperId]);

  return (
    <>
      <TopBar>
        <Link to="/teacher" className="font-semibold text-brand underline-offset-4 hover:underline">
          ← All chapters
        </Link>
      </TopBar>
      <main className="mx-auto max-w-5xl space-y-4 px-4 pb-16 pt-6">
        {error && <ErrorBox>{error}</ErrorBox>}
        {!paper && !error && <Loading label="Loading the paper" />}
        {paper && (
          <>
            <PaperReady paperId={paper.paper_id} questionCount={paper.total_questions} />
            <ResultsPanel paperId={paper.paper_id} />
          </>
        )}
      </main>
    </>
  );
}
