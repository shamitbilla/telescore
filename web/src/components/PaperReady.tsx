/** A paper's QR code and link for students, plus any teacher notes. Live results go underneath it. */
import { QRCodeSVG } from "qrcode.react";
import { useState } from "react";
import { Link } from "react-router";
import { Button } from "./ui";

export interface PaperReadyProps {
  paperId: string;
  questionCount: number;
  notes?: string[];
  /** Shown as a Close button when given. */
  onClose?: () => void;
}

export function PaperReady({ paperId, questionCount, notes = [], onClose }: PaperReadyProps) {
  const studentPath = `/p/${encodeURIComponent(paperId)}`;
  const url = `${window.location.origin}${studentPath}`;
  const [copied, setCopied] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      window.prompt("Copy the student link:", url);
    }
  }

  return (
    <section aria-labelledby="paper-ready" className="rounded-2xl bg-white p-5 shadow-sm ring-1 ring-slate-200 sm:p-7">
      <div className="flex items-start justify-between gap-4">
        <h2 id="paper-ready" className="text-2xl font-bold text-brand">
          Paper ready: {questionCount} {questionCount === 1 ? "question" : "questions"}
        </h2>
        {onClose && (
          <Button variant="ghost" onClick={onClose}>
            Close
          </Button>
        )}
      </div>
      <p className="mt-1 text-muted">Students scan this code or open the link on their phones.</p>
      <div className="mt-5 flex flex-col items-center gap-5 md:flex-row md:items-start">
        <div className="rounded-xl bg-white p-3 ring-1 ring-slate-200">
          <QRCodeSVG value={url} size={260} level="M" marginSize={2} title="QR code for the student test link" />
        </div>
        <div className="w-full min-w-0 flex-1 space-y-4">
          <div>
            <label htmlFor="student-link" className="text-sm font-semibold text-muted">
              Student link
            </label>
            <div className="mt-1 flex gap-2">
              <input
                id="student-link"
                readOnly
                value={url}
                onFocus={(e) => e.currentTarget.select()}
                className="min-h-12 w-full min-w-0 rounded-xl border-2 border-line px-3 font-mono text-sm"
              />
              <Button onClick={copy} aria-live="polite">
                {copied ? "Copied" : "Copy"}
              </Button>
            </div>
            <div className="mt-2 flex flex-wrap gap-x-5 gap-y-1">
              <a href={studentPath} target="_blank" rel="noreferrer" className="inline-block font-semibold text-brand underline underline-offset-4">
                Open the test in a new tab
              </a>
              <Link to={`/teacher/papers/${encodeURIComponent(paperId)}`} className="inline-block font-semibold text-brand underline underline-offset-4">
                This paper's results page
              </Link>
            </div>
          </div>
          {notes.length > 0 && (
            <div className="rounded-xl bg-warn-soft p-4 text-warn">
              <h3 className="font-semibold">Note</h3>
              <ul className="mt-1 list-disc space-y-1 pl-5">
                {notes.map((n) => (
                  <li key={n}>{n}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
