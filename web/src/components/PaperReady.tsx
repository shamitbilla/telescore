/** Shown after "Make paper": QR code and link for students, plus any teacher notes. */
import { QRCodeSVG } from "qrcode.react";
import { useState } from "react";
import type { PaperCreated } from "../lib/api";
import { Button } from "./ui";

export function PaperReady({ made, onClose }: { made: PaperCreated; onClose: () => void }) {
  const url = `${window.location.origin}${made.student_url}`;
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
    <section aria-labelledby="paper-ready" className="rounded-2xl border-2 border-brand bg-white p-5 shadow-sm">
      <div className="flex items-start justify-between gap-4">
        <h2 id="paper-ready" className="text-2xl font-bold text-brand">
          Paper ready: {made.paper.question_ids.length} questions
        </h2>
        <Button variant="ghost" onClick={onClose}>
          Close
        </Button>
      </div>
      <p className="mt-1 text-muted">Students scan this code or open the link on their phones.</p>
      <div className="mt-5 flex flex-col items-center gap-5 md:flex-row md:items-start">
        <div className="rounded-xl bg-white p-3 ring-2 ring-line">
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
            <a href={made.student_url} target="_blank" rel="noreferrer" className="mt-2 inline-block font-semibold text-brand underline underline-offset-4">
              Open the test in a new tab
            </a>
          </div>
          {made.paper.notes.length > 0 && (
            <div className="rounded-xl bg-warn-soft p-4 text-warn">
              <h3 className="font-semibold">Note</h3>
              <ul className="mt-1 list-disc space-y-1 pl-5">
                {made.paper.notes.map((n) => (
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
