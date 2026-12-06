"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Plus, Rocket, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import { useI18n } from "@/lib/i18n";
import { fmtDate, fmtNum } from "@/lib/format";
import { Badge, Button, Card, DataView, DemoBadge, Field, Input, Loading, Modal, PageHeader, Select, StatusBadge, Table, Tabs, Textarea, useAction } from "@/components/ui";

const T_STATUSES = ["identified", "evaluating", "bid", "no_bid", "preparing", "under_review", "awaiting_ceo", "submitted", "won", "lost", "cancelled"];

export default function TendersPage() {
  const { t, lang } = useI18n();
  const { canManage } = useAuth();
  const sp = useSearchParams();
  const router = useRouter();
  const [tab, setTab] = useState("tenders");
  const [status, setStatus] = useState("");
  const [openId, setOpenId] = useState<number | null>(null);
  const [creating, setCreating] = useState(false);
  useEffect(() => {
    if (sp.get("id")) setOpenId(Number(sp.get("id")));
  }, [sp]);
  const { data, reload } = useApi<any[]>(`/tenders${status ? `?status=${status}` : ""}`);
  const ar = lang === "ar";
  return (
    <div className="space-y-4">
      <PageHeader
        title={t("tenders")}
        subtitle={ar ? "لا تُقدَّم أي مناقصة إلا بموافقتك. أسعار الأتعاب تُحسب فقط من جدول الأسعار المعتمد." : "No tender is submitted without your approval. Fees are computed only from your approved rate card."}
        actions={canManage && <Button onClick={() => setCreating(true)}><Plus className="size-4" />{ar ? "مناقصة جديدة" : "New tender"}</Button>}
      />
      <Tabs value={tab} onChange={setTab} tabs={[["tenders", t("tenders")], ["rates", ar ? "جدول الأسعار المعتمد" : "Approved rate card"]]} />
      {tab === "tenders" && (
        <Card pad={false} actions={<Select value={status} onChange={(e) => setStatus(e.target.value)} options={[["", t("all")], ...T_STATUSES.map((s) => [s, s.replaceAll("_", " ")] as [string, string])]} className="w-44" />} title={t("tenders")}>
          <Table
            rows={data}
            onRow={(r) => setOpenId(r.id)}
            cols={[
              { key: "reference", label: ar ? "المرجع" : "Ref", render: (r) => <span className="whitespace-nowrap">{r.reference || "—"} <DemoBadge show={r.is_demo} /></span> },
              { key: "title", label: t("title") },
              { key: "issuer", label: ar ? "الجهة" : "Issuer" },
              { key: "country", label: ar ? "الدولة" : "Country" },
              { key: "deadline", label: ar ? "آخر موعد" : "Deadline", render: (r) => fmtDate(r.submission_deadline, lang, true) },
              { key: "value", label: ar ? "القيمة التقديرية" : "Est. value", render: (r) => (r.estimated_value ? `${fmtNum(r.estimated_value)} ${r.currency}` : "—") },
              { key: "status", label: t("status"), render: (r) => <StatusBadge value={r.status} /> },
            ]}
          />
        </Card>
      )}
      {tab === "rates" && <RateCards />}
      <TenderDetail id={openId} onClose={() => { setOpenId(null); if (sp.get("id")) router.replace("/tenders"); reload(); }} />
      <NewTender open={creating} onClose={() => { setCreating(false); reload(); }} />
    </div>
  );
}

function TenderDetail({ id, onClose }: { id: number | null; onClose: () => void }) {
  const { t, lang } = useI18n();
  const { canManage, isCeo } = useAuth();
  const { data: x, reload } = useApi<any>(id ? `/tenders/${id}` : null);
  const { run, toast, busy } = useAction();
  const ar = lang === "ar";
  const start = () => run(async () => {
    await api(`/tenders/${id}/start-workflow`, { method: "POST" });
    reload();
  }, ar ? "بدأ سير عمل المناقصة" : "Tender workflow started");
  const setStatus = (s: string) => run(async () => {
    await api(`/tenders/${id}`, { method: "PATCH", body: { status: s } });
    reload();
  });
  return (
    <Modal open={!!id} onClose={onClose} wide title={x ? x.title : "…"}>
      {toast}
      {!x ? <Loading /> : (
        <div className="space-y-4 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge value={x.status} /> <DemoBadge show={x.is_demo} />
            {x.bid_decision && <Badge color="gold">{ar ? "قرار المشاركة" : "Bid decision"}: {x.bid_decision}</Badge>}
            {x.bid_score != null && <Badge color="blue">{ar ? "التقييم" : "Score"}: {x.bid_score}</Badge>}
            {x.url && <a className="text-primary" href={x.url} target="_blank" rel="noreferrer noopener">{ar ? "رابط المناقصة" : "Tender link"} ↗</a>}
          </div>
          <div className="grid gap-3 md:grid-cols-4">
            <div><div className="text-xs text-muted">{ar ? "الجهة" : "Issuer"}</div>{x.issuer || "—"}</div>
            <div><div className="text-xs text-muted">{ar ? "المنصة" : "Platform"}</div>{x.platform || "—"}</div>
            <div><div className="text-xs text-muted">{ar ? "آخر موعد للتقديم" : "Submission"}</div>{fmtDate(x.submission_deadline, lang, true)}</div>
            <div><div className="text-xs text-muted">{ar ? "آخر موعد للاستفسارات" : "Clarifications"}</div>{fmtDate(x.clarification_deadline, lang, true)}</div>
          </div>
          {x.notes && <Card title={ar ? "ملاحظات" : "Notes"}><DataView value={x.notes} /></Card>}
          <Card title={ar ? "تقييم المشاركة" : "Bid / no-bid assessment"}><DataView value={x.bid_assessment} /></Card>
          <Card title={ar ? "المتطلبات" : "Requirements"}><DataView value={x.requirements} /></Card>
          <Card title={ar ? "مصفوفة المطابقة" : "Compliance matrix"}><DataView value={x.compliance_matrix} /></Card>
          <Card title={ar ? "عرض الأتعاب" : "Fee proposal"}><DataView value={x.fee_proposal} /></Card>
          <Card title={ar ? "المخاطر" : "Risks"}><DataView value={x.risks} /></Card>
          {canManage && (
            <div className="flex flex-wrap gap-2 border-t border-line pt-3">
              {["identified", "evaluating"].includes(x.status) && <Button onClick={start} disabled={busy}><Rocket className="size-4" />{ar ? "تكليف فريق المناقصات" : "Assign tender team"}</Button>}
              {isCeo && <Select value="" onChange={(e) => e.target.value && setStatus(e.target.value)} options={[["", ar ? "تسجيل نتيجة…" : "Record outcome…"], ["won", ar ? "فزنا" : "won"], ["lost", ar ? "خسرنا" : "lost"], ["no_bid", ar ? "عدم المشاركة" : "no bid"], ["cancelled", ar ? "ملغاة" : "cancelled"]]} className="w-48" />}
            </div>
          )}
          <p className="text-xs text-muted">{t("approvalRequired")}: {ar ? "التقديم يتم فقط عبر مركز الموافقات." : "submission happens only through the Approval Center."}</p>
        </div>
      )}
    </Modal>
  );
}

function NewTender({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { t, lang } = useI18n();
  const ar = lang === "ar";
  const [f, setF] = useState<any>({ title: "", reference: "", issuer: "", country: "", platform: "", url: "", submission_deadline: "", estimated_value: "", currency: "AED", notes: "" });
  const { run, toast, busy } = useAction();
  const set = (k: string) => (ev: any) => setF({ ...f, [k]: ev.target.value });
  const submit = () => run(async () => {
    await api("/tenders", { body: { ...f, submission_deadline: f.submission_deadline ? new Date(f.submission_deadline).toISOString() : null, estimated_value: f.estimated_value ? Number(f.estimated_value) : null } });
    onClose();
  });
  return (
    <Modal open={open} onClose={onClose} title={ar ? "تسجيل مناقصة" : "Register tender"}>
      {toast}
      <div className="space-y-3">
        <Field label={t("title")}><Input value={f.title} onChange={set("title")} /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label={ar ? "المرجع" : "Reference"}><Input value={f.reference} onChange={set("reference")} /></Field>
          <Field label={ar ? "الجهة" : "Issuer"}><Input value={f.issuer} onChange={set("issuer")} /></Field>
          <Field label={ar ? "الدولة" : "Country"}><Input value={f.country} onChange={set("country")} /></Field>
          <Field label={ar ? "المنصة" : "Platform"}><Input value={f.platform} onChange={set("platform")} /></Field>
          <Field label={ar ? "آخر موعد" : "Deadline"}><Input type="datetime-local" value={f.submission_deadline} onChange={set("submission_deadline")} /></Field>
          <Field label={ar ? "القيمة التقديرية" : "Est. value"}><Input type="number" value={f.estimated_value} onChange={set("estimated_value")} /></Field>
        </div>
        <Field label={ar ? "الرابط" : "URL"}><Input value={f.url} onChange={set("url")} dir="ltr" /></Field>
        <Field label={ar ? "ملاحظات / نطاق العمل" : "Notes / scope"}><Textarea value={f.notes} onChange={set("notes")} /></Field>
        <Button onClick={submit} disabled={busy || !f.title}>{t("create")}</Button>
      </div>
    </Modal>
  );
}

function RateCards() {
  const { t, lang } = useI18n();
  const { isCeo } = useAuth();
  const { data, reload } = useApi<any[]>("/rate-cards");
  const [f, setF] = useState<any>({ role: "", discipline: "", hourly_rate: "", currency: "AED" });
  const { run, toast } = useAction();
  const ar = lang === "ar";
  const add = () => run(async () => {
    await api("/rate-cards", { body: { ...f, hourly_rate: Number(f.hourly_rate) } });
    setF({ role: "", discipline: "", hourly_rate: "", currency: "AED" });
    reload();
  });
  const del = (rid: number) => run(async () => { await api(`/rate-cards/${rid}`, { method: "DELETE" }); reload(); });
  return (
    <Card title={ar ? "جدول الأسعار — يستخدمه مهندس المناقصات فقط بعد اعتمادك" : "Rate card — used by the Tender Engineer only once you approve it"}>
      {toast}
      <Table
        rows={data}
        empty={ar ? "لا توجد أسعار معتمدة بعد. لن يتم حساب أي أتعاب حتى تضيفها." : "No approved rates yet. No fee will be calculated until you add them."}
        cols={[
          { key: "role", label: ar ? "الدور" : "Role" },
          { key: "discipline", label: ar ? "التخصص" : "Discipline" },
          { key: "hourly_rate", label: ar ? "السعر/ساعة" : "Hourly rate", render: (r) => `${fmtNum(r.hourly_rate, 2)} ${r.currency}` },
          { key: "approved", label: t("status"), render: (r) => <StatusBadge value={r.approved ? "approved" : "disabled"} /> },
          { key: "x", label: "", render: (r) => isCeo && r.approved && <button onClick={() => del(r.id)} className="text-muted hover:text-danger"><Trash2 className="size-4" /></button> },
        ]}
      />
      {isCeo && (
        <div className="mt-3 grid grid-cols-2 gap-2 md:grid-cols-5">
          <Input placeholder={ar ? "الدور" : "Role"} value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })} />
          <Input placeholder={ar ? "التخصص" : "Discipline"} value={f.discipline} onChange={(e) => setF({ ...f, discipline: e.target.value })} />
          <Input type="number" placeholder={ar ? "السعر" : "Rate"} value={f.hourly_rate} onChange={(e) => setF({ ...f, hourly_rate: e.target.value })} />
          <Input placeholder="AED" value={f.currency} onChange={(e) => setF({ ...f, currency: e.target.value })} />
          <Button onClick={add} disabled={!f.role || !f.hourly_rate}>{ar ? "اعتماد" : "Approve rate"}</Button>
        </div>
      )}
    </Card>
  );
}
