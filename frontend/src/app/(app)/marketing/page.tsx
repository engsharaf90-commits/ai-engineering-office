"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useState } from "react";
import { Plus } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import { useI18n } from "@/lib/i18n";
import { fmtDate } from "@/lib/format";
import { Badge, Button, Card, Field, Input, Modal, Select, StatusBadge, Table, Textarea, useAction } from "@/components/ui";
import { DepartmentPage } from "@/components/department";

export default function MarketingPage() {
  const { t, lang } = useI18n();
  const ar = lang === "ar";
  const { canManage } = useAuth();
  const { data: campaigns, reload } = useApi<any[]>("/campaigns");
  const [creating, setCreating] = useState(false);
  return (
    <DepartmentPage
      title={t("marketing")}
      subtitle={ar ? "التسويق وتطوير الأعمال. لا يُنشر أي محتوى ولا تُطلق أي حملة مدفوعة إلا بموافقتك." : "Marketing and business development. Nothing is published and no paid campaign launches without your approval."}
      departments={["marketing", "business_development"]}
      workflow="marketing_workflow"
    >
      <Card title={ar ? "الحملات" : "Campaigns"} actions={canManage && <Button size="sm" variant="outline" onClick={() => setCreating(true)}><Plus className="size-3.5" />{t("add")}</Button>} pad={false}>
        <Table
          rows={campaigns}
          cols={[
            { key: "name", label: ar ? "الاسم" : "Name" },
            { key: "platform", label: ar ? "المنصة" : "Platform" },
            { key: "paid", label: ar ? "مدفوعة" : "Paid", render: (r) => (r.paid ? <Badge color="amber">{ar ? "مدفوعة — تتطلب موافقة" : "paid — needs approval"}</Badge> : <Badge>{ar ? "مجانية" : "organic"}</Badge>) },
            { key: "status", label: t("status"), render: (r) => <StatusBadge value={r.status} /> },
            { key: "dates", label: ar ? "الفترة" : "Period", render: (r) => `${fmtDate(r.start_date, lang)} – ${fmtDate(r.end_date, lang)}` },
            { key: "metrics", label: ar ? "النتائج" : "Results", render: (r) => (r.metrics_source ? <span className="text-xs">{JSON.stringify(r.metrics)}</span> : <span className="text-xs text-muted">{t("noData")}</span>) },
          ]}
        />
      </Card>
      <NewCampaign open={creating} onClose={() => { setCreating(false); reload(); }} />
    </DepartmentPage>
  );
}

function NewCampaign({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { t, lang } = useI18n();
  const ar = lang === "ar";
  const [f, setF] = useState<any>({ name: "", platform: "linkedin", objective: "", start_date: "", end_date: "", paid: false, budget: "" });
  const { run, toast, busy } = useAction();
  const set = (k: string) => (ev: any) => setF({ ...f, [k]: ev.target.type === "checkbox" ? ev.target.checked : ev.target.value });
  const submit = () => run(async () => {
    await api("/campaigns", { body: { ...f, start_date: f.start_date || null, end_date: f.end_date || null, budget: f.budget ? Number(f.budget) : null } });
    onClose();
  });
  return (
    <Modal open={open} onClose={onClose} title={ar ? "حملة جديدة" : "New campaign"}>
      {toast}
      <div className="space-y-3">
        <Field label={ar ? "الاسم" : "Name"}><Input value={f.name} onChange={set("name")} /></Field>
        <Field label={ar ? "المنصة" : "Platform"}><Select value={f.platform} onChange={set("platform")} options={["linkedin", "facebook", "youtube", "email", "multi"]} /></Field>
        <Field label={ar ? "الهدف" : "Objective"}><Textarea value={f.objective} onChange={set("objective")} className="min-h-16" /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label={ar ? "البداية" : "Start"}><Input type="date" value={f.start_date} onChange={set("start_date")} /></Field>
          <Field label={ar ? "النهاية" : "End"}><Input type="date" value={f.end_date} onChange={set("end_date")} /></Field>
        </div>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.paid} onChange={set("paid")} />{ar ? "حملة مدفوعة (تتطلب موافقتك قبل الإطلاق)" : "Paid campaign (requires your approval to launch)"}</label>
        {f.paid && <Field label={ar ? "الميزانية" : "Budget"}><Input type="number" value={f.budget} onChange={set("budget")} /></Field>}
        <Button onClick={submit} disabled={busy || !f.name}>{t("create")}</Button>
      </div>
    </Modal>
  );
}
