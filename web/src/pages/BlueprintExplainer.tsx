import { Link } from "react-router";
import { TopBar } from "../components/ui";

/** "/blueprint": how the Paper Reader and Blueprint Predictor work. Full page comes in a later phase. */
export function BlueprintExplainer() {
  return (
    <>
      <TopBar />
      <main className="mx-auto max-w-2xl px-5 py-10">
        <h1 className="text-3xl font-bold text-brand">How the blueprint is made</h1>
        <ol className="mt-6 list-decimal space-y-4 pl-6 text-lg">
          <li>
            <strong>Paper Reader.</strong> Gemini reads past official JEE Main papers into a question bank: clean text with
            LaTeX, options, answer, chapter, subtopic, problem pattern and diagrams.
          </li>
          <li>
            <strong>Blueprint Predictor.</strong> A Bayesian model, not an AI, turns the bank into the chance of each
            chapter, question style and pattern appearing in the next exam.
          </li>
          <li>
            <strong>Paper Maker.</strong> Builds a test that follows the blueprint from the chapters you have taught.
          </li>
        </ol>
        <p className="mt-8 rounded-xl bg-warn-soft p-4 text-warn">
          A full page with tagging accuracy is coming soon.
        </p>
        <Link to="/teacher" className="mt-8 inline-block font-semibold text-brand underline underline-offset-4">
          See the current blueprint
        </Link>
      </main>
    </>
  );
}
