"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useEffect, useState } from "react";
import { X, Inbox, AlertTriangle } from "lucide-react";
import { cn } from "@/lib/format";
import { useEnum, useI18n } from "@/lib/i18n";

export function Card({ className, children, title, actions, pad = true }: { className?: string; children?: React.ReactNode; title?: React.ReactNode; actions?: React.ReactNode; pad?: boolean }) {
  return (
    <section className={cn("rounded-xl border border-line bg-panel shadow-sm", className)}>
      {(title || actions) && (
        <header className="flex items-center justify-between gap-2 border-b border-line px-4 py-3">
          <h2 className="text-sm font-semibold">{title}</h2>
          <div className="flex items-center gap-2">{actions}</div>
        </header>
      )}
      <div className={pad ? "p-4" : ""}>{children}</div>
    </section>
  );
}

const btnVariants = {
  primary: "bg-primary text-primary-fg hover:opacity-90",
  secondary: "bg-panel-2 text-ink hover:bg-line",
  outline: "border border-line bg-panel hover:bg-panel-2",
  danger: "bg-danger text-white hover:opacity-90",
  success: "bg-success text-white hover:opacity-90",
  ghost: "hover:bg-panel-2",
};
export function Button({ variant = "primary", size = "md", className, ...p }: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: keyof typeof btnVariants; size?: "sm" | "md" }) {
  return (
    <button
      {...p}
      className={cn(
        "inline-flex items-center justify-center gap-1.5 rounded-lg font-medium transition disabled:cursor-not-allowed disabled:opacity-50",
        size === "sm" ? "h-8 px-2.5 text-xs" : "h-9 px-3.5 text-sm",
        btnVariants[variant],
        className,
      )}
    />
  );
}

export const inputCls = "h-9 w-full rounded-lg border border-line bg-panel px-3 text-sm outline-none focus:border-primary focus:ring-2 focus:ring-primary/20";
export function Input(p: React.InputHTMLAttributes<HTMLInputElement>) {
  return <input {...p} className={cn(inputCls, p.className)} />;
}
export function Textarea(p: React.TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea {...p} className={cn(inputCls, "h-auto min-h-24 py-2", p.className)} />;
}
export function Select({ options, ...p }: React.SelectHTMLAttributes<HTMLSelectElement> & { options: (string | [string, string])[] }) {
  return (
    <select {...p} className={cn(inputCls, "pe-8", p.className)}>
      {options.map((o) => {
        const [v, l] = Array.isArray(o) ? o : [o, o];
        return (
          <option key={v} value={v}>
            {l}
          </option>
        );
      })}
    </select>
  );
}
export function Field({ label, children, hint }: { label: string; children: React.ReactNode; hint?: string }) {
  return (
    <label className="block space-y-1">
      <span className="text-xs font-medium text-muted">{label}</span>
      {children}
      {hint && <span className="block text-xs text-muted">{hint}</span>}
    </label>
  );
}

const tone: Record<string, string> = {
  gray: "bg-panel-2 text-muted",
  blue: "bg-info/12 text-info",
  green: "bg-success/12 text-success",
  amber: "bg-warning/15 text-warning",
  red: "bg-danger/12 text-danger",
  gold: "bg-accent/15 text-accent",
  purple: "bg-purple-500/12 text-purple-600 dark:text-purple-300",
};
export function Badge({ children, color = "gray", className }: { children: React.ReactNode; color?: keyof typeof tone; className?: string }) {
  return <span className={cn("inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-[11px] font-medium", tone[color], className)}>{children}</span>;
}

const STATUS_COLOR: Record<string, keyof typeof tone> = {
  NEW: "gray", ASSIGNED: "blue", IN_PROGRESS: "purple", INTERNAL_REVIEW: "gold", REVISION: "amber", CEO_APPROVAL: "gold",
  COMPLETED: "green", BLOCKED: "red", OVERDUE: "red", REJECTED: "red", CANCELLED: "gray",
  pending: "amber", approved: "green", executed: "green", rejected: "red", failed: "red", revision_requested: "amber",
  active: "green", paused: "amber", working: "purple", queued: "blue", available: "green", busy: "purple", blocked: "red",
  connected: "green", demo: "gold", not_configured: "gray", error: "red", revoked: "gray", disabled: "gray",
  urgent: "red", critical: "red", high: "amber", normal: "blue", low: "gray",
  draft: "gray", scheduled: "blue", published: "green", in_review: "gold", awaiting_ceo: "gold", submitted: "green",
  won: "green", lost: "red", identified: "blue", evaluating: "purple", bid: "gold", no_bid: "gray", preparing: "purple",
  success: "green", succeeded: "green", partial: "amber", running: "purple",
};
export function StatusBadge({ value }: { value?: string | null }) {
  const e = useEnum();
  if (!value) return <span className="text-muted">—</span>;
  return <Badge color={STATUS_COLOR[value] || "gray"}>{e(value)}</Badge>;
}
export function DemoBadge({ show = true }: { show?: boolean }) {
  const { t } = useI18n();
  if (!show) return null;
  return <Badge color="gold">{t("demo")}</Badge>;
}

export function Empty({ text, icon }: { text?: string; icon?: React.ReactNode }) {
  const { t } = useI18n();
  return (
    <div className="flex flex-col items-center justify-center gap-2 py-10 text-center text-sm text-muted">
      {icon || <Inbox className="size-7 opacity-60" />}
      <span>{text || t("empty")}</span>
    </div>
  );
}
export function Loading() {
  const { t } = useI18n();
  return <div className="animate-pulse py-8 text-center text-sm text-muted">{t("loading")}</div>;
}
export function ErrorBox({ error }: { error?: string | null }) {
  if (!error) return null;
  return (
    <div className="flex items-start gap-2 rounded-lg border border-danger/30 bg-danger/8 p-3 text-sm text-danger">
      <AlertTriangle className="mt-0.5 size-4 shrink-0" />
      <span className="break-words">{error}</span>
    </div>
  );
}

/** KPI tile — renders "No data" honestly when the backend says status=no_data. */
export function Kpi({ label, k, unit, icon, format }: { label: string; k?: any; unit?: string; icon?: React.ReactNode; format?: (v: any) => React.ReactNode }) {
  const { t } = useI18n();
  const noData = !k || k.status === "no_data" || k.value === null || k.value === undefined;
  const v = noData ? null : format ? format(k.value) : typeof k.value === "number" ? k.value.toLocaleString("en-US", { maximumFractionDigits: 2 }) : String(k.value);
  return (
    <div className="rounded-xl border border-line bg-panel p-4 shadow-sm" title={k?.note || ""}>
      <div className="flex items-center justify-between text-xs text-muted">
        <span>{label}</span>
        {icon}
      </div>
      {noData ? (
        <div className="mt-2">
          <div className="text-lg font-semibold text-muted">{t("noData")}</div>
          <div className="mt-0.5 line-clamp-2 text-[11px] text-muted">{k?.note || t("noDataHint")}</div>
        </div>
      ) : (
        <div className="mt-2 text-2xl font-bold tabular-nums">
          {v}
          {unit && <span className="ms-1 text-sm font-medium text-muted">{unit}</span>}
          {k?.is_demo && <DemoBadge />}
        </div>
      )}
    </div>
  );
}

export function Modal({ open, onClose, title, children, wide }: { open: boolean; onClose: () => void; title: React.ReactNode; children: React.ReactNode; wide?: boolean }) {
  useEffect(() => {
    const h = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/40 p-4 pt-16" onMouseDown={onClose}>
      <div className={cn("w-full rounded-xl border border-line bg-panel shadow-xl", wide ? "max-w-4xl" : "max-w-lg")} onMouseDown={(e) => e.stopPropagation()}>
        <header className="flex items-center justify-between border-b border-line px-4 py-3">
          <h3 className="font-semibold">{title}</h3>
          <button onClick={onClose} className="rounded p-1 hover:bg-panel-2">
            <X className="size-4" />
          </button>
        </header>
        <div className="max-h-[75vh] overflow-y-auto p-4">{children}</div>
      </div>
    </div>
  );
}

export function Tabs({ tabs, value, onChange }: { tabs: [string, React.ReactNode][]; value: string; onChange: (v: string) => void }) {
  return (
    <div className="flex flex-wrap gap-1 rounded-lg border border-line bg-panel p-1">
      {tabs.map(([k, l]) => (
        <button key={k} onClick={() => onChange(k)} className={cn("rounded-md px-3 py-1.5 text-sm", value === k ? "bg-primary text-primary-fg" : "text-muted hover:bg-panel-2")}>
          {l}
        </button>
      ))}
    </div>
  );
}

export function Table({ cols, rows, onRow, empty }: { cols: { key: string; label: React.ReactNode; render?: (r: any) => React.ReactNode; className?: string }[]; rows?: any[]; onRow?: (r: any) => void; empty?: string }) {
  if (!rows) return <Loading />;
  if (!rows.length) return <Empty text={empty} />;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-line text-xs text-muted">
            {cols.map((c) => (
              <th key={c.key} className={cn("px-3 py-2 text-start font-medium", c.className)}>
                {c.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={r.id ?? i} onClick={onRow ? () => onRow(r) : undefined} className={cn("border-b border-line/60 last:border-0", onRow && "cursor-pointer hover:bg-panel-2")}>
              {cols.map((c) => (
                <td key={c.key} className={cn("px-3 py-2 align-top", c.className)}>
                  {c.render ? c.render(r) : (r[c.key] ?? "—")}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function PageHeader({ title, subtitle, actions }: { title: React.ReactNode; subtitle?: React.ReactNode; actions?: React.ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-xl font-bold">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-muted">{subtitle}</p>}
      </div>
      <div className="flex flex-wrap items-center gap-2">{actions}</div>
    </div>
  );
}

export function Progress({ value }: { value?: number | null }) {
  if (value === null || value === undefined) return <span className="text-xs text-muted">—</span>;
  return (
    <div className="flex items-center gap-2">
      <div className="h-1.5 w-full min-w-16 overflow-hidden rounded-full bg-panel-2">
        <div className="h-full rounded-full bg-primary" style={{ width: `${Math.min(100, Math.max(0, value))}%` }} />
      </div>
      <span className="text-xs tabular-nums text-muted">{Math.round(value)}%</span>
    </div>
  );
}

/** Small async-action helper: runs fn, shows toast-like message. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  useEffect(() => {
    if (!msg) return;
    const id = setTimeout(() => setMsg(null), 5000);
    return () => clearTimeout(id);
  }, [msg]);
  async function run(fn: () => Promise<any>, okText?: string) {
    setBusy(true);
    try {
      const r = await fn();
      if (okText) setMsg({ ok: true, text: okText });
      return r;
    } catch (e: any) {
      setMsg({ ok: false, text: e.message || String(e) });
    } finally {
      setBusy(false);
    }
  }
  const toast = msg ? (
    <div className={cn("fixed bottom-4 start-1/2 z-[60] max-w-md -translate-x-1/2 rounded-lg px-4 py-2 text-sm text-white shadow-lg rtl:translate-x-1/2", msg.ok ? "bg-success" : "bg-danger")}>{msg.text}</div>
  ) : null;
  return { busy, run, toast };
}

/** Very small markdown renderer (headings, lists, bold, tables, code) — no HTML injection. */
export function Markdown({ text }: { text?: string | null }) {
  if (!text) return null;
  const lines = text.split("\n");
  const out: React.ReactNode[] = [];
  let i = 0;
  const inline = (s: string, key: number) => {
    const parts = s.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
    return (
      <span key={key}>
        {parts.map((p, j) =>
          p.startsWith("**") && p.endsWith("**") ? <strong key={j}>{p.slice(2, -2)}</strong> : p.startsWith("`") && p.endsWith("`") ? <code key={j}>{p.slice(1, -1)}</code> : p,
        )}
      </span>
    );
  };
  while (i < lines.length) {
    const l = lines[i];
    if (/^\s*\|/.test(l)) {
      const rows: string[][] = [];
      while (i < lines.length && /^\s*\|/.test(lines[i])) {
        if (!/^\s*\|[\s:-]+\|/.test(lines[i]) || /[a-zA-Z0-9؀-ۿ]/.test(lines[i])) rows.push(lines[i].trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim()));
        i++;
      }
      out.push(
        <table key={i}>
          <thead>
            <tr>{rows[0]?.map((c, j) => <th key={j}>{inline(c, j)}</th>)}</tr>
          </thead>
          <tbody>
            {rows.slice(1).map((r, k) => (
              <tr key={k}>{r.map((c, j) => <td key={j}>{inline(c, j)}</td>)}</tr>
            ))}
          </tbody>
        </table>,
      );
      continue;
    }
    if (/^\s*[-*] /.test(l)) {
      const items: string[] = [];
      while (i < lines.length && /^\s*[-*] /.test(lines[i])) items.push(lines[i++].replace(/^\s*[-*] /, ""));
      out.push(<ul key={i}>{items.map((it, j) => <li key={j}>{inline(it, j)}</li>)}</ul>);
      continue;
    }
    if (/^\s*\d+\. /.test(l)) {
      const items: string[] = [];
      while (i < lines.length && /^\s*\d+\. /.test(lines[i])) items.push(lines[i++].replace(/^\s*\d+\. /, ""));
      out.push(<ol key={i}>{items.map((it, j) => <li key={j}>{inline(it, j)}</li>)}</ol>);
      continue;
    }
    const h = l.match(/^(#{1,3}) (.*)/);
    if (h) out.push(h[1].length === 1 ? <h1 key={i}>{h[2]}</h1> : h[1].length === 2 ? <h2 key={i}>{h[2]}</h2> : <h3 key={i}>{h[2]}</h3>);
    else if (l.trim()) out.push(<p key={i}>{inline(l, i)}</p>);
    i++;
  }
  return <div className="prose-office text-sm">{out}</div>;
}

/** Readable view of arbitrary JSON produced by agents (objects, lists, long text). */
export function DataView({ value }: { value: any }) {
  if (value === null || value === undefined || value === "" || (Array.isArray(value) && !value.length) || (typeof value === "object" && !Object.keys(value).length))
    return <span className="text-muted">—</span>;
  if (typeof value !== "object") {
    const s = String(value);
    return s.length > 120 || s.includes("\n") ? <Markdown text={s} /> : <span>{s}</span>;
  }
  if (Array.isArray(value)) {
    if (value.every((v) => v && typeof v === "object" && !Array.isArray(v))) {
      const keys = Array.from(new Set(value.flatMap((v) => Object.keys(v))));
      return (
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead><tr>{keys.map((k) => <th key={k} className="border border-line bg-panel-2 px-2 py-1 text-start">{k.replaceAll("_", " ")}</th>)}</tr></thead>
            <tbody>{value.map((row, i) => <tr key={i}>{keys.map((k) => <td key={k} className="border border-line px-2 py-1 align-top">{typeof row[k] === "object" ? JSON.stringify(row[k]) : String(row[k] ?? "—")}</td>)}</tr>)}</tbody>
          </table>
        </div>
      );
    }
    return <ul className="list-disc ps-5">{value.map((v, i) => <li key={i}><DataView value={v} /></li>)}</ul>;
  }
  return (
    <dl className="space-y-2">
      {Object.entries(value).map(([k, v]) => (
        <div key={k}>
          <dt className="text-xs font-medium text-muted">{k.replaceAll("_", " ")}</dt>
          <dd className="text-sm"><DataView value={v} /></dd>
        </div>
      ))}
    </dl>
  );
}
