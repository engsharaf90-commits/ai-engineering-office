"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Plus } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import { useEnum, useI18n } from "@/lib/i18n";
import { AgentName, useAgents } from "@/lib/agents";
import { cn, fmtDate } from "@/lib/format";
import { Badge, Button, Card, Empty, Field, Input, Loading, Modal, PageHeader, Progress, Select, StatusBadge, Tabs, Textarea, useAction } from "@/components/ui";
import { NewTaskModal, TaskDetail, TaskTable } from "@/components/tasks";

const COLS = ["NEW", "ASSIGNED", "IN_PROGRESS", "INTERNAL_REVIEW", "REVISION", "CEO_APPROVAL", "BLOCKED", "OVERDUE", "COMPLETED"];

export default function ProjectsPage() {
  const { t, lang } = useI18n();
  const { canManage } = useAuth();
  const sp = useSearchParams();
  const [tab, setTab] = useState(sp.get("project") ? "projects" : "kanban");
  const [openId, setOpenId] = useState<number | null>(sp.get("task") ? Number(sp.get("task")) : null);
  const [creating, setCreating] = useState(false);
  const ar = lang === "ar";
  return (
    <div className="space-y-4">
      <PageHeader title={t("projects")} actions={canManage && <Button onClick={() => setCreating(true)}><Plus className="size-4" />{t("newTask")}</Button>} />
      <Tabs value={tab} onChange={setTab} tabs={[["kanban", t("kanban")], ["gantt", t("gantt")], ["list", t("list")], ["projects", ar ? "المشاريع" : "Projects"]]} />
      {tab === "kanban" && <Kanban onOpen={setOpenId} />}
      {tab === "gantt" && <Gantt onOpen={setOpenId} />}
      {tab === "list" && <Card pad={false}><TaskTable query="top_level=false&limit=300" onOpen={setOpenId} /></Card>}
      {tab === "projects" && <Projects focus={sp.get("project")} onOpen={setOpenId} />}
      <TaskDetail taskId={openId} onClose={() => setOpenId(null)} />
      <NewTaskModal open={creating} onClose={() => setCreating(false)} onCreated={(r) => setOpenId(r.id)} />
    </div>
  );
}

function Kanban({ onOpen }: { onOpen: (id: number) => void }) {
  const e = useEnum();
  const { map } = useAgents();
  const { lang } = useI18n();
  const { data } = useApi<Record<string, any[]>>("/kanban");
  if (!data) return <Loading />;
  return (
    <div className="flex gap-3 overflow-x-auto pb-3">
      {COLS.map((c) => (
        <div key={c} className="w-72 shrink-0 rounded-xl border border-line bg-panel-2/60">
          <div className="flex items-center justify-between px-3 py-2 text-sm font-semibold">
            <StatusBadge value={c} />
            <span className="text-xs text-muted">{data[c]?.length || 0}</span>
          </div>
          <div className="max-h-[calc(100vh-17rem)] space-y-2 overflow-y-auto p-2">
            {(data[c] || []).map((x) => (
              <button key={x.id} onClick={() => onOpen(x.id)} className="block w-full rounded-lg border border-line bg-panel p-2.5 text-start text-sm shadow-sm hover:border-primary/50">
                <div className="flex items-center justify-between text-[11px] text-muted">
                  <span>{x.code}</span>
                  <StatusBadge value={x.priority} />
                </div>
                <div className="mt-1 line-clamp-2 font-medium">{x.title}</div>
                <div className="mt-1.5 flex items-center justify-between text-[11px] text-muted">
                  <AgentName id={x.assigned_agent_id} map={map} link={false} />
                  <span>{fmtDate(x.due_date, lang)}</span>
                </div>
                {x.progress > 0 && <div className="mt-1.5"><Progress value={x.progress} /></div>}
                <div className="mt-1 text-[10px] text-muted">{e(x.department)}</div>
              </button>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}

function Gantt({ onOpen }: { onOpen: (id: number) => void }) {
  const { lang } = useI18n();
  const { map } = useAgents();
  const { data } = useApi<any[]>("/gantt");
  if (!data) return <Loading />;
  const rows = data.filter((r) => r.start && r.end);
  if (!rows.length) return <Empty />;
  const min = Math.min(...rows.map((r) => new Date(r.start).getTime()));
  const max = Math.max(...rows.map((r) => new Date(r.end).getTime()), Date.now());
  const span = Math.max(max - min, 86400000);
  const pct = (d: string | number) => ((new Date(d).getTime() - min) / span) * 100;
  const days = Math.ceil(span / 86400000);
  const step = Math.max(1, Math.ceil(days / 12));
  const ticks = Array.from({ length: Math.floor(days / step) + 1 }, (_, i) => min + i * step * 86400000);
  const color: Record<string, string> = { COMPLETED: "bg-success", BLOCKED: "bg-danger", OVERDUE: "bg-danger", IN_PROGRESS: "bg-purple-500", CEO_APPROVAL: "bg-accent", INTERNAL_REVIEW: "bg-accent" };
  return (
    <Card pad={false}>
      <div className="overflow-x-auto">
        <div className="min-w-[900px]">
          <div className="flex border-b border-line text-[10px] text-muted">
            <div className="w-72 shrink-0 px-3 py-2" />
            <div className="relative h-8 flex-1">
              {ticks.map((tk) => (
                <span key={tk} className="absolute top-2 -translate-x-1/2 rtl:translate-x-1/2" style={{ insetInlineStart: `${pct(tk)}%` }}>
                  {fmtDate(new Date(tk).toISOString(), lang)}
                </span>
              ))}
            </div>
          </div>
          {rows.map((r) => (
            <div key={r.id} className="flex items-center border-b border-line/50 hover:bg-panel-2" onClick={() => onOpen(r.id)} role="button">
              <div className="w-72 shrink-0 truncate px-3 py-1.5 text-xs" style={{ paddingInlineStart: r.parent_id ? 24 : 12 }}>
                <b>{r.code}</b> {r.title}
                <div className="text-[10px] text-muted"><AgentName id={r.agent_id} map={map} link={false} /></div>
              </div>
              <div className="relative h-9 flex-1">
                <div className="absolute inset-y-0 w-px bg-danger/50" style={{ insetInlineStart: `${pct(Date.now())}%` }} />
                <div className={cn("absolute top-2.5 h-4 rounded", color[r.status] || "bg-info")} style={{ insetInlineStart: `${pct(r.start)}%`, width: `${Math.max(pct(r.end) - pct(r.start), 0.8)}%` }} title={`${r.status} ${r.progress}%`}>
                  <div className="h-full rounded bg-white/30" style={{ width: `${r.progress}%` }} />
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>
    </Card>
  );
}

function Projects({ focus, onOpen }: { focus: string | null; onOpen: (id: number) => void }) {
  const { t, lang } = useI18n();
  const { canManage } = useAuth();
  const { data, reload } = useApi<any[]>("/projects");
  const [creating, setCreating] = useState(false);
  const [sel, setSel] = useState<number | null>(focus ? Number(focus) : null);
  useEffect(() => {
    if (!sel && data?.length) setSel(data[0].id);
  }, [data, sel]);
  const ar = lang === "ar";
  if (!data) return <Loading />;
  const p = data.find((x) => x.id === sel);
  return (
    <div className="grid gap-4 xl:grid-cols-[20rem_1fr]">
      <Card title={ar ? "المشاريع" : "Projects"} actions={canManage && <Button size="sm" variant="outline" onClick={() => setCreating(true)}><Plus className="size-3.5" />{t("add")}</Button>} pad={false}>
        {data.length ? (
          <ul className="divide-y divide-line">
            {data.map((x) => (
              <li key={x.id}>
                <button onClick={() => setSel(x.id)} className={cn("w-full px-4 py-2.5 text-start text-sm", sel === x.id ? "bg-primary/10" : "hover:bg-panel-2")}>
                  <div className="flex justify-between"><b>{x.code}</b><StatusBadge value={x.status} /></div>
                  <div className="truncate">{x.name}</div>
                  <div className="mt-1"><Progress value={x.summary.progress.actual} /></div>
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <Empty />
        )}
      </Card>
      {p ? (
        <div className="space-y-4">
          <Card title={`${p.code} · ${p.name}`}>
            <div className="grid gap-3 text-sm md:grid-cols-4">
              <div><div className="text-xs text-muted">{ar ? "النوع" : "Kind"}</div>{p.kind}</div>
              <div><div className="text-xs text-muted">{ar ? "الموقع" : "Location"}</div>{p.location || "—"}</div>
              <div><div className="text-xs text-muted">{ar ? "البداية" : "Start"}</div>{fmtDate(p.start_date, lang)}</div>
              <div><div className="text-xs text-muted">{t("due")}</div>{fmtDate(p.due_date, lang)}</div>
            </div>
            {p.description && <p className="mt-3 text-sm">{p.description}</p>}
          </Card>
          <div className="grid gap-4 md:grid-cols-3">
            <Card title={ar ? "مخطط" : "Planned"}>
              {p.summary.progress.planned === null ? <span className="text-sm text-muted">{t("noData")} — {ar ? "حدّد تاريخ البداية والنهاية" : "set start and due dates"}</span> : <Progress value={p.summary.progress.planned} />}
              <div className="mt-1 text-[11px] text-muted">{p.summary.progress.planned_method}</div>
            </Card>
            <Card title={ar ? "فعلي" : "Actual"}>
              {p.summary.progress.actual === null ? <span className="text-sm text-muted">{t("noData")}</span> : <Progress value={p.summary.progress.actual} />}
              <div className="mt-1 text-[11px] text-muted">{p.summary.progress.actual_method}</div>
            </Card>
            <Card title={ar ? "الفرق" : "Variance"}>
              {p.summary.variance === null ? <span className="text-sm text-muted">{t("noData")}</span> : <span className={cn("text-2xl font-bold", p.summary.variance < 0 ? "text-danger" : "text-success")}>{p.summary.variance > 0 ? "+" : ""}{p.summary.variance}%</span>}
            </Card>
          </div>
          <Card title={ar ? "المهام حسب الحالة" : "Tasks by status"}>
            <div className="flex flex-wrap gap-2">
              {Object.entries(p.summary.tasks_by_status).map(([s, n]) => <span key={s} className="flex items-center gap-1"><StatusBadge value={s} /><b className="text-sm">{String(n)}</b></span>)}
              {!Object.keys(p.summary.tasks_by_status).length && <span className="text-sm text-muted">{t("empty")}</span>}
            </div>
          </Card>
          {p.summary.overdue.length > 0 && (
            <Card title={ar ? "متأخرات" : "Overdue"}>
              <ul className="space-y-1 text-sm">{p.summary.overdue.map((o: any) => <li key={o.code}><Badge color="red">{o.code}</Badge> {o.title} · {fmtDate(o.due, lang)}</li>)}</ul>
            </Card>
          )}
          <Card title={ar ? "مهام المشروع" : "Project tasks"} pad={false}>
            <TaskTable query={`project_id=${p.id}`} onOpen={onOpen} />
          </Card>
        </div>
      ) : (
        <Empty />
      )}
      <NewProject open={creating} onClose={() => { setCreating(false); reload(); }} />
    </div>
  );
}

function NewProject({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { t, lang } = useI18n();
  const [f, setF] = useState<any>({ code: "", name: "", kind: "engineering", description: "", location: "", start_date: "", due_date: "" });
  const { run, toast, busy } = useAction();
  const set = (k: string) => (ev: any) => setF({ ...f, [k]: ev.target.value });
  const ar = lang === "ar";
  const submit = () => run(async () => {
    await api("/projects", { body: { ...f, start_date: f.start_date || null, due_date: f.due_date || null } });
    onClose();
  });
  return (
    <Modal open={open} onClose={onClose} title={ar ? "مشروع جديد" : "New project"}>
      {toast}
      <div className="space-y-3">
        <div className="grid grid-cols-2 gap-3">
          <Field label={ar ? "الرمز" : "Code"}><Input value={f.code} onChange={set("code")} placeholder="PRJ-001" /></Field>
          <Field label={ar ? "النوع" : "Kind"}><Select value={f.kind} onChange={set("kind")} options={["engineering", "marketing", "tender", "business_development", "internal"]} /></Field>
        </div>
        <Field label={ar ? "الاسم" : "Name"}><Input value={f.name} onChange={set("name")} /></Field>
        <Field label={ar ? "الموقع" : "Location"}><Input value={f.location} onChange={set("location")} /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label={ar ? "البداية" : "Start"}><Input type="date" value={f.start_date} onChange={set("start_date")} /></Field>
          <Field label={t("due")}><Input type="date" value={f.due_date} onChange={set("due_date")} /></Field>
        </div>
        <Field label={t("description")}><Textarea value={f.description} onChange={set("description")} /></Field>
        <Button onClick={submit} disabled={busy || !f.code || !f.name}>{t("create")}</Button>
      </div>
    </Modal>
  );
}
