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
      className={`min-h-12 rounded-xl px-5 py-3 text-base font-semibold transition-colors disabled:cursor-not-allowed ${VARIANTS[variant]} ${className}`}
    />
  );
}

/** Top bar with the product name linking home. */
export function TopBar({ children }: { children?: ReactNode }) {
  return (
    <header className="border-b border-line bg-white">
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

export function Loading({ label = "Loading" }: { label?: string }) {
  return (
    <p role="status" className="p-6 text-center text-muted">
      {label}…
    </p>
  );
}
