/** One blueprint chapter: prediction, style, trend, and (expanded) topics with history. */
import { useId, useState } from "react";
import type { Chapter } from "../lib/api";

const TREND_WORD = { growing: "Growing", steady: "Steady", shrinking: "Shrinking" } as const;

/** "Growing: 6.7% of the paper in 2024, 12.0% in 2025" */
export function trendSentence(trend: Chapter["trend"]): string {
  return `${TREND_WORD[trend.direction]}: ${trend.share_2024_percent.toFixed(1)}% of the paper in 2024, ${trend.share_2025_percent.toFixed(1)}% in 2025`;
}

const TREND_STYLE = {
  growing: "bg-good-soft text-good",
  steady: "bg-slate-100 text-muted",
  shrinking: "bg-warn-soft text-warn",
} as const;

function StyleBar({ style }: { style: Chapter["style"] }) {
  const parts = [
    { label: "Numerical", value: style.numerical_percent, color: "bg-brand" },
    { label: "Calculation", value: style.calculation_percent, color: "bg-sky-600" },
    { label: "Theory", value: style.theory_percent, color: "bg-slate-400" },
  ];
  return (
    <div>
      <div className="flex h-2.5 overflow-hidden rounded-full bg-slate-100" aria-hidden="true">
        {parts.map((p) => (
          <div key={p.label} className={p.color} style={{ width: `${p.value}%` }} />
        ))}
      </div>
      <p className="mt-1.5 text-sm text-muted">
        {parts.map((p, i) => (
          <span key={p.label}>
            {i > 0 && " · "}
            {p.label} {p.value}%
          </span>
        ))}
      </p>
    </div>
  );
}

export function ChapterCard({
  chapter,
  taught,
  onToggle,
}: {
  chapter: Chapter;
  taught: boolean;
  onToggle: (unitId: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const detailsId = useId();
  const checkId = useId();

  return (
    <article
      className={`rise rounded-2xl bg-white p-5 shadow-sm transition duration-150 hover:shadow-md ${taught ? "ring-2 ring-brand" : "ring-1 ring-slate-200"}`}
      aria-labelledby={`${checkId}-name`}
    >
      <div className="flex items-start gap-3">
        <label htmlFor={checkId} className="-m-2 flex cursor-pointer items-center p-2">
          <input
            id={checkId}
            type="checkbox"
            checked={taught}
            onChange={() => onToggle(chapter.unit_id)}
            className="h-6 w-6 cursor-pointer accent-brand"
            aria-label={`Taught: ${chapter.name}`}
          />
        </label>
        <div className="min-w-0 flex-1">
          <h3 id={`${checkId}-name`} className="text-lg font-semibold leading-snug">
            {chapter.name}
          </h3>
          <p className="mt-1 flex flex-wrap items-baseline gap-x-3 gap-y-1">
            <span className={`text-xl font-bold ${chapter.probably_none ? "text-muted" : "text-brand"}`}>
              {chapter.label}
            </span>
            {!chapter.probably_none && (
              <span className="text-sm text-muted">{chapter.chance_percent}% chance it appears</span>
            )}
          </p>
        </div>
      </div>

      <div className="mt-3 space-y-3 pl-9">
        <StyleBar style={chapter.style} />
        <p className={`inline-block rounded-lg px-2.5 py-1 text-sm font-medium ${TREND_STYLE[chapter.trend.direction]}`}>
          {trendSentence(chapter.trend)}
        </p>
        <div>
          <button
            type="button"
            onClick={() => setOpen((o) => !o)}
            aria-expanded={open}
            aria-controls={detailsId}
            className="min-h-11 rounded-lg px-2 font-semibold text-brand hover:bg-brand-soft"
          >
            {open ? "Hide topics" : `Show ${chapter.topics.length} topics`}
          </button>
        </div>
        {open && (
          <ul id={detailsId} className="space-y-3 pt-1">
            {chapter.topics.map((t) => (
              <li key={t.name}>
                <div className="flex items-baseline justify-between gap-3">
                  <span className="font-medium">{t.name}</span>
                  <span className="shrink-0 font-semibold text-brand">{t.chance_percent}%</span>
                </div>
                <p className="text-sm text-muted">{t.label}</p>
                {t.repeated_patterns.length > 0 && (
                  <ul className="mt-1.5 space-y-1">
                    {t.repeated_patterns.map((p) => (
                      <li key={p.pattern_id} className="rounded-lg bg-slate-50 px-3 py-2 text-sm">
                        <span className="font-medium">{p.name}</span>
                        <span className="block text-muted">{p.label}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </article>
  );
}
