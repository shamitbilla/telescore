/**
 * Student pages: full screen on a real phone; on wide screens, a phone-sized
 * frame centred on the page so the demo looks like what a student sees.
 */
import type { ReactNode } from "react";

export function PhoneFrame({ children }: { children: ReactNode }) {
  return (
    <div className="md:flex md:min-h-[100dvh] md:items-center md:justify-center md:bg-slate-200 md:py-6">
      <div className="flex h-[100dvh] w-full flex-col overflow-hidden bg-white md:h-[min(860px,calc(100dvh-3rem))] md:w-[400px] md:rounded-[2.75rem] md:border-[12px] md:border-slate-900 md:shadow-2xl">
        {children}
      </div>
    </div>
  );
}

/** A fixed-size phone for the /demo split screen: always framed, never full screen. */
export function EmbeddedPhone({ children, label }: { children: ReactNode; label: string }) {
  return (
    <div
      role="region"
      aria-label={label}
      className="mx-auto flex h-[min(780px,calc(100dvh-8rem))] min-h-[560px] w-full max-w-[390px] flex-col overflow-hidden rounded-[2.5rem] border-[10px] border-slate-900 bg-white shadow-2xl"
    >
      {children}
    </div>
  );
}
