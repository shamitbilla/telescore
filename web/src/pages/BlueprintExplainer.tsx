/**
 * "/blueprint": the blueprint as one exam paper.
 *
 * A single A4-proportion card holds a treemap: every chapter is a block whose area is its share of
 * the paper, coloured softly by group. Blocks fade in one at a time, biggest first. Tapping a block
 * slides up a short card (expected questions, chance, trend, most likely topic). Under the paper:
 * how it was made, in three lines. The layout and every sentence come from the API
 * (engine/blueprint_map.py), so nothing here computes a number.
 */
import { useEffect, useState } from "react";
import { api, type BlueprintMap, type MapTile } from "../lib/api";
import { ErrorBox, TopBar } from "../components/ui";

/** Soft fills by group; text stays near-black on all of them. */
const GROUP_FILL: Record<string, string> = {
  mechanics: "bg-[#dce8f6]",
  electromagnetism: "bg-[#f6e6cb]",
  optics: "bg-[#d9ecdd]",
  modern: "bg-[#e7ddf3]",
  heat: "bg-[#f6dad6]",
  others: "bg-[#ebebe8]",
};
const GROUP_DOT: Record<string, string> = {
  mechanics: "bg-[#9dbde3]",
  electromagnetism: "bg-[#e8c88f]",
  optics: "bg-[#9fd0aa]",
  modern: "bg-[#c1aedd]",
  heat: "bg-[#eeaaa3]",
  others: "bg-[#cfcfca]",
};
const STAGGER_MS = 70;

export function BlueprintExplainer() {
  const [map, setMap] = useState<BlueprintMap | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);

  useEffect(() => {
    api.blueprintMap().then(setMap, (e: Error) => setError(e.message));
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpenId(null);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const open = map?.tiles.find((t) => t.id === openId) ?? null;

  return (
    <>
      <TopBar />
      <main className="mx-auto max-w-[680px] px-3 pb-56 pt-8 sm:px-5">
        {error && <ErrorBox>Could not load the blueprint: {error}</ErrorBox>}
        {!map && !error && <div className="mx-auto aspect-[1/1.414] w-full animate-pulse rounded-md bg-white shadow-[0_8px_40px_rgba(15,23,42,0.08)]" role="status" aria-label="Loading the blueprint" />}
        {map && (
          <>
            <article
              lang="en"
              aria-label={map.heading}
              className="mx-auto flex aspect-[1/1.414] w-full flex-col rounded-md bg-white px-[5%] pb-[5%] pt-[4%] shadow-[0_8px_40px_rgba(15,23,42,0.10)]"
            >
              <h1 className="border-b border-line/60 pb-[2.5%] text-center text-[0.7rem] font-medium text-muted sm:text-sm">{map.heading}</h1>
              <div className="relative mt-[3%] w-full flex-1">
                {map.tiles.map((t) => (
                  <Tile key={t.id} tile={t} selected={t.id === openId} onToggle={() => setOpenId(t.id === openId ? null : t.id)} />
                ))}
              </div>
            </article>
            <section className="mx-auto mt-8 max-w-md text-center text-sm text-muted" aria-label="How we made this">
              <h2 className="font-semibold text-ink/70">How we made this</h2>
              <ul className="mt-2 space-y-1">
                {map.how_we_made_this.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
              <p className="mt-4">{map.footnote}</p>
            </section>
            {open && <Sheet tile={open} groups={map.groups} onClose={() => setOpenId(null)} />}
          </>
        )}
      </main>
    </>
  );
}

function Tile({ tile, selected, onToggle }: { tile: MapTile; selected: boolean; onToggle: () => void }) {
  const { x, y, w, h } = tile.rect;
  return (
    <div className="absolute p-[1.5px]" style={{ left: `${x}%`, top: `${y}%`, width: `${w}%`, height: `${h}%` }}>
      <button
        type="button"
        onClick={onToggle}
        aria-pressed={selected}
        aria-label={`${tile.name}: ${tile.label}`}
        style={{ animationDelay: `${tile.order * STAGGER_MS}ms` }}
        className={`tile-in @container flex h-full w-full flex-col items-start justify-start overflow-hidden rounded-md p-1.5 text-left sm:p-2 text-ink transition-[transform,box-shadow] duration-150 hover:shadow-md active:scale-[0.98] ${GROUP_FILL[tile.group] ?? GROUP_FILL.others} ${
          selected ? "ring-2 ring-brand ring-offset-1" : ""
        }`}
      >
        <span className="line-clamp-4 shrink-0 hyphens-auto [overflow-wrap:anywhere] text-[0.62rem] font-semibold leading-[1.15] sm:text-[0.8rem]">{tile.name}</span>
        <span className="mt-0.5 hidden text-[0.7rem] leading-tight text-ink/70 @min-[6.5rem]:block">{tile.label}</span>
      </button>
    </div>
  );
}

function Sheet({ tile, groups, onClose }: { tile: MapTile; groups: Record<string, string>; onClose: () => void }) {
  return (
    <aside
      role="region"
      aria-label={`${tile.name}: details`}
      className="sheet-up fixed inset-x-0 bottom-0 z-20 mx-auto max-w-xl rounded-t-2xl bg-white px-5 pb-6 pt-4 shadow-[0_-10px_40px_rgba(15,23,42,0.18)]"
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold leading-tight">{tile.name}</h2>
          <p className="mt-1 flex items-center gap-2 text-sm text-muted">
            <span className={`h-2.5 w-2.5 rounded-full ${GROUP_DOT[tile.group] ?? GROUP_DOT.others}`} aria-hidden="true" />
            {groups[tile.group] ?? "Smaller chapters"}
          </p>
        </div>
        <button type="button" onClick={onClose} aria-label="Close" className="-mr-2 -mt-1 flex h-11 w-11 items-center justify-center rounded-full text-xl text-muted hover:bg-slate-100">
          <span aria-hidden="true">×</span>
        </button>
      </div>
      <div className="mt-3 space-y-2 text-[1rem] leading-relaxed">
        {tile.sentences.map((s) => (
          <p key={s}>{s}</p>
        ))}
      </div>
    </aside>
  );
}
