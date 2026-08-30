import type { ReactNode } from "react";

export const RISK_COLORS: Record<string, string> = {
  LOW: "text-risk-low border-risk-low/40 bg-risk-low/10",
  MEDIUM: "text-risk-medium border-risk-medium/40 bg-risk-medium/10",
  HIGH: "text-risk-high border-risk-high/40 bg-risk-high/10",
  CRITICAL: "text-risk-critical border-risk-critical/40 bg-risk-critical/10",
};

export function RiskBadge({ band }: { band: string | null | undefined }) {
  const cls = RISK_COLORS[band || "LOW"] || RISK_COLORS.LOW;
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-semibold font-mono tracking-wide ${cls}`}>
      <span className="h-1.5 w-1.5 rounded-full bg-current" />
      {band || "LOW"}
    </span>
  );
}

export function SeverityDot({ severity }: { severity: string }) {
  const map: Record<string, string> = {
    low: "bg-risk-low",
    medium: "bg-risk-medium",
    high: "bg-risk-high",
    critical: "bg-risk-critical",
  };
  return <span className={`inline-block h-2 w-2 rounded-full ${map[severity] || "bg-base-500"}`} />;
}

export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return (
    <div className={`rounded-xl border border-base-700 bg-base-850/60 backdrop-blur-sm ${className}`}>
      {children}
    </div>
  );
}

export function CardHeader({ title, subtitle, action }: { title: string; subtitle?: string; action?: ReactNode }) {
  return (
    <div className="flex items-start justify-between border-b border-base-700 px-5 py-4">
      <div>
        <h3 className="text-sm font-semibold text-slate-100">{title}</h3>
        {subtitle && <p className="mt-0.5 text-xs text-slate-500">{subtitle}</p>}
      </div>
      {action}
    </div>
  );
}

export function StatTile({ label, value, sub, tone = "default" }: { label: string; value: string; sub?: string; tone?: "default" | "danger" | "success" | "warning" }) {
  const toneCls: Record<string, string> = {
    default: "text-slate-100",
    danger: "text-risk-critical",
    success: "text-risk-low",
    warning: "text-risk-medium",
  };
  return (
    <div className="rounded-xl border border-base-700 bg-base-850/60 px-5 py-4">
      <div className="text-xs uppercase tracking-wider text-slate-500">{label}</div>
      <div className={`mt-1.5 font-mono text-2xl font-semibold ${toneCls[tone]}`}>{value}</div>
      {sub && <div className="mt-1 text-xs text-slate-500">{sub}</div>}
    </div>
  );
}

export function EmptyState({ title, body, action, className = "" }: { title: string; body: string; action?: ReactNode; className?: string }) {
  return (
    <div className={`flex flex-col items-center justify-center gap-3 rounded-xl border border-dashed border-base-600 py-16 text-center ${className}`}>
      <div className="text-sm font-medium text-slate-300">{title}</div>
      <div className="max-w-sm text-xs text-slate-500">{body}</div>
      {action}
    </div>
  );
}

export function Money({ value, currency = "USD" }: { value: number | null | undefined; currency?: string }) {
  const symbol = currency === "INR" ? "\u20b9" : "$";
  if (value === null || value === undefined) return <span className="text-slate-600">—</span>;
  return <span className="font-mono">{symbol}{value.toLocaleString(undefined, { maximumFractionDigits: 0 })}</span>;
}

export function Pill({ children, tone = "default" }: { children: ReactNode; tone?: "default" | "accent" | "muted" }) {
  const cls: Record<string, string> = {
    default: "bg-base-700 text-slate-300",
    accent: "bg-accent/15 text-accent-bright",
    muted: "bg-base-800 text-slate-500",
  };
  return <span className={`inline-block rounded-md px-2 py-0.5 text-[11px] font-mono ${cls[tone]}`}>{children}</span>;
}

export function LoadingRows({ rows = 5 }: { rows?: number }) {
  return (
    <div className="space-y-2 p-5">
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="h-10 animate-pulse rounded-lg bg-base-700/50" />
      ))}
    </div>
  );
}
