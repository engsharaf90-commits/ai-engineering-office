"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import Link from "next/link";
import { useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Check, RotateCcw, ShieldAlert, X } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import { useEnum, useI18n } from "@/lib/i18n";
import { fmtDate } from "@/lib/format";
import { Badge, Button, Card, ErrorBox, Loading, Markdown, Modal, PageHeader, Select, StatusBadge, Table, Textarea, useAction } from "@/components/ui";

const GATES = ["external_email", "social_publishing", "tender_submission", "financial_commitment", "contractual_decision", "paid_ads", "client_deliverable", "safety_critical", "permanent_deletion", "external_sharing", "deliverable_signoff", "profile_update"];

export default function ApprovalsPage() {
  const { t, lang } = useI18n();
  const e = useEnum();
  const sp = useSearchParams();
  const router = useRouter();
  const [status, setStatus] = useState("pending");
  const [gate, setGate] = useState("");
  const [openId, setOpenId] = useState<number | null>(sp.get("id") ? Number(sp.get("id")) : null);
  useEffect(() => {
    if (sp.get("id")) setOpenId(Number(sp.get("id")));
  }, [sp]);
  const { data, reload } = useApi<any[]>(`/approvals?status=${status}${gate ? `&gate=${gate}` : ""}`);
  const ar = lang === "ar";
  return (
    <div>
      <PageHeader
        title={t("approvals")}
        subtitle={ar ? "لا يُرسل أي بريد ولا يُنشر أي محتوى ولا تُقدَّم أي مناقصة أو التزام مالي إلا بعد موافقتك." : "No email is sent, nothing is published, no tender or financial commitment goes out without your approval."}
        actions={
          <>
            <Select value={gate} onChange={(ev) => setGate(ev.target.value)} options={[["", t("all")], ...GATES.map((g) => [g, e(g)] as [string, string])]} className="w-52" />
            <Select value={status} onChange={(ev) => setStatus(ev.target.value)} options={["pending", "approved", "executed", "rejected", "revision_requested", "failed", "all"].map((s) => [s, s === "all" ? t("all") : e(s)] as [string, string])} className="w-44" />
          </>
        }
      />
      <Card pad={false}>
        <Table
          rows={data}
          onRow={(r) => setOpenId(r.id)}
          empty={ar ? "لا توجد موافقات" : "No approvals"}
          cols={[
            { key: "id", label: "#" },
            { key: "title", label: t("title") },
            { key: "gate", label: ar ? "نوع البوابة" : "Gate", render: (r) => <Badge color="gold">{e(r.gate_type)}</Badge> },
            { key: "requested_by", label: ar ? "طلبها" : "Requested by" },
            { key: "status", label: t("status"), render: (r) => <StatusBadge value={r.status} /> },
            { key: "created_at", label: ar ? "التاريخ" : "Date", render: (r) => fmtDate(r.created_at, lang, true) },
          ]}
        />
      </Card>
      <ApprovalDetail id={openId} onClose={() => { setOpenId(null); if (sp.get("id")) router.replace("/approvals"); reload(); }} />
    </div>
  );
}

function Params({ value }: { value: any }) {
  if (value === null || value === undefined) return <span className="text-muted">—</span>;
  if (typeof value !== "object") {
    const s = String(value);
    return s.length > 120 || s.includes("\n") ? <div className="rounded-lg bg-panel-2 p-2"><Markdown text={s} /></div> : <span>{s}</span>;
  }
  if (Array.isArray(value)) return <span>{value.map((v) => (typeof v === "object" ? JSON.stringify(v) : String(v))).join(", ") || "—"}</span>;
  return (
    <dl className="space-y-2">
      {Object.entries(value).map(([k, v]) => (
        <div key={k}>
          <dt className="text-xs font-medium text-muted">{k.replaceAll("_", " ")}</dt>
          <dd className="text-sm"><Params value={v} /></dd>
        </div>
      ))}
    </dl>
  );
}

function ApprovalDetail({ id, onClose }: { id: number | null; onClose: () => void }) {
  const { t, lang } = useI18n();
  const e = useEnum();
  const { isCeo } = useAuth();
  const { data: a, error, reload } = useApi<any>(id ? `/approvals/${id}` : null);
  const [note, setNote] = useState("");
  const { run, toast, busy } = useAction();
  const ar = lang === "ar";
  const decide = (decision: string) =>
    run(async () => {
      if (decision !== "approve" && !note.trim()) throw new Error(ar ? "اكتب ملاحظة توضح السبب" : "Please write a note explaining why");
      await api(`/approvals/${id}/decide`, { body: { decision, note: note || null } });
      setNote("");
      reload();
    }, ar ? "تم تسجيل القرار" : "Decision recorded");
  return (
    <Modal open={!!id} onClose={onClose} wide title={a ? a.title : "…"}>
      {toast}
      <ErrorBox error={error} />
      {!a ? (
        <Loading />
      ) : (
        <div className="space-y-4 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <Badge color="gold">{e(a.gate_type)}</Badge>
            <StatusBadge value={a.status} />
            <span className="text-xs text-muted">{ar ? "طلبها" : "Requested by"} {a.requested_by} · {fmtDate(a.created_at, lang, true)}</span>
          </div>
          {a.summary && <Card title={ar ? "الملخص" : "Summary"}><Markdown text={a.summary} /></Card>}
          {a.risk_notes && (
            <div className="flex gap-2 rounded-lg border border-warning/40 bg-warning/10 p-3 text-warning">
              <ShieldAlert className="size-4 shrink-0" />
              <div><b>{ar ? "ملاحظات المخاطر" : "Risk notes"}:</b> {a.risk_notes}</div>
            </div>
          )}
          <Card title={ar ? `الإجراء الذي سيُنفَّذ عند الموافقة: ${a.action?.action}` : `Action executed on approval: ${a.action?.action}`}>
            <Params value={a.action?.params} />
          </Card>
          {a.task && (
            <Card title={ar ? "المهمة المرتبطة" : "Related task"}>
              <Link href={`/tasks?code=${a.task.code}`} className="text-primary hover:underline">{a.task.code} · {a.task.title}</Link>
              {a.task.output && <div className="mt-2 max-h-80 overflow-y-auto rounded-lg bg-panel-2 p-3"><Markdown text={typeof a.task.output === "string" ? a.task.output : a.task.output.summary || JSON.stringify(a.task.output, null, 2)} /></div>}
            </Card>
          )}
          {a.decided_at && (
            <Card title={ar ? "القرار" : "Decision"}>
              <div>{fmtDate(a.decided_at, lang, true)} — {a.decision_note || "—"}</div>
              {a.execution_result && <pre className="mt-2 overflow-x-auto rounded bg-panel-2 p-2 text-xs" dir="ltr">{JSON.stringify(a.execution_result, null, 2)}</pre>}
            </Card>
          )}
          {a.status === "pending" && isCeo && (
            <div className="space-y-2 border-t border-line pt-3">
              <Textarea value={note} onChange={(ev) => setNote(ev.target.value)} placeholder={ar ? "ملاحظة (مطلوبة عند الرفض أو طلب التعديل)" : "Note (required to reject or request revision)"} className="min-h-16" />
              <div className="flex flex-wrap gap-2">
                <Button variant="success" onClick={() => decide("approve")} disabled={busy}><Check className="size-4" />{t("approve")}</Button>
                <Button variant="outline" onClick={() => decide("revise")} disabled={busy}><RotateCcw className="size-4" />{t("revise")}</Button>
                <Button variant="danger" onClick={() => decide("reject")} disabled={busy}><X className="size-4" />{t("reject")}</Button>
              </div>
            </div>
          )}
          {a.status === "pending" && !isCeo && <p className="text-xs text-muted">{ar ? "الرئيس التنفيذي فقط يمكنه اتخاذ القرار." : "Only the CEO can decide."}</p>}
        </div>
      )}
    </Modal>
  );
}
