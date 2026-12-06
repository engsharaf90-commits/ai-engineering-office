"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { RefreshCw, ShieldAlert, Sparkles } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import { useI18n } from "@/lib/i18n";
import { cn, fmtDate } from "@/lib/format";
import { Badge, Button, Card, DataView, DemoBadge, Empty, Field, Input, Loading, PageHeader, StatusBadge, Tabs, Textarea, useAction } from "@/components/ui";

export default function EmailPage() {
  const { t, lang } = useI18n();
  const { canManage } = useAuth();
  const sp = useSearchParams();
  const [tab, setTab] = useState("inbox");
  const [sel, setSel] = useState<number | null>(null);
  useEffect(() => {
    if (sp.get("id")) setSel(Number(sp.get("id")));
  }, [sp]);
  const { data: emails, reload } = useApi<any[]>("/emails");
  const { run, toast, busy } = useAction();
  const ar = lang === "ar";
  const sync = () => run(async () => { const r = await api("/emails/sync", { method: "POST" }); reload(); return r; }, ar ? "تمت المزامنة" : "Synced");
  const triage = () => run(async () => { const r = await api("/emails/triage", { method: "POST" }); return r; }, ar ? "تم تكليف مهندس البريد بفرز الرسائل" : "Gmail Marketing Engineer assigned to triage");
  return (
    <div className="space-y-4">
      {toast}
      <PageHeader
        title={t("email")}
        subtitle={ar ? "الموظفون يقرؤون ويصنّفون ويجهّزون مسودات فقط. لا يُرسل أو يُحذف أو يُحوّل أي بريد إلا بموافقتك." : "Agents only read, classify and draft. No email is sent, deleted or forwarded without your approval."}
        actions={canManage && (
          <>
            <Button variant="outline" onClick={sync} disabled={busy}><RefreshCw className="size-4" />{t("sync")}</Button>
            <Button onClick={triage} disabled={busy}><Sparkles className="size-4" />{ar ? "فرز ذكي" : "AI triage"}</Button>
          </>
        )}
      />
      <Tabs value={tab} onChange={setTab} tabs={[["inbox", ar ? "الوارد" : "Inbox"], ["drafts", ar ? "المسودات" : "Drafts"]]} />
      {tab === "inbox" && (
        <div className="grid gap-4 xl:grid-cols-[24rem_1fr]">
          <Card pad={false}>
            {!emails ? <Loading /> : emails.length ? (
              <ul className="max-h-[calc(100vh-16rem)] divide-y divide-line overflow-y-auto">
                {emails.map((m) => (
                  <li key={m.id}>
                    <button onClick={() => setSel(m.id)} className={cn("w-full px-3 py-2.5 text-start", sel === m.id ? "bg-primary/10" : "hover:bg-panel-2", !m.processed && "font-semibold")}>
                      <div className="flex items-center justify-between gap-2 text-xs text-muted">
                        <span className="truncate" dir="ltr">{m.from_addr}</span>
                        <span className="shrink-0">{fmtDate(m.received_at, lang)}</span>
                      </div>
                      <div className="truncate text-sm">{m.subject}</div>
                      <div className="mt-1 flex flex-wrap gap-1">
                        <DemoBadge show={m.is_demo} />
                        {m.injection_flagged && <Badge color="red">{ar ? "محتوى مشبوه" : "suspicious"}</Badge>}
                        {m.category && <Badge color="blue">{m.category}</Badge>}
                        {m.urgency && <StatusBadge value={m.urgency} />}
                        {m.is_lead && <Badge color="green">{ar ? "فرصة" : "lead"}</Badge>}
                      </div>
                    </button>
                  </li>
                ))}
              </ul>
            ) : <Empty text={ar ? "لا توجد رسائل. اربط Gmail من صفحة التكاملات أو فعّل البيانات التجريبية." : "No emails. Connect Gmail in Integrations or enable demo data."} />}
          </Card>
          {sel ? <EmailView id={sel} /> : <Card><Empty /></Card>}
        </div>
      )}
      {tab === "drafts" && <Drafts />}
    </div>
  );
}

function EmailView({ id }: { id: number }) {
  const { lang } = useI18n();
  const { data: m } = useApi<any>(`/emails/${id}`);
  const ar = lang === "ar";
  if (!m) return <Card><Loading /></Card>;
  return (
    <Card title={<span className="flex items-center gap-2">{m.subject} <DemoBadge show={m.is_demo} /></span>}>
      <div className="mb-3 text-xs text-muted" dir="ltr">{m.from_addr} → {(m.to_addrs || []).join(", ")} · {fmtDate(m.received_at, lang, true)}</div>
      {m.injection_flagged && (
        <div className="mb-3 flex gap-2 rounded-lg border border-danger/40 bg-danger/10 p-3 text-sm text-danger">
          <ShieldAlert className="size-4 shrink-0" />
          {ar ? "هذه الرسالة تحتوي على تعليمات مشبوهة موجهة للذكاء الاصطناعي. تم عزلها ولن ينفذ أي موظف ما فيها." : "This email contains suspicious instructions aimed at AI. It is isolated; no agent will act on them."}
        </div>
      )}
      <div className="rounded-lg border border-line bg-panel-2 p-3 text-sm whitespace-pre-wrap">{m.body_text || m.snippet}</div>
      {m.extracted && Object.keys(m.extracted).length > 0 && <div className="mt-3"><div className="mb-1 text-xs font-semibold text-muted">{ar ? "ما استخرجه الموظف" : "Extracted by the agent"}</div><DataView value={m.extracted} /></div>}
    </Card>
  );
}

function Drafts() {
  const { t, lang } = useI18n();
  const { canManage } = useAuth();
  const { data, reload } = useApi<any[]>("/email-drafts");
  const [edit, setEdit] = useState<any>(null);
  const { run, toast, busy } = useAction();
  const ar = lang === "ar";
  const save = () => run(async () => {
    await api(`/email-drafts/${edit.id}`, { method: "PATCH", body: { to: String(edit.to).split(",").map((s: string) => s.trim()).filter(Boolean), subject: edit.subject, body: edit.body } });
    setEdit(null);
    reload();
  });
  const requestSend = (id: number) => run(async () => { await api(`/email-drafts/${id}/request-send`, { method: "POST" }); reload(); }, ar ? "أُرسل للموافقة" : "Sent for approval");
  if (!data) return <Loading />;
  if (!data.length) return <Card><Empty /></Card>;
  return (
    <div className="space-y-3">
      {toast}
      {data.map((d) => (
        <Card key={d.id} title={<span className="flex items-center gap-2">{d.subject} <StatusBadge value={d.status} /></span>}
          actions={canManage && ["draft", "rejected"].includes(d.status) && (
            <>
              <Button size="sm" variant="outline" onClick={() => setEdit({ ...d, to: (d.to || []).join(", ") })}>{ar ? "تعديل" : "Edit"}</Button>
              <Button size="sm" onClick={() => requestSend(d.id)} disabled={busy}>{ar ? "طلب موافقة الإرسال" : "Request send approval"}</Button>
            </>
          )}>
          {edit?.id === d.id ? (
            <div className="space-y-2">
              <Field label={ar ? "إلى" : "To"}><Input value={edit.to} onChange={(e) => setEdit({ ...edit, to: e.target.value })} dir="ltr" /></Field>
              <Field label={ar ? "الموضوع" : "Subject"}><Input value={edit.subject} onChange={(e) => setEdit({ ...edit, subject: e.target.value })} /></Field>
              <Field label={ar ? "النص" : "Body"}><Textarea value={edit.body} onChange={(e) => setEdit({ ...edit, body: e.target.value })} className="min-h-48" /></Field>
              <div className="flex gap-2"><Button onClick={save} disabled={busy}>{t("save")}</Button><Button variant="ghost" onClick={() => setEdit(null)}>{t("cancel")}</Button></div>
            </div>
          ) : (
            <>
              <div className="mb-2 text-xs text-muted" dir="ltr">To: {(d.to || []).join(", ")} {d.purpose && `· ${d.purpose}`}</div>
              <div className="whitespace-pre-wrap text-sm">{d.body}</div>
            </>
          )}
        </Card>
      ))}
    </div>
  );
}
