"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import Link from "next/link";
import { useState } from "react";
import { Rocket } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Avatar, useAgents } from "@/lib/agents";
import { useApi } from "@/lib/hooks";
import { useI18n } from "@/lib/i18n";
import { Button, Card, Field, Input, Modal, PageHeader, Select, StatusBadge, Textarea, useAction } from "./ui";
import { TaskDetail, TaskTable } from "./tasks";

export function StartWorkflowModal({ open, onClose, workflow, withProject }: { open: boolean; onClose: () => void; workflow: string; withProject?: boolean }) {
  const { t, lang } = useI18n();
  const ar = lang === "ar";
  const { data: projects } = useApi<any[]>(open && withProject ? "/projects" : null);
  const [f, setF] = useState<any>({ title: "", description: "", due_in_days: "7", project_id: "" });
  const { run, toast, busy } = useAction();
  const set = (k: string) => (ev: any) => setF({ ...f, [k]: ev.target.value });
  const submit = () =>
    run(async () => {
      const params: any = { title: f.title, description: f.description, due_in_days: Number(f.due_in_days) };
      if (withProject && f.project_id) params.project_id = Number(f.project_id);
      const path = workflow === "marketing_workflow" ? "/marketing/start-workflow" : `/workflows/${workflow}/run`;
      await api(path, { body: params });
      onClose();
    }, ar ? "بدأ سير العمل وأُنشئت المهام" : "Workflow started and tasks created");
  return (
    <Modal open={open} onClose={onClose} title={ar ? "بدء سير عمل جديد" : "Start a new workflow"}>
      {toast}
      <div className="space-y-3">
        <Field label={t("title")}><Input value={f.title} onChange={set("title")} /></Field>
        <Field label={t("description")} hint={ar ? "اكتب المتطلبات بوضوح. لن يخترع الموظفون أرقاماً أو أنظمة غير موجودة في المصادر." : "Describe the requirements. Agents will not invent figures or regulations that are not in the sources."}>
          <Textarea value={f.description} onChange={set("description")} />
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label={ar ? "المدة (أيام)" : "Duration (days)"}><Input type="number" min={1} value={f.due_in_days} onChange={set("due_in_days")} /></Field>
          {withProject && (
            <Field label={ar ? "المشروع" : "Project"}>
              <Select value={f.project_id} onChange={set("project_id")} options={[["", "—"], ...(projects || []).map((p) => [String(p.id), `${p.code} · ${p.name}`] as [string, string])]} />
            </Field>
          )}
        </div>
        <Button onClick={submit} disabled={busy || !f.title.trim()}><Rocket className="size-4" />{t("start")}</Button>
      </div>
    </Modal>
  );
}

export function DepartmentPage({ title, subtitle, departments, workflow, withProject, children }: { title: string; subtitle?: string; departments: string[]; workflow?: string; withProject?: boolean; children?: React.ReactNode }) {
  const { t, pick, lang } = useI18n();
  const { canManage } = useAuth();
  const { agents } = useAgents();
  const [openId, setOpenId] = useState<number | null>(null);
  const [starting, setStarting] = useState(false);
  const team = (agents || []).filter((a) => departments.includes(a.department));
  const ar = lang === "ar";
  return (
    <div className="space-y-4">
      <PageHeader
        title={title}
        subtitle={subtitle}
        actions={workflow && canManage && <Button onClick={() => setStarting(true)}><Rocket className="size-4" />{ar ? "بدء سير العمل" : "Start workflow"}</Button>}
      />
      <Card title={ar ? `الفريق (${team.length})` : `Team (${team.length})`}>
        <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
          {team.map((a) => (
            <Link key={a.id} href={`/agents/${a.id}`} className="flex items-center gap-2 rounded-lg border border-line p-2 hover:bg-panel-2">
              <Avatar agent={a} size={34} />
              <div className="min-w-0 flex-1">
                <div className="truncate text-sm font-medium">{pick(a.name, a.name_ar)}</div>
                <div className="truncate text-[11px] text-muted">{pick(a.position, a.position_ar)}</div>
                <div className="truncate text-[11px] text-muted">{a.current_assignment ? `${a.current_assignment.code} · ${a.current_assignment.title}` : t("none")}</div>
              </div>
              <StatusBadge value={a.availability} />
            </Link>
          ))}
        </div>
      </Card>
      {children}
      {departments.map((d) => (
        <Card key={d} title={`${ar ? "مهام" : "Tasks"} — ${d.replaceAll("_", " ")}`} pad={false}>
          <TaskTable query={`department=${d}&limit=100`} onOpen={setOpenId} />
        </Card>
      ))}
      <TaskDetail taskId={openId} onClose={() => setOpenId(null)} />
      {workflow && <StartWorkflowModal open={starting} onClose={() => setStarting(false)} workflow={workflow} withProject={withProject} />}
    </div>
  );
}
