"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Plus, Rocket } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import { useI18n } from "@/lib/i18n";
import { fmtDate, fmtNum } from "@/lib/format";
import { Badge, Button, Card, DataView, Field, Input, Loading, Modal, PageHeader, Select, Table, Textarea, useAction } from "@/components/ui";

const STAGES = ["lead", "qualified", "proposal", "negotiation", "won", "lost", "dormant"];
const STAGE_AR: Record<string, string> = { lead: "عميل محتمل", qualified: "مؤهل", proposal: "عرض مقدم", negotiation: "تفاوض", won: "تم الفوز", lost: "خسارة", dormant: "خامل" };

export default function CrmPage() {
  const { t, lang } = useI18n();
  const { canManage } = useAuth();
  const sp = useSearchParams();
  const router = useRouter();
  const ar = lang === "ar";
  const sl = (s: string) => (ar ? STAGE_AR[s] || s : s);
  const [stage, setStage] = useState("");
  const [q, setQ] = useState("");
  const [openId, setOpenId] = useState<number | null>(null);
  const [creating, setCreating] = useState(false);
  useEffect(() => {
    if (sp.get("id")) setOpenId(Number(sp.get("id")));
  }, [sp]);
  const { data: pipe } = useApi<any[]>("/crm/pipeline");
  const { data, reload } = useApi<any[]>(`/crm/clients?${new URLSearchParams({ ...(stage ? { stage } : {}), ...(q ? { q } : {}) })}`);
  return (
    <div className="space-y-4">
      <PageHeader
        title={t("crm")}
        subtitle={ar ? "لا تُرسل أي رسالة تسويقية لعميل دون موافقته المسجلة ودون موافقتك." : "No marketing message goes to a contact without their recorded consent and your approval."}
        actions={canManage && <Button onClick={() => setCreating(true)}><Plus className="size-4" />{ar ? "عميل جديد" : "New client"}</Button>}
      />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-7">
        {STAGES.map((s) => {
          const p = pipe?.find((x) => x.stage === s);
          return (
            <button key={s} onClick={() => setStage(stage === s ? "" : s)} className={`rounded-xl border bg-panel p-3 text-start shadow-sm ${stage === s ? "border-primary" : "border-line"}`}>
              <div className="text-xs text-muted">{sl(s)}</div>
              <div className="text-xl font-bold">{p?.count ?? 0}</div>
              <div className="text-[11px] text-muted">{p?.value != null ? `${fmtNum(p.value)} AED` : t("noData")}</div>
            </button>
          );
        })}
      </div>
      <Card pad={false} title={ar ? "العملاء" : "Clients"} actions={<Input placeholder="…" value={q} onChange={(e) => setQ(e.target.value)} className="w-48" />}>
        <Table
          rows={data}
          onRow={(r) => setOpenId(r.id)}
          cols={[
            { key: "name", label: ar ? "الاسم" : "Name" },
            { key: "org_type", label: ar ? "النوع" : "Type" },
            { key: "country", label: ar ? "الدولة" : "Country", render: (r) => [r.city, r.country].filter(Boolean).join(", ") || "—" },
            { key: "stage", label: ar ? "المرحلة" : "Stage", render: (r) => <Badge color="blue">{sl(r.stage)}</Badge> },
            { key: "value", label: ar ? "القيمة" : "Value", render: (r) => (r.estimated_value ? `${fmtNum(r.estimated_value)} ${r.currency}` : "—") },
            { key: "consent", label: ar ? "موافقة تسويقية" : "Consent", render: (r) => (r.consent_marketing ? <Badge color="green">✓</Badge> : <Badge>✗</Badge>) },
            { key: "next", label: ar ? "المتابعة القادمة" : "Next follow-up", render: (r) => fmtDate(r.next_follow_up, lang) },
          ]}
        />
      </Card>
      <ClientDetail id={openId} onClose={() => { setOpenId(null); if (sp.get("id")) router.replace("/crm"); reload(); }} />
      <NewClient open={creating} onClose={() => { setCreating(false); reload(); }} />
    </div>
  );
}

function ClientDetail({ id, onClose }: { id: number | null; onClose: () => void }) {
  const { lang } = useI18n();
  const { canManage } = useAuth();
  const { data: c, reload } = useApi<any>(id ? `/crm/clients/${id}` : null);
  const [note, setNote] = useState("");
  const { run, toast, busy } = useAction();
  const ar = lang === "ar";
  const patch = (body: any) => run(async () => { await api(`/crm/clients/${id}`, { method: "PATCH", body }); reload(); });
  const addNote = () => run(async () => { await api(`/crm/clients/${id}/activities`, { body: { kind: "note", summary: note } }); setNote(""); reload(); });
  const startBd = () => run(async () => { await api(`/crm/clients/${id}/start-workflow`, { method: "POST" }); }, ar ? "بدأ سير عمل تطوير الأعمال" : "Business development workflow started");
  return (
    <Modal open={!!id} onClose={onClose} wide title={c ? c.name : "…"}>
      {toast}
      {!c ? <Loading /> : (
        <div className="space-y-4 text-sm">
          <div className="grid gap-3 md:grid-cols-3">
            <div><div className="text-xs text-muted">{ar ? "جهة الاتصال" : "Contact"}</div>{c.contact_name || "—"}<div className="text-xs" dir="ltr">{c.contact_email} {c.contact_phone}</div></div>
            <div><div className="text-xs text-muted">{ar ? "القطاع" : "Sector"}</div>{c.sector || "—"}</div>
            <div><div className="text-xs text-muted">{ar ? "المصدر" : "Source"}</div>{c.source || "—"}</div>
          </div>
          {canManage && (
            <div className="flex flex-wrap items-center gap-2">
              <Select value={c.stage} onChange={(e) => patch({ stage: e.target.value })} options={STAGES.map((s) => [s, ar ? STAGE_AR[s] : s] as [string, string])} className="w-44" />
              <label className="flex items-center gap-1.5"><input type="checkbox" checked={!!c.consent_marketing} onChange={(e) => patch({ consent_marketing: e.target.checked })} />{ar ? "موافقة على التسويق" : "Marketing consent"}</label>
              <Button size="sm" onClick={startBd} disabled={busy}><Rocket className="size-3.5" />{ar ? "تكليف فريق تطوير الأعمال" : "Start BD workflow"}</Button>
            </div>
          )}
          {c.qualification && <Card title={ar ? "التأهيل" : "Qualification"}><DataView value={c.qualification} /></Card>}
          {c.notes && <Card title={ar ? "ملاحظات" : "Notes"}><DataView value={c.notes} /></Card>}
          <Card title={ar ? "سجل النشاط" : "Activity"}>
            <ul className="space-y-1.5">
              {(c.activities || []).map((a: any) => (
                <li key={a.id} className="flex gap-2 text-xs"><span className="w-28 shrink-0 text-muted">{fmtDate(a.at, lang, true)}</span><Badge>{a.kind}</Badge><span>{a.summary}</span></li>
              ))}
            </ul>
            {canManage && (
              <div className="mt-3 flex gap-2">
                <Textarea value={note} onChange={(e) => setNote(e.target.value)} className="min-h-10" placeholder={ar ? "إضافة ملاحظة…" : "Add a note…"} />
                <Button onClick={addNote} disabled={!note.trim()}>{ar ? "إضافة" : "Add"}</Button>
              </div>
            )}
          </Card>
          {c.emails?.length > 0 && (
            <Card title={ar ? "الرسائل" : "Emails"}>
              <ul className="space-y-1">{c.emails.map((e: any) => <li key={e.id}><a className="hover:underline" href={`/email?id=${e.id}`}>{e.subject}</a> <span className="text-xs text-muted">{fmtDate(e.received_at, lang)}</span></li>)}</ul>
            </Card>
          )}
        </div>
      )}
    </Modal>
  );
}

function NewClient({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { t, lang } = useI18n();
  const ar = lang === "ar";
  const [f, setF] = useState<any>({ name: "", org_type: "developer", country: "", city: "", sector: "", contact_name: "", contact_email: "", stage: "lead", source: "", estimated_value: "", probability: "", notes: "", consent_marketing: false });
  const { run, toast, busy } = useAction();
  const set = (k: string) => (ev: any) => setF({ ...f, [k]: ev.target.type === "checkbox" ? ev.target.checked : ev.target.value });
  const submit = () => run(async () => {
    await api("/crm/clients", { body: { ...f, contact_email: f.contact_email || null, estimated_value: f.estimated_value ? Number(f.estimated_value) : null, probability: f.probability ? Number(f.probability) : null } });
    onClose();
  });
  return (
    <Modal open={open} onClose={onClose} title={ar ? "عميل جديد" : "New client"}>
      {toast}
      <div className="space-y-3">
        <Field label={ar ? "الاسم" : "Name"}><Input value={f.name} onChange={set("name")} /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label={ar ? "النوع" : "Type"}><Select value={f.org_type} onChange={set("org_type")} options={["developer", "government", "contractor", "consultant", "private", "other"]} /></Field>
          <Field label={ar ? "المرحلة" : "Stage"}><Select value={f.stage} onChange={set("stage")} options={STAGES.map((s) => [s, ar ? STAGE_AR[s] : s] as [string, string])} /></Field>
          <Field label={ar ? "الدولة" : "Country"}><Input value={f.country} onChange={set("country")} /></Field>
          <Field label={ar ? "المدينة" : "City"}><Input value={f.city} onChange={set("city")} /></Field>
          <Field label={ar ? "جهة الاتصال" : "Contact name"}><Input value={f.contact_name} onChange={set("contact_name")} /></Field>
          <Field label={t("email_")}><Input type="email" value={f.contact_email} onChange={set("contact_email")} dir="ltr" /></Field>
          <Field label={ar ? "القيمة التقديرية" : "Est. value"}><Input type="number" value={f.estimated_value} onChange={set("estimated_value")} /></Field>
          <Field label={ar ? "الاحتمالية %" : "Probability %"}><Input type="number" min={0} max={100} value={f.probability} onChange={set("probability")} /></Field>
        </div>
        <Field label={ar ? "ملاحظات" : "Notes"}><Textarea value={f.notes} onChange={set("notes")} className="min-h-16" /></Field>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.consent_marketing} onChange={set("consent_marketing")} />{ar ? "لدينا موافقة مسجلة على التواصل التسويقي" : "We have recorded consent for marketing contact"}</label>
        <Button onClick={submit} disabled={busy || !f.name}>{t("create")}</Button>
      </div>
    </Modal>
  );
}
