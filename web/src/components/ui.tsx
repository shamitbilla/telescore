/** Small shared building blocks: buttons, page shell, status messages. */
import type { ButtonHTMLAttributes, ReactNode } from "react";
import { Link } from "react-router";

type Variant = "primary" | "secondary" | "ghost";

const VARIANTS: Record<Variant, string> = {
  primary: "bg-brand text-white hover:bg-brand-strong disabled:bg-slate-400",
  secondary: "bg-white text-brand border-2 border-brand hover:bg-brand-soft disabled:text-slate-400 disabled:border-slate-300",
  ghost: "bg-transparent text-brand hover:bg-brand-soft disabled:text-slate-400",
};

/** A button at least 48px tall, the minimum comfortable tap target. */
export function Button({
  variant = "primary",
  className = "",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant }) {
  return (
    <button
      {...props}
      className={`min-h-12 rounded-xl px-5 py-3 text-base font-semibold transition duration-150 active:scale-[0.98] disabled:cursor-not-allowed ${VARIANTS[variant]} ${className}`}
    />
  );
}

/** Top bar with the product name linking home. */
export function TopBar({ children }: { children?: ReactNode }) {
  return (
    <header className="bg-white shadow-[0_1px_0_rgba(15,23,42,0.06)]">
      <div className="mx-auto flex max-w-5xl items-center justify-between gap-4 px-4 py-3">
        <Link to="/" className="text-xl font-bold tracking-tight text-brand">
          Telescore
        </Link>
        {children}
      </div>
    </header>
  );
}

export function ErrorBox({ children }: { children: ReactNode }) {
  return (
    <div role="alert" className="rounded-xl border-2 border-bad bg-red-50 p-4 text-bad">
      {children}
    </div>
  );
}

/** A grey placeholder bar that pulses while content loads. */
export function Skeleton({ className = "" }: { className?: string }) {
  return <div aria-hidden="true" className={`animate-pulse rounded-lg bg-slate-200/70 ${className}`} />;
}

/** Placeholder lines while a page loads; the label is read out by screen readers. */
export function Loading({ label = "Loading" }: { label?: string }) {
  return (
    <div role="status" className="space-y-3 p-6">
      <span className="sr-only">{label}…</span>
      <Skeleton className="h-8 w-2/3" />
      <Skeleton className="h-4 w-full" />
      <Skeleton className="h-4 w-5/6" />
      <Skeleton className="h-24 w-full" />
    </div>
  );
}
