"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { Pause, Play, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import { useEnum, useI18n } from "@/lib/i18n";
import { Avatar } from "@/lib/agents";
import { fmtDate, fmtRel } from "@/lib/format";
import { ChatPanel } from "@/components/chat";
import { Badge, Button, Card, Empty, ErrorBox, Field, Kpi, Loading, Progress, Select, StatusBadge, Table, Tabs, Textarea, useAction } from "@/components/ui";

export default function AgentProfile() {
  const { id } = useParams<{ id: string }>();
  const { t, pick, lang } = useI18n();
  const e = useEnum();
  const { isCeo } = useAuth();
  const { data: a, error, reload } = useApi<any>(`/agents/${id}`);
  const [tab, setTab] = useState("overview");
  const { busy, run, toast } = useAction();
  const ar = lang === "ar";
  if (error) return <ErrorBox error={error} />;
  if (!a) return <Loading />;
  const taskCols = [
    { key: "code", label: "#", render: (r: any) => <Link className="text-primary hover:underline" href={`/tasks?code=${r.code}`}>{r.code}</Link> },
    { key: "title", label: t("title") },
    { key: "status", label: t("status"), render: (r: any) => <StatusBadge value={r.status} /> },
    { key: "priority", label: t("priority"), render: (r: any) => <StatusBadge value={r.priority} /> },
    { key: "progress", label: "%", render: (r: any) => <Progress value={r.progress} /> },
    { key: "due_date", label: t("due"), render: (r: any) => fmtDate(r.due_date, lang) },
  ];
  const pauseResume = () => run(async () => {
    await api(`/agents/${id}/${a.status === "paused" ? "resume" : "pause"}`, { method: "POST" });
    reload();
  });
  return (
    <div className="space-y-4">
      {toast}
      <Card>
        <div className="flex flex-wrap items-start gap-4">
          <Avatar agent={a} size={64} />
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-xl font-bold">{pick(a.name, a.name_ar)}</h1>
              <Badge>{a.code}</Badge>
              <StatusBadge value={a.availability} />
            </div>
            <div className="text-sm text-muted">{pick(a.position, a.position_ar)} · {e(a.department)}</div>
            <p className="mt-2 max-w-3xl text-sm">{a.description}</p>
            <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
              <span>{ar ? "يرفع تقاريره إلى" : "Reports to"}: {a.reports_to_agent ? <Link className="text-primary" href={`/agents/${a.reports_to_agent.id}`}>{a.reports_to_agent.name}</Link> : t("ceo")}</span>
              <span>{ar ? "النموذج" : "Model"}: <code>{a.model}</code> ({a.model_tier})</span>
              <span>{ar ? "إصدار التعليمات" : "Prompt version"}: <code>{a.prompt_version}</code></span>
            </div>
          </div>
          {isCeo && (
            <Button variant={a.status === "paused" ? "success" : "outline"} onClick={pauseResume} disabled={busy}>
              {a.status === "paused" ? <Play className="size-4" /> : <Pause className="size-4" />}
              {a.status === "paused" ? t("resume") : t("pause")}
            </Button>
          )}
        </div>
      </Card>

      <Tabs
        value={tab}
        onChange={setTab}
        tabs={[
          ["overview", t("overviewTab")],
          ["tasks", `${t("pending")} (${a.pending_tasks.length})`],
          ["history", t("history")],
          ["documents", t("documents")],
          ["memory", t("memory")],
          ["timeline", t("timeline")],
          ["chat", ar ? "محادثة مباشرة" : "Direct chat"],
        ]}
      />

      {tab === "overview" && (
        <div className="grid gap-4 xl:grid-cols-3">
          <div className="space-y-4 xl:col-span-2">
            <Card title={t("current")}>
              {a.current_assignment ? (
                <Link href={`/tasks?code=${a.current_assignment.code}`} className="flex items-center justify-between gap-2 hover:underline">
                  <span>{a.current_assignment.code} · {a.current_assignment.title}</span>
                  <StatusBadge value={a.current_assignment.status} />
                </Link>
              ) : (
                <span className="text-sm text-muted">{t("none")}</span>
              )}
            </Card>
            <Card title={t("kpis")}>
              <div className="grid grid-cols-2 gap-3 md:grid-cols-3">
                {a.kpis.defined.map((k: any) => (
                  <Kpi key={k.key} label={k.label} k={k} />
                ))}
              </div>
            </Card>
            <Card title={ar ? "المسؤوليات" : "Responsibilities"}>
              <ul className="list-disc space-y-1 ps-5 text-sm">{(a.responsibilities || []).map((r: string, i: number) => <li key={i}>{r}</li>)}</ul>
            </Card>
            <Card title={ar ? "المُخرجات" : "Deliverables"}>
              <div className="flex flex-wrap gap-1.5">{(a.deliverables || []).map((d: string, i: number) => <Badge key={i} color="blue">{d}</Badge>)}</div>
            </Card>
          </div>
          <div className="space-y-4">
            <Card title={ar ? "الصلاحيات" : "Permissions"}>
              <dl className="space-y-2 text-xs">
                {Object.entries(a.permissions || {}).map(([k, v]) => (
                  <div key={k}>
                    <dt className="font-medium text-muted">{k.replaceAll("_", " ")}</dt>
                    <dd className="mt-0.5 flex flex-wrap gap-1">{Array.isArray(v) ? (v.length ? v.map((x: any) => <Badge key={x}>{x}</Badge>) : "—") : <Badge>{String(v)}</Badge>}</dd>
                  </div>
                ))}
              </dl>
            </Card>
            <Card title={ar ? "الأدوات" : "Tools"}>
              <div className="flex flex-wrap gap-1">{(a.tools || []).map((x: string) => <Badge key={x} color="purple">{x}</Badge>)}</div>
            </Card>
            {a.direct_reports.length > 0 && (
              <Card title={ar ? "الفريق" : "Direct reports"}>
                <ul className="space-y-1 text-sm">
                  {a.direct_reports.map((r: any) => (
                    <li key={r.id}>
                      <Link href={`/agents/${r.id}`} className="hover:underline">{r.name}</Link> <span className="text-xs text-muted">· {r.position}</span>
                    </li>
                  ))}
                </ul>
              </Card>
            )}
            {a.system_prompt && (
              <Card title={ar ? "تعليمات النظام (للقراءة فقط)" : "System prompt (read-only)"}>
                <pre className="max-h-80 overflow-auto whitespace-pre-wrap text-[11px] text-muted" dir="ltr">{a.system_prompt}</pre>
              </Card>
            )}
          </div>
        </div>
      )}
      {tab === "tasks" && <Card pad={false}><Table cols={taskCols} rows={a.pending_tasks} /></Card>}
      {tab === "history" && <Card pad={false}><Table cols={[...taskCols, { key: "completed_at", label: t("completed"), render: (r: any) => fmtDate(r.completed_at, lang) }]} rows={a.task_history} /></Card>}
      {tab === "documents" && (
        <Card pad={false}>
          <Table
            cols={[
              { key: "title", label: t("title"), render: (r: any) => <Link className="hover:underline" href={`/documents?id=${r.id}`}>{r.title}</Link> },
              { key: "category", label: ar ? "الفئة" : "Category" },
              { key: "status", label: t("status"), render: (r: any) => <StatusBadge value={r.status} /> },
              { key: "current_version", label: t("version") },
              { key: "updated_at", label: ar ? "آخر تعديل" : "Updated", render: (r: any) => fmtDate(r.updated_at, lang) },
            ]}
            rows={a.documents}
          />
        </Card>
      )}
      {tab === "memory" && <MemoryTab agent={a} reload={reload} />}
      {tab === "timeline" && (
        <Card>
          {a.timeline.length ? (
            <ol className="relative space-y-3 border-s border-line ps-4">
              {a.timeline.map((ev: any) => (
                <li key={ev.id} className="text-sm">
                  <span className="absolute -start-1.5 mt-1.5 size-3 rounded-full border-2 border-panel bg-primary" />
                  <div>{ev.message || ev.event_type} {ev.to_status && <StatusBadge value={ev.to_status} />}</div>
                  <div className="text-xs text-muted">{fmtDate(ev.at, lang, true)}</div>
                </li>
              ))}
            </ol>
          ) : (
            <Empty />
          )}
        </Card>
      )}
      {tab === "chat" && <ChatPanel agentId={a.id} />}
    </div>
  );
}

function MemoryTab({ agent, reload }: { agent: any; reload: () => void }) {
  const { lang } = useI18n();
  const { isCeo } = useAuth();
  const { run, toast } = useAction();
  const [kind, setKind] = useState("decision");
  const [content, setContent] = useState("");
  const [importance, setImportance] = useState("4");
  const ar = lang === "ar";
  const add = () => run(async () => {
    await api(`/agents/${agent.id}/memory`, { body: { kind, importance: Number(importance), content } });
    setContent("");
    reload();
  });
  const del = (mid: number) => run(async () => {
    await api(`/agents/${agent.id}/memory/${mid}`, { method: "DELETE" });
    reload();
  });
  return (
    <div className="grid gap-4 xl:grid-cols-3">
      {toast}
      <Card className="xl:col-span-2" title={ar ? "ذاكرة الموظف" : "Agent memory"}>
        {agent.memory.length ? (
          <ul className="divide-y divide-line">
            {agent.memory.map((m: any) => (
              <li key={m.id} className="flex items-start gap-2 py-2 text-sm">
                <Badge color="blue">{m.kind}</Badge>
                <div className="min-w-0 flex-1">
                  <div className="whitespace-pre-wrap">{m.content}</div>
                  <div className="text-[10px] text-muted">{fmtRel(m.created_at, lang)} · {ar ? "الأهمية" : "importance"} {m.importance}/5</div>
                </div>
                {isCeo && (
                  <button onClick={() => del(m.id)} className="rounded p-1 text-muted hover:text-danger">
                    <Trash2 className="size-4" />
                  </button>
                )}
              </li>
            ))}
          </ul>
        ) : (
          <Empty />
        )}
      </Card>
      {isCeo && (
        <Card title={ar ? "إضافة ملاحظة دائمة" : "Add a standing note"}>
          <div className="space-y-3">
            <Field label={ar ? "النوع" : "Kind"}>
              <Select value={kind} onChange={(e) => setKind(e.target.value)} options={["decision", "preference", "fact", "lesson", "context"]} />
            </Field>
            <Field label={ar ? "الأهمية" : "Importance"}>
              <Select value={importance} onChange={(e) => setImportance(e.target.value)} options={["1", "2", "3", "4", "5"]} />
            </Field>
            <Field label={ar ? "المحتوى" : "Content"}>
              <Textarea value={content} onChange={(e) => setContent(e.target.value)} />
            </Field>
            <Button onClick={add} disabled={!content.trim()}>{ar ? "حفظ في الذاكرة" : "Save to memory"}</Button>
          </div>
        </Card>
      )}
    </div>
  );
}
