"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import Link from "next/link";
import { useState } from "react";
import { api, fileUrl } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { AgentName, useAgents } from "@/lib/agents";
import { useApi } from "@/lib/hooks";
import { useEnum, useI18n } from "@/lib/i18n";
import { fmtDate } from "@/lib/format";
import { Badge, Button, Card, ErrorBox, Field, Input, Loading, Markdown, Modal, Progress, Select, StatusBadge, Table, Textarea, useAction } from "./ui";

export const STATUSES = ["NEW", "ASSIGNED", "IN_PROGRESS", "INTERNAL_REVIEW", "REVISION", "CEO_APPROVAL", "COMPLETED", "BLOCKED", "OVERDUE", "REJECTED", "CANCELLED"];
const MANUAL_TARGETS: Record<string, string[]> = {
  NEW: ["ASSIGNED", "CANCELLED"],
  ASSIGNED: ["BLOCKED", "CANCELLED"],
  IN_PROGRESS: ["BLOCKED", "CANCELLED"],
  INTERNAL_REVIEW: ["REVISION", "CANCELLED"],
  REVISION: ["BLOCKED", "CANCELLED"],
  BLOCKED: ["ASSIGNED", "REVISION", "CANCELLED"],
  OVERDUE: ["ASSIGNED", "BLOCKED", "CANCELLED"],
  REJECTED: ["REVISION"],
};

export function TaskDetail({ taskId, onClose }: { taskId: number | null; onClose: () => void }) {
  const { t, lang } = useI18n();
  const e = useEnum();
  const { canManage } = useAuth();
  const { map } = useAgents();
  const { data: task, error, reload } = useApi<any>(taskId ? `/tasks/${taskId}` : null);
  const [comment, setComment] = useState("");
  const { run, toast, busy } = useAction();
  const ar = lang === "ar";
  const move = (to: string) =>
    run(async () => {
      const msg = window.prompt(ar ? "سبب التغيير (اختياري)" : "Reason (optional)") ?? "";
      await api(`/tasks/${taskId}/transition`, { body: { to, message: msg } });
      reload();
    });
  const addComment = () =>
    run(async () => {
      await api(`/tasks/${taskId}/comment`, { body: { message: comment } });
      setComment("");
      reload();
    });
  return (
    <Modal open={!!taskId} onClose={onClose} wide title={task ? `${task.code} · ${task.title}` : "…"}>
      {toast}
      <ErrorBox error={error} />
      {!task ? (
        <Loading />
      ) : (
        <div className="space-y-4 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge value={task.status} />
            <StatusBadge value={task.priority} />
            <Badge color="blue">{e(task.department)}</Badge>
            {task.requires_ceo_approval && <Badge color="gold">{t("approvalRequired")}</Badge>}
            {task.queued && <Badge color="purple">{ar ? "في طابور التنفيذ" : "queued for AI"}</Badge>}
          </div>
          <div className="grid gap-3 md:grid-cols-4">
            <Info label={t("agent")}><AgentName id={task.assigned_agent_id} map={map} /></Info>
            <Info label={ar ? "المراجع" : "Reviewer"}><AgentName id={task.reviewer_agent_id} map={map} /></Info>
            <Info label={t("due")}>{fmtDate(task.due_date, lang, true)}</Info>
            <Info label={ar ? "التقدم" : "Progress"}><Progress value={task.progress} /></Info>
            <Info label={ar ? "المصدر" : "Source"}>{task.source} · {task.created_by}</Info>
            <Info label={ar ? "التعديلات" : "Revisions"}>{task.revision_count}</Info>
            <Info label={ar ? "التكلفة" : "AI cost"}>{task.cost_usd != null ? `$${Number(task.cost_usd).toFixed(3)}` : "—"}</Info>
            <Info label={ar ? "تعتمد على" : "Depends on"}>{task.depends_on_codes?.join(", ") || "—"}</Info>
          </div>
          {task.blocked_reason && <ErrorBox error={task.blocked_reason} />}
          {task.parent && (
            <div className="text-xs text-muted">
              {ar ? "المهمة الأم" : "Parent"}: <Link className="text-primary" href={`/tasks?code=${task.parent.code}`}>{task.parent.code} · {task.parent.title}</Link>
            </div>
          )}
          {task.description && (
            <Card title={t("description")}>
              <Markdown text={task.description} />
            </Card>
          )}
          {task.output && (
            <Card title={ar ? "مخرجات الموظف" : "Agent output"}>
              <Markdown text={typeof task.output === "string" ? task.output : task.output.summary || JSON.stringify(task.output, null, 2)} />
            </Card>
          )}
          {task.review_notes && (
            <Card title={ar ? "ملاحظات المراجعة" : "Review notes"}>
              <Markdown text={task.review_notes} />
            </Card>
          )}
          {task.subtasks?.length > 0 && (
            <Card title={ar ? "المهام الفرعية" : "Subtasks"}>
              <ul className="divide-y divide-line">
                {task.subtasks.map((s: any) => (
                  <li key={s.id} className="flex items-center justify-between gap-2 py-1.5">
                    <Link href={`/tasks?code=${s.code}`} className="truncate hover:underline">{s.code} · {s.title}</Link>
                    <span className="flex shrink-0 items-center gap-2 text-xs"><AgentName id={s.assigned_agent_id} map={map} /><StatusBadge value={s.status} /></span>
                  </li>
                ))}
              </ul>
            </Card>
          )}
          {task.documents?.length > 0 && (
            <Card title={t("documents")}>
              <ul className="space-y-1">
                {task.documents.map((d: any) => (
                  <li key={d.id} className="flex items-center justify-between">
                    <Link className="hover:underline" href={`/documents?id=${d.id}`}>{d.title}</Link>
                    <a className="text-xs text-primary" href={fileUrl(`/documents/${d.id}/download`)}>{t("download")}</a>
                  </li>
                ))}
              </ul>
            </Card>
          )}
          {task.approvals?.length > 0 && (
            <Card title={t("approvals")}>
              {task.approvals.map((a: any) => (
                <Link key={a.id} href={`/approvals?id=${a.id}`} className="flex justify-between py-1 hover:underline">
                  <span>{a.title}</span>
                  <StatusBadge value={a.status} />
                </Link>
              ))}
            </Card>
          )}
          {task.messages?.length > 0 && (
            <Card title={ar ? "مراسلات الموظفين" : "Agent messages"}>
              <ul className="space-y-2">
                {task.messages.map((m: any) => (
                  <li key={m.id} className="rounded-lg bg-panel-2 p-2">
                    <div className="text-xs text-muted"><AgentName id={m.from_agent} map={map} /> → <AgentName id={m.to_agent} map={map} /> · {m.msg_type}{m.subject ? ` · ${m.subject}` : ""}</div>
                    <div className="whitespace-pre-wrap">{m.body}</div>
                  </li>
                ))}
              </ul>
            </Card>
          )}
          <Card title={t("timeline")}>
            <ol className="space-y-1.5">
              {task.events.map((ev: any) => (
                <li key={ev.id} className="flex gap-2 text-xs">
                  <span className="w-32 shrink-0 text-muted">{fmtDate(ev.at, lang, true)}</span>
                  <span className="w-28 shrink-0 truncate text-muted">{ev.actor}</span>
                  <span className="min-w-0 flex-1">
                    {ev.to_status && <StatusBadge value={ev.to_status} />} {ev.message || ev.event_type}
                  </span>
                </li>
              ))}
            </ol>
          </Card>
          {task.runs?.length > 0 && (
            <Card title={ar ? "تشغيلات الذكاء الاصطناعي" : "AI runs"}>
              <ul className="space-y-1 text-xs">
                {task.runs.map((r: any) => (
                  <li key={r.id} className="flex flex-wrap gap-3">
                    <StatusBadge value={r.status} /> <span>{r.model}</span>
                    <span>{(r.input_tokens || 0) + (r.output_tokens || 0)} tokens</span>
                    <span>${Number(r.cost_usd || 0).toFixed(4)}</span>
                    {r.error && <span className="text-danger">{r.error}</span>}
                  </li>
                ))}
              </ul>
            </Card>
          )}
          {canManage && (
            <div className="space-y-2 border-t border-line pt-3">
              <div className="flex flex-wrap gap-2">
                {(MANUAL_TARGETS[task.status] || []).map((s) => (
                  <Button key={s} size="sm" variant={s === "CANCELLED" ? "danger" : "outline"} onClick={() => move(s)} disabled={busy}>
                    → {e(s)}
                  </Button>
                ))}
                {task.status === "CEO_APPROVAL" && <Link href="/approvals" className="text-sm text-primary">{ar ? "اذهب لمركز الموافقات للاعتماد" : "Decide in the Approval Center"} →</Link>}
              </div>
              <div className="flex gap-2">
                <Input value={comment} onChange={(ev) => setComment(ev.target.value)} placeholder={ar ? "تعليق أو توجيه للموظف…" : "Comment or instruction to the agent…"} />
                <Button onClick={addComment} disabled={!comment.trim() || busy}>{t("send")}</Button>
              </div>
            </div>
          )}
        </div>
      )}
    </Modal>
  );
}

function Info({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="rounded-lg bg-panel-2 px-3 py-2">
      <div className="text-[11px] text-muted">{label}</div>
      <div className="mt-0.5 truncate">{children}</div>
    </div>
  );
}

export function NewTaskModal({ open, onClose, onCreated, defaults = {} }: { open: boolean; onClose: () => void; onCreated?: (t: any) => void; defaults?: any }) {
  const { t, lang, pick } = useI18n();
  const { agents } = useAgents();
  const { data: projects } = useApi<any[]>(open ? "/projects" : null);
  const [f, setF] = useState<any>({ title: "", description: "", assigned_agent_id: "project-manager", priority: "normal", due_date: "", project_id: "", requires_ceo_approval: false, ...defaults });
  const { run, toast, busy } = useAction();
  const ar = lang === "ar";
  const set = (k: string) => (ev: any) => setF({ ...f, [k]: ev.target.type === "checkbox" ? ev.target.checked : ev.target.value });
  const submit = () =>
    run(async () => {
      const body: any = { ...f, project_id: f.project_id ? Number(f.project_id) : null, due_date: f.due_date ? new Date(f.due_date).toISOString() : null };
      const r = await api("/tasks", { body });
      onCreated?.(r);
      onClose();
    });
  return (
    <Modal open={open} onClose={onClose} title={t("newTask")}>
      {toast}
      <div className="space-y-3">
        <Field label={t("title")}><Input value={f.title} onChange={set("title")} /></Field>
        <Field label={t("description")}><Textarea value={f.description} onChange={set("description")} /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label={t("agent")}>
            <Select value={f.assigned_agent_id} onChange={set("assigned_agent_id")} options={(agents || []).map((a) => [a.id, `${pick(a.name, a.name_ar)} — ${pick(a.position, a.position_ar)}`] as [string, string])} />
          </Field>
          <Field label={t("priority")}><Select value={f.priority} onChange={set("priority")} options={["low", "normal", "high", "critical"]} /></Field>
          <Field label={t("due")}><Input type="datetime-local" value={f.due_date} onChange={set("due_date")} /></Field>
          <Field label={ar ? "المشروع" : "Project"}>
            <Select value={f.project_id} onChange={set("project_id")} options={[["", "—"], ...(projects || []).map((p) => [String(p.id), `${p.code} · ${p.name}`] as [string, string])]} />
          </Field>
        </div>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={f.requires_ceo_approval} onChange={set("requires_ceo_approval")} /> {t("approvalRequired")}
        </label>
        <Button onClick={submit} disabled={busy || !f.title.trim()}>{t("create")}</Button>
      </div>
    </Modal>
  );
}

export function TaskTable({ query, onOpen }: { query: string; onOpen: (id: number) => void }) {
  const { t, lang } = useI18n();
  const { map } = useAgents();
  const { data } = useApi<any[]>(`/tasks?${query}`);
  return (
    <Table
      onRow={(r) => onOpen(r.id)}
      rows={data}
      cols={[
        { key: "code", label: "#", className: "whitespace-nowrap" },
        { key: "title", label: t("title") },
        { key: "agent", label: t("agent"), render: (r) => <AgentName id={r.assigned_agent_id} map={map} /> },
        { key: "status", label: t("status"), render: (r) => <StatusBadge value={r.status} /> },
        { key: "priority", label: t("priority"), render: (r) => <StatusBadge value={r.priority} /> },
        { key: "progress", label: "%", render: (r) => <Progress value={r.progress} /> },
        { key: "due", label: t("due"), render: (r) => fmtDate(r.due_date, lang), className: "whitespace-nowrap" },
      ]}
    />
  );
}

