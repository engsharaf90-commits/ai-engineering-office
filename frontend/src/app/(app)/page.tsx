"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import Link from "next/link";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { AlertTriangle, Briefcase, CheckCircle2, Clock, Coins, FileSignature, Mail, ShieldCheck, Users } from "lucide-react";
import { useApi } from "@/lib/hooks";
import { useEnum, useI18n } from "@/lib/i18n";
import { AgentName, useAgents } from "@/lib/agents";
import { fmtDate, fmtRel } from "@/lib/format";
import { Card, Empty, ErrorBox, Kpi, Loading, PageHeader, StatusBadge } from "@/components/ui";

export default function Overview() {
  const { t, lang } = useI18n();
  const e = useEnum();
  const { map } = useAgents();
  const { data: k, error } = useApi<any>("/dashboard/kpis");
  const { data: act } = useApi<any>("/activity?limit=12");
  const { data: approvals } = useApi<any[]>("/approvals?status=pending");
  const ar = lang === "ar";
  if (error) return <ErrorBox error={error} />;
  if (!k) return <Loading />;
  const dept = (k.department_performance?.value || []).map((d: any) => ({ ...d, name: e(d.department) }));
  const workload = (k.agent_workload?.value || []).map((w: any) => ({ name: map[w.agent_id] ? (ar ? map[w.agent_id].name_ar : map[w.agent_id].name) : w.agent_id, open: w.open }));
  const pva = k.planned_vs_actual;
  return (
    <div className="space-y-5">
      <PageHeader title={t("overview")} subtitle={`${ar ? "آخر تحديث" : "As of"} ${fmtDate(k.as_of, lang, true)} · ${ar ? "كل الأرقام من بيانات النظام الحقيقية فقط" : "All figures come from live system data only"}`} />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <Kpi label={ar ? "المشاريع النشطة" : "Active projects"} k={k.active_projects} icon={<Briefcase className="size-4" />} />
        <Kpi label={ar ? "تقدم الأعمال الهندسية" : "Engineering progress"} k={k.engineering_progress} unit="%" />
        <Kpi label={ar ? "مهام متأخرة" : "Overdue tasks"} k={k.overdue_tasks} icon={<AlertTriangle className="size-4 text-danger" />} />
        <Kpi label={ar ? "موافقات معلقة" : "Pending approvals"} k={k.pending_approvals} icon={<ShieldCheck className="size-4 text-accent" />} />
        <Kpi label={ar ? "مناقصات نشطة" : "Active tenders"} k={k.active_tenders} icon={<FileSignature className="size-4" />} />
        <Kpi label={ar ? "نسبة نجاح العروض" : "Proposal success rate"} k={k.proposal_success_rate} unit="%" />
        <Kpi label={ar ? "عملاء محتملون" : "Potential clients"} k={k.potential_clients} icon={<Users className="size-4" />} />
        <Kpi label={ar ? "قيمة الفرص (AED)" : "Pipeline value (AED)"} k={k.pipeline_value} />
        <Kpi label={ar ? "فرص جديدة (30 يوم)" : "New opportunities (30d)"} k={k.new_opportunities_30d} />
        <Kpi label={ar ? "رسائل بانتظار المعالجة" : "Pending emails"} k={k.pending_emails} icon={<Mail className="size-4" />} />
        <Kpi label={ar ? "أداء الحملات" : "Campaign performance"} k={k.campaign_performance} />
        <Kpi label={ar ? "تفاعل التواصل الاجتماعي" : "Social engagement"} k={k.social_engagement} />
      </div>

      <div className="grid gap-4 xl:grid-cols-3">
        <Card title={ar ? "أداء الإدارات" : "Department performance"} className="xl:col-span-2">
          {dept.length ? (
            <div dir="ltr"><ResponsiveContainer width="100%" height={260}>
              <BarChart data={dept}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                <XAxis dataKey="name" tick={{ fontSize: 11, fill: "var(--muted)" }} />
                <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: "var(--muted)" }} />
                <Tooltip contentStyle={{ background: "var(--panel)", border: "1px solid var(--border)", borderRadius: 8 }} />
                <Legend />
                <Bar dataKey="open" name={ar ? "مفتوحة" : "Open"} fill="#2b6cb0" radius={[4, 4, 0, 0]} />
                <Bar dataKey="completed" name={ar ? "مكتملة" : "Completed"} fill="#1f8a5b" radius={[4, 4, 0, 0]} />
                <Bar dataKey="overdue" name={ar ? "متأخرة" : "Overdue"} fill="#c0392b" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer></div>
          ) : (
            <Empty text={t("noDataHint")} />
          )}
        </Card>
        <Card title={ar ? "عبء العمل على الموظفين" : "Agent workload (open tasks)"}>
          {workload.length ? (
            <div dir="ltr"><ResponsiveContainer width="100%" height={260}>
              <BarChart data={workload} layout="vertical" margin={{ left: 10, right: 10 }}>
                <XAxis type="number" allowDecimals={false} tick={{ fontSize: 11, fill: "var(--muted)" }} />
                <YAxis type="category" dataKey="name" width={120} tick={{ fontSize: 11, fill: "var(--muted)" }} />
                <Tooltip contentStyle={{ background: "var(--panel)", border: "1px solid var(--border)", borderRadius: 8 }} />
                <Bar dataKey="open" name={ar ? "مفتوحة" : "Open"} fill="#c89b3c" radius={4} />
              </BarChart>
            </ResponsiveContainer></div>
          ) : (
            <Empty />
          )}
        </Card>
      </div>

      <div className="grid gap-4 xl:grid-cols-3">
        <Card title={ar ? "المخطط مقابل الفعلي" : "Planned vs actual progress"}>
          {pva?.status === "no_data" || !pva?.value?.length ? (
            <Empty text={pva?.note || t("noDataHint")} />
          ) : (
            <div dir="ltr"><ResponsiveContainer width="100%" height={220}>
              <BarChart data={pva.value}>
                <XAxis dataKey="code" tick={{ fontSize: 11, fill: "var(--muted)" }} />
                <YAxis domain={[0, 100]} tick={{ fontSize: 11, fill: "var(--muted)" }} />
                <Tooltip contentStyle={{ background: "var(--panel)", border: "1px solid var(--border)", borderRadius: 8 }} />
                <Legend />
                <Bar dataKey="planned" name={ar ? "مخطط" : "Planned"} fill="#8fa0b8" />
                <Bar dataKey="actual" name={ar ? "فعلي" : "Actual"} fill="#0f3d5c" />
              </BarChart>
            </ResponsiveContainer></div>
          )}
        </Card>
        <Card title={ar ? "مواعيد المناقصات القادمة (21 يوم)" : "Upcoming tender deadlines (21 days)"}>
          {k.upcoming_tender_deadlines?.value?.length ? (
            <ul className="space-y-2 text-sm">
              {k.upcoming_tender_deadlines.value.map((x: any) => (
                <li key={x.id} className="flex items-center justify-between gap-2">
                  <Link href={`/tenders?id=${x.id}`} className="truncate hover:underline">
                    {x.title}
                  </Link>
                  <span className="flex shrink-0 items-center gap-1 text-xs text-warning">
                    <Clock className="size-3" />
                    {fmtDate(x.deadline || x.submission_deadline, lang)}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <Empty />
          )}
        </Card>
        <Card title={ar ? "استهلاك الذكاء الاصطناعي" : "AI usage"}>
          <div className="grid grid-cols-2 gap-3">
            <Kpi label={ar ? "رموز اليوم" : "Tokens today"} k={k.ai_tokens_today} />
            <Kpi label={ar ? "تكلفة اليوم" : "Cost today"} k={k.ai_cost_today_usd} unit="$" icon={<Coins className="size-4" />} />
            <Kpi label={ar ? "رموز 30 يوم" : "Tokens 30d"} k={k.ai_tokens_30d} />
            <Kpi label={ar ? "تكلفة 30 يوم" : "Cost 30d"} k={k.ai_cost_30d_usd} unit="$" />
          </div>
          <p className="mt-2 text-[11px] text-muted">{ar ? "عند تسجيل الدخول بخطة Claude تُحسب الاستخدامات من حدود الخطة وليس كفاتورة." : "With Claude plan sign-in, usage counts against plan limits, not a bill."}</p>
        </Card>
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card title={t("approvals")} actions={<Link href="/approvals" className="text-xs text-primary">{ar ? "عرض الكل" : "View all"}</Link>}>
          {approvals?.length ? (
            <ul className="divide-y divide-line text-sm">
              {approvals.slice(0, 6).map((a) => (
                <li key={a.id} className="flex items-center justify-between gap-2 py-2">
                  <Link href={`/approvals?id=${a.id}`} className="truncate hover:underline">
                    {a.title}
                  </Link>
                  <StatusBadge value={a.gate_type} />
                </li>
              ))}
            </ul>
          ) : (
            <Empty icon={<CheckCircle2 className="size-7 text-success" />} text={ar ? "لا توجد موافقات معلقة" : "No pending approvals"} />
          )}
        </Card>
        <Card title={t("activity")} actions={<Link href="/activity" className="text-xs text-primary">{ar ? "عرض الكل" : "View all"}</Link>}>
          {act?.events?.length ? (
            <ul className="space-y-2 text-sm">
              {act.events.map((ev: any) => (
                <li key={ev.id} className="flex gap-2">
                  <span className="mt-1.5 size-1.5 shrink-0 rounded-full bg-primary" />
                  <div className="min-w-0">
                    <div className="truncate">
                      <span className="font-medium">{ev.task_code}</span> · {ev.message || ev.event_type}
                    </div>
                    <div className="text-xs text-muted">
                      <AgentName id={ev.agent_id} map={map} /> · {fmtRel(ev.at, lang)}
                    </div>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <Empty />
          )}
        </Card>
      </div>
      <Card title={ar ? "حالة المُخرجات" : "Deliverable status"}>
        {k.deliverable_status?.value && Object.keys(k.deliverable_status.value).length ? (
          <div className="flex flex-wrap gap-3">
            {Object.entries(k.deliverable_status.value).map(([s, n]) => (
              <div key={s} className="rounded-lg border border-line px-3 py-2 text-sm">
                <StatusBadge value={s} /> <span className="ms-2 font-bold">{String(n)}</span>
              </div>
            ))}
          </div>
        ) : (
          <Empty />
        )}
      </Card>
    </div>
  );
}
