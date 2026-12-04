// Small presentational building blocks shared by all pages.

import type { SystemStatus } from "@/lib/types";

export function PageTitle({
  title,
  subtitle,
  children,
}: {
  title: string;
  subtitle?: React.ReactNode;
  children?: React.ReactNode;
}) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        {subtitle && <p className="mt-1 max-w-3xl text-sm text-slate-500">{subtitle}</p>}
      </div>
      {children}
    </div>
  );
}

export function Card({
  title,
  action,
  children,
  className = "",
}: {
  title?: React.ReactNode;
  action?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <section className={`rounded-xl border border-slate-200 bg-white p-5 shadow-sm ${className}`}>
      {(title || action) && (
        <div className="mb-4 flex items-center justify-between gap-3">
          {title && <h2 className="text-sm font-semibold uppercase tracking-wide text-slate-500">{title}</h2>}
          {action}
        </div>
      )}
      {children}
    </section>
  );
}

export function Stat({
  label,
  value,
  hint,
  tone,
}: {
  label: string;
  value: React.ReactNode;
  hint?: string;
  tone?: Tone;
}) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <p className="text-sm text-slate-500">{label}</p>
      <p className={`mt-1 text-2xl font-semibold tabular-nums ${tone ? TEXT[tone] : ""}`} data-testid={`stat-${label}`}>
        {value}
      </p>
      {hint && <p className="mt-1 text-xs text-slate-400">{hint}</p>}
    </div>
  );
}

type Tone = "green" | "amber" | "red" | "blue" | "slate" | "violet";

const PILL: Record<Tone, string> = {
  green: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  amber: "bg-amber-50 text-amber-800 ring-amber-200",
  red: "bg-red-50 text-red-700 ring-red-200",
  blue: "bg-sky-50 text-sky-700 ring-sky-200",
  slate: "bg-slate-100 text-slate-600 ring-slate-200",
  violet: "bg-violet-50 text-violet-700 ring-violet-200",
};

const TEXT: Record<Tone, string> = {
  green: "text-emerald-600",
  amber: "text-amber-600",
  red: "text-red-600",
  blue: "text-sky-600",
  slate: "text-slate-700",
  violet: "text-violet-600",
};

export const DOT: Record<Tone, string> = {
  green: "bg-emerald-500",
  amber: "bg-amber-500",
  red: "bg-red-500",
  blue: "bg-sky-500",
  slate: "bg-slate-400",
  violet: "bg-violet-500",
};

export function Pill({ tone, children, pulse }: { tone: Tone; children: React.ReactNode; pulse?: boolean }) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ring-1 ${PILL[tone]}`}
    >
      {pulse && <span className={`h-1.5 w-1.5 animate-pulse rounded-full ${DOT[tone]}`} />}
      {children}
    </span>
  );
}

export const STATUS_TONE: Record<SystemStatus, Tone> = {
  operational: "green",
  degraded: "amber",
  maintenance: "blue",
  outage: "red",
};

export function StatusBadge({ status }: { status: SystemStatus }) {
  return (
    <Pill tone={STATUS_TONE[status]} pulse={status !== "operational"}>
      {status}
    </Pill>
  );
}

/** Generic status word -> colour (rollout steps, backups, notifications, node status). */
const WORD_TONE: Record<string, Tone> = {
  up: "green",
  done: "green",
  completed: "green",
  ok: "green",
  sent: "green",
  passed: "green",
  down: "red",
  failed: "red",
  rolled_back: "red",
  firing: "red",
  critical: "red",
  maintenance: "blue",
  updating: "blue",
  verifying: "blue",
  canary: "blue",
  rolling: "blue",
  awaiting_approval: "violet",
  pending: "amber",
  warning: "amber",
  aborted: "amber",
  flapping: "violet",
  dry_run: "slate",
  skipped: "slate",
  pruned: "slate",
  info: "slate",
};

export function Badge({ word, label }: { word: string; label?: string }) {
  const tone = WORD_TONE[word] ?? "slate";
  const live = ["updating", "verifying", "canary", "rolling", "firing", "pending", "awaiting_approval"].includes(word);
  return (
    <Pill tone={tone} pulse={live}>
      {label ?? word.replace(/_/g, " ")}
    </Pill>
  );
}

export function Button({
  children,
  onClick,
  disabled,
  variant = "primary",
  type = "button",
  testId,
}: {
  children: React.ReactNode;
  onClick?: () => void;
  disabled?: boolean;
  variant?: "primary" | "secondary" | "danger";
  type?: "button" | "submit";
  testId?: string;
}) {
  const styles = {
    primary: "bg-indigo-600 text-white hover:bg-indigo-700",
    secondary: "border border-slate-300 bg-white text-slate-700 hover:bg-slate-50",
    danger: "bg-red-600 text-white hover:bg-red-700",
  }[variant];
  return (
    <button
      type={type}
      onClick={onClick}
      disabled={disabled}
      data-testid={testId}
      className={`rounded-md px-3 py-1.5 text-sm font-medium shadow-sm transition disabled:cursor-not-allowed disabled:opacity-50 ${styles}`}
    >
      {children}
    </button>
  );
}

export function Loading({ label = "Loading…" }: { label?: string }) {
  return <p className="py-6 text-sm text-slate-400">{label}</p>;
}

export function ErrorMessage({ error }: { error: unknown }) {
  if (!error) return null;
  const message = error instanceof Error ? error.message : String(error);
  return <p className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700">{message}</p>;
}

export function Empty({ children }: { children: React.ReactNode }) {
  return <p className="py-4 text-sm text-slate-400">{children}</p>;
}
