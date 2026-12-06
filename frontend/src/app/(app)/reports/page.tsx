"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { FileBarChart } from "lucide-react";
import { api, fileUrl } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import { useI18n } from "@/lib/i18n";
import { useAgents } from "@/lib/agents";
import { fmtDate } from "@/lib/format";
import { Badge, Button, Card, Empty, Field, Kpi, PageHeader, Select, StatusBadge, Table, useAction } from "@/components/ui";

export default function ReportsPage() {
  const { t, lang, pick } = useI18n();
  const { canManage } = useAuth();
  const { map } = useAgents();
  const { data: docs, reload } = useApi<any[]>("/documents?category=report");
  const { data: usage } = useApi<any>("/system/usage");
  const { data: projects } = useApi<any[]>("/projects");
  const { data: k } = useApi<any>("/dashboard/kpis");
  const [kind, setKind] = useState("executive_briefing");
  const [fmt, setFmt] = useState("pptx");
  const [pid, setPid] = useState("");
  const { run, toast, busy } = useAction();
  const ar = lang === "ar";
  const gen = () => run(async () => {
    const r = await api("/reports/generate", { body: { kind, format: fmt, project_id: pid ? Number(pid) : null } });
    if (r.document) window.open(fileUrl(`/documents/${r.document.id}/download`), "_blank");
    reload();
    return r;
  }, ar ? "تم إنشاء التقرير" : "Report generated");
  const byAgent = (usage?.by_agent || []).map((x: any) => ({ ...x, name: map[x.agent_id] ? pick(map[x.agent_id].name, map[x.agent_id].name_ar) : x.agent_id }));
  const tip = { contentStyle: { background: "var(--panel)", border: "1px solid var(--border)", borderRadius: 8 } };
  return (
    <div className="space-y-4">
      {toast}
      <PageHeader title={t("reports")} subtitle={ar ? "التقارير تُبنى من بيانات النظام الحية فقط؛ ما لا توجد له بيانات يظهر \"لا توجد بيانات\"." : "Reports use live system data only; anything without data shows \"No data\"."} />
      {canManage && (
        <Card title={ar ? "إنشاء تقرير" : "Generate a report"}>
          <div className="flex flex-wrap items-end gap-3">
            <Field label={ar ? "النوع" : "Type"}>
              <Select value={kind} onChange={(e) => setKind(e.target.value)} className="w-64" options={[["executive_briefing", ar ? "الملخص التنفيذي الصباحي" : "Executive morning briefing"], ["end_of_day", ar ? "تقرير نهاية اليوم" : "End-of-day report"], ["project_progress", ar ? "تقرير تقدم مشروع" : "Project progress report"]]} />
            </Field>
            {kind === "project_progress" && (
              <>
                <Field label={ar ? "المشروع" : "Project"}><Select value={pid} onChange={(e) => setPid(e.target.value)} className="w-56" options={[["", "—"], ...(projects || []).map((p) => [String(p.id), `${p.code} · ${p.name}`] as [string, string])]} /></Field>
                <Field label={ar ? "الصيغة" : "Format"}><Select value={fmt} onChange={(e) => setFmt(e.target.value)} className="w-28" options={["pptx", "docx", "pdf", "xlsx"]} /></Field>
              </>
            )}
            <Button onClick={gen} disabled={busy || (kind === "project_progress" && !pid)}><FileBarChart className="size-4" />{t("generate")}</Button>
          </div>
        </Card>
      )}
      {k && (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          <Kpi label={ar ? "نسبة نجاح العروض" : "Proposal success rate"} k={k.proposal_success_rate} unit="%" />
          <Kpi label={ar ? "تكلفة الذكاء (30 يوم)" : "AI cost (30d)"} k={k.ai_cost_30d_usd} unit="$" />
          <Kpi label={ar ? "أداء الحملات" : "Campaign performance"} k={k.campaign_performance} />
          <Kpi label={ar ? "تفاعل التواصل" : "Social engagement"} k={k.social_engagement} />
        </div>
      )}
      <div className="grid gap-4 xl:grid-cols-2">
        <Card title={ar ? "استهلاك الذكاء الاصطناعي حسب اليوم (رموز)" : "AI usage by day (tokens)"}>
          {usage?.by_day?.length ? (
            <div dir="ltr"><ResponsiveContainer width="100%" height={240}>
              <BarChart data={usage.by_day}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                <XAxis dataKey="day" tick={{ fontSize: 11, fill: "var(--muted)" }} />
                <YAxis tick={{ fontSize: 11, fill: "var(--muted)" }} />
                <Tooltip {...tip} />
                <Bar dataKey="tokens" fill="#0f3d5c" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer></div>
          ) : <Empty text={t("noDataHint")} />}
        </Card>
        <Card title={ar ? "التشغيلات حسب الموظف" : "Runs by agent"}>
          {byAgent.length ? (
            <div dir="ltr"><ResponsiveContainer width="100%" height={240}>
              <BarChart data={byAgent} layout="vertical">
                <XAxis type="number" tick={{ fontSize: 11, fill: "var(--muted)" }} />
                <YAxis type="category" dataKey="name" width={130} tick={{ fontSize: 11, fill: "var(--muted)" }} />
                <Tooltip {...tip} />
                <Bar dataKey="runs" fill="#c89b3c" radius={4} />
              </BarChart>
            </ResponsiveContainer></div>
          ) : <Empty text={t("noDataHint")} />}
        </Card>
      </div>
      <Card title={ar ? "التقارير المُنشأة" : "Generated reports"} pad={false}>
        <Table rows={docs} cols={[
          { key: "title", label: t("title") },
          { key: "tags", label: ar ? "الوسوم" : "Tags", render: (r) => <div className="flex gap-1">{(r.tags || []).map((x: string) => <Badge key={x}>{x}</Badge>)}</div> },
          { key: "status", label: t("status"), render: (r) => <StatusBadge value={r.status} /> },
          { key: "created_at", label: ar ? "التاريخ" : "Date", render: (r) => fmtDate(r.created_at, lang, true) },
          { key: "dl", label: "", render: (r) => <a className="text-primary" href={fileUrl(`/documents/${r.id}/download`)}>{t("download")}</a> },
        ]} />
      </Card>
    </div>
  );
}
