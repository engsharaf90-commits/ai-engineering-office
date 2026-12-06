"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useState } from "react";
import { Copy, KeyRound, MonitorSmartphone, ShieldCheck, ShieldOff } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import { useI18n } from "@/lib/i18n";
import { fmtRel } from "@/lib/format";
import { Badge, Button, Card, Table, useAction } from "@/components/ui";

const ACTION_AR: Record<string, string> = {
  info: "معلومات", list_layers: "الطبقات", query_entities: "العناصر", areas: "المساحات", export_pdf: "تصدير PDF",
  export_dxf: "تصدير DXF", open_document: "فتح رسم", draw: "رسم على نسخة", query_elements: "العناصر",
  room_schedule: "جدول الغرف", quantities: "الكميات", warnings: "التحذيرات", export_ifc: "تصدير IFC",
  create_levels: "إنشاء مستويات", create_sheets: "إنشاء لوحات", set_parameters: "تعديل بارامترات", run_script: "تشغيل سكربت",
};
const STATUS_AR: Record<string, string> = {
  pending: "في الانتظار", awaiting_approval: "بانتظار موافقتك", running: "جاري التنفيذ", done: "تم", failed: "فشل",
  rejected: "مرفوض", expired: "انتهت مهلته",
};
const STATUS_TONE: Record<string, any> = { done: "green", failed: "red", rejected: "red", expired: "gray", running: "purple", awaiting_approval: "gold", pending: "blue" };

/** Desktop bridge card: AutoCAD / Revit on the CEO's PC. */
export function DesktopBridgeCard() {
  const { lang } = useI18n();
  const { isCeo } = useAuth();
  const { data: s, reload } = useApi<any>("/bridge/status");
  const [token, setToken] = useState<string | null>(null);
  const { run, toast, busy } = useAction();
  const ar = lang === "ar";
  if (!s) return null;
  const app = (k: "autocad" | "revit", label: string) => {
    const a = s.apps?.[k] || {};
    const on = s.online && a.available;
    return (
      <div className="flex items-center justify-between rounded-lg border border-line px-3 py-2 text-sm">
        <span className="font-medium">{label}{a.version ? <span className="ms-1 text-xs text-muted" dir="ltr">({a.version})</span> : null}</span>
        <Badge color={on ? "green" : "gray"}>{on ? (ar ? "متصل" : "Connected") : (ar ? "غير متصل" : "Offline")}</Badge>
      </div>
    );
  };
  const newKey = () => run(async () => { const r = await api<any>("/bridge/token", { method: "POST" }); setToken(r.token); reload(); });
  const revoke = () => run(async () => { await api("/bridge/token", { method: "DELETE" }); setToken(null); reload(); }, ar ? "تم إلغاء المفتاح" : "Key revoked");
  const toggle = () => run(async () => { await api("/bridge/settings", { method: "PUT", body: { allow_modifications: !s.allow_modifications } }); reload(); }, ar ? "تم الحفظ" : "Saved");
  return (
    <Card
      title={<span className="flex items-center gap-2"><MonitorSmartphone className="size-4" />{ar ? "الجسر مع AutoCAD و Revit على جهازك" : "Desktop bridge — AutoCAD & Revit on your PC"}</span>}
      actions={<Badge color={s.online ? "green" : s.configured ? "amber" : "gray"}>{s.online ? (ar ? "الجسر شغال" : "Bridge online") : s.configured ? (ar ? "الجسر مقفول" : "Bridge offline") : (ar ? "غير مُعد" : "Not set up")}</Badge>}
    >
      {toast}
      <div className="space-y-3">
        <p className="text-sm text-muted">
          {ar
            ? "برنامج صغير على جهازك يخلي الفريق يقرأ من AutoCAD و Revit المفتوحين عندك ويصدّر منهم PDF و DXF و IFC. الملف الأصلي لا يُحفظ عليه أبداً، وأي تعديل يتم على نسخة وبعد موافقتك. طريقة التركيب في ملف bridge/README.md."
            : "A small program on your PC lets the team read from the AutoCAD and Revit you have open and export PDF, DXF and IFC. Originals are never saved over; changes happen on a copy and only after your approval. Setup: bridge/README.md."}
        </p>
        <div className="grid gap-2 sm:grid-cols-2">{app("autocad", "AutoCAD")}{app("revit", "Revit 2025")}</div>
        {s.last_seen && <div className="text-xs text-muted">{ar ? "آخر اتصال" : "Last seen"}: {fmtRel(s.last_seen, lang)}</div>}
        <div className="flex items-center justify-between gap-2 rounded-lg border border-line px-3 py-2 text-sm">
          <span className="flex items-center gap-2">
            {s.allow_modifications ? <ShieldCheck className="size-4 text-warning" /> : <ShieldOff className="size-4 text-success" />}
            {s.allow_modifications
              ? (ar ? "التعديل مسموح — على نسخة فقط، وكل تعديل يحتاج موافقتك" : "Changes allowed — on copies only, each needs your approval")
              : (ar ? "التعديل مقفول — قراءة وتصدير فقط" : "Changes off — read and export only")}
          </span>
          {isCeo && <Button size="sm" variant="outline" onClick={toggle} disabled={busy}>{s.allow_modifications ? (ar ? "اقفل التعديل" : "Turn off") : (ar ? "اسمح بالتعديل" : "Allow changes")}</Button>}
        </div>
        {isCeo && (
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="outline" onClick={newKey} disabled={busy}><KeyRound className="size-4" />{s.configured ? (ar ? "مفتاح جديد" : "New key") : (ar ? "إنشاء مفتاح" : "Create bridge key")}</Button>
            {s.configured && <Button size="sm" variant="danger" onClick={revoke} disabled={busy}>{ar ? "إلغاء المفتاح" : "Revoke key"}</Button>}
          </div>
        )}
        {token && (
          <div className="space-y-1 rounded-lg border border-warning/40 bg-warning/10 p-3 text-xs">
            <div>{ar ? "انسخ المفتاح ده دلوقتي والصقه في ملف office_bridge.ini — مش هيظهر تاني:" : "Copy this key into office_bridge.ini now — it will not be shown again:"}</div>
            <div className="flex items-center gap-2">
              <code className="flex-1 break-all rounded bg-panel-2 px-2 py-1" dir="ltr">{token}</code>
              <Button size="sm" variant="outline" onClick={() => navigator.clipboard?.writeText(token)}><Copy className="size-4" /></Button>
            </div>
          </div>
        )}
        {s.recent?.length > 0 && (
          <Table rows={s.recent.slice(0, 8)} cols={[
            { key: "id", label: "#" },
            { key: "app", label: ar ? "البرنامج" : "App", render: (c: any) => (c.app === "autocad" ? "AutoCAD" : "Revit") },
            { key: "action", label: ar ? "الأمر" : "Action", render: (c: any) => (ar ? ACTION_AR[c.action] || c.action : c.action.replaceAll("_", " ")) },
            { key: "status", label: ar ? "الحالة" : "Status", render: (c: any) => <Badge color={STATUS_TONE[c.status] || "gray"}>{ar ? STATUS_AR[c.status] || c.status : c.status.replaceAll("_", " ")}</Badge> },
            { key: "created_at", label: ar ? "الوقت" : "When", render: (c: any) => fmtRel(c.created_at, lang) },
          ]} />
        )}
      </div>
    </Card>
  );
}
