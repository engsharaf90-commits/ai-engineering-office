"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Archive, Boxes, Download, Eye, Ruler, Share2, Trash2, Upload } from "lucide-react";
import { api, fileUrl } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import { useI18n } from "@/lib/i18n";
import { fmtDate } from "@/lib/format";
import { Badge, Button, Card, DataView, Field, Input, Loading, Modal, PageHeader, Select, StatusBadge, Table, useAction } from "@/components/ui";

const CATS = ["deliverable", "drawing", "report", "specification", "boq", "calculation", "proposal", "tender", "marketing", "contract", "correspondence", "upload", "other"];
const CONF = ["public", "internal", "confidential", "restricted"];

export default function DocumentsPage() {
  const { t, lang } = useI18n();
  const { canManage } = useAuth();
  const sp = useSearchParams();
  const router = useRouter();
  const [cat, setCat] = useState("");
  const [openId, setOpenId] = useState<number | null>(null);
  const [uploading, setUploading] = useState(false);
  useEffect(() => {
    if (sp.get("id")) setOpenId(Number(sp.get("id")));
  }, [sp]);
  const { data, reload } = useApi<any[]>(`/documents${cat ? `?category=${cat}` : ""}`);
  const ar = lang === "ar";
  return (
    <div className="space-y-4">
      <PageHeader
        title={t("documents")}
        subtitle={ar ? "كل مستند له إصدارات محفوظة. الحذف النهائي والمشاركة الخارجية تتطلب موافقتك." : "Every document keeps its version history. Permanent deletion and external sharing require your approval."}
        actions={
          <>
            <Select value={cat} onChange={(e) => setCat(e.target.value)} options={[["", t("all")], ...CATS]} className="w-44" />
            {canManage && <Button onClick={() => setUploading(true)}><Upload className="size-4" />{t("upload")}</Button>}
          </>
        }
      />
      <Card pad={false}>
        <Table
          rows={data}
          onRow={(r) => setOpenId(r.id)}
          cols={[
            { key: "title", label: t("title") },
            { key: "category", label: ar ? "الفئة" : "Category", render: (r) => <Badge>{r.category}</Badge> },
            { key: "confidentiality", label: ar ? "السرية" : "Confidentiality", render: (r) => <Badge color={r.confidentiality === "restricted" ? "red" : r.confidentiality === "confidential" ? "amber" : "gray"}>{r.confidentiality}</Badge> },
            { key: "status", label: t("status"), render: (r) => <StatusBadge value={r.status} /> },
            { key: "rev", label: ar ? "المراجعة" : "Rev", render: (r) => `${r.revision} · v${r.current_version}` },
            { key: "file", label: ar ? "الملف" : "File", render: (r) => <span className="text-xs text-muted">{r.latest?.filename}</span> },
            { key: "updated_at", label: ar ? "آخر تعديل" : "Updated", render: (r) => fmtDate(r.updated_at, lang, true) },
          ]}
        />
      </Card>
      <DocDetail id={openId} onClose={() => { setOpenId(null); if (sp.get("id")) router.replace("/documents"); reload(); }} />
      <UploadModal open={uploading} onClose={() => { setUploading(false); reload(); }} />
    </div>
  );
}

function DocDetail({ id, onClose }: { id: number | null; onClose: () => void }) {
  const { t, lang } = useI18n();
  const { canManage } = useAuth();
  const { data: d, reload } = useApi<any>(id ? `/documents/${id}` : null);
  const [preview, setPreview] = useState<any>(null);
  const [shareTo, setShareTo] = useState("");
  const file = useRef<HTMLInputElement>(null);
  const { run, toast, busy } = useAction();
  const ar = lang === "ar";
  const [cad, setCad] = useState<any>(null);
  const [otherId, setOtherId] = useState("");
  const lastFile: string = (d?.versions?.[d.versions.length - 1]?.filename || "").toLowerCase();
  const cadKind = /\.(dxf|dwg)$/.test(lastFile) ? "cad" : lastFile.endsWith(".ifc") ? "ifc" : null;
  const analyze = () => run(async () => setCad({ _id: id, title: ar ? "تحليل الملف" : "File analysis", data: await api(`/documents/${id}/cad-analysis`, { method: "POST" }) }));
  const clash = () => run(async () => setCad({ _id: id, title: ar ? "فحص التعارضات" : "Clash check", data: await api(`/documents/${id}/clash-check${otherId ? `?other_id=${Number(otherId)}` : ""}`, { method: "POST" }) }));
  const loadPreview = () => run(async () => setPreview({ ...(await api<any>(`/documents/${id}/preview`)), _id: id }));
  const newVersion = (f: File) => run(async () => {
    const form = new FormData();
    form.append("file", f);
    await api(`/documents/${id}/versions`, { form });
    reload();
  }, ar ? "تم رفع إصدار جديد" : "New version uploaded");
  const archive = () => run(async () => { await api(`/documents/${id}`, { method: "DELETE" }); onClose(); });
  const permDelete = () => run(async () => { await api(`/documents/${id}?permanent=true`, { method: "DELETE" }); }, ar ? "أُرسل طلب الحذف النهائي لمركز الموافقات" : "Permanent deletion sent to the Approval Center");
  const share = () => run(async () => { await api(`/documents/${id}/share`, { body: { email: shareTo } }); setShareTo(""); }, ar ? "أُرسل طلب المشاركة للموافقة" : "Share request sent for approval");
  return (
    <Modal open={!!id} onClose={onClose} wide title={d ? d.title : "…"}>
      {toast}
      {!d ? <Loading /> : (
        <div className="space-y-4 text-sm">
          <div className="flex flex-wrap gap-2">
            <Badge>{d.category}</Badge><Badge color="amber">{d.confidentiality}</Badge><StatusBadge value={d.status} />
            {d.discipline && <Badge color="blue">{d.discipline}</Badge>}
            {(d.tags || []).map((x: string) => <Badge key={x}>{x}</Badge>)}
          </div>
          <Card title={ar ? "الإصدارات" : "Versions"} pad={false}>
            <Table rows={[...(d.versions || [])].reverse()} cols={[
              { key: "version", label: "v" },
              { key: "filename", label: ar ? "الملف" : "File" },
              { key: "size_bytes", label: ar ? "الحجم" : "Size", render: (v) => (v.size_bytes ? `${Math.round(v.size_bytes / 1024)} KB` : "—") },
              { key: "created_by", label: ar ? "بواسطة" : "By" },
              { key: "created_at", label: ar ? "التاريخ" : "Date", render: (v) => fmtDate(v.created_at, lang, true) },
              { key: "dl", label: "", render: (v) => <a className="text-primary" href={fileUrl(`/documents/${d.id}/download?version=${v.version}`)}><Download className="size-4" /></a> },
            ]} />
          </Card>
          <div className="flex flex-wrap gap-2">
            <a href={fileUrl(`/documents/${d.id}/download`)}><Button variant="outline"><Download className="size-4" />{t("download")}</Button></a>
            <Button variant="outline" onClick={loadPreview} disabled={busy}><Eye className="size-4" />{t("preview")}</Button>
            {cadKind && <Button variant="outline" onClick={analyze} disabled={busy}><Ruler className="size-4" />{ar ? "تحليل الرسم/النموذج" : "Analyse drawing/model"}</Button>}
            {canManage && (
              <>
                <input ref={file} type="file" className="hidden" onChange={(e) => e.target.files?.[0] && newVersion(e.target.files[0])} />
                <Button variant="outline" onClick={() => file.current?.click()} disabled={busy}><Upload className="size-4" />{ar ? "إصدار جديد" : "New version"}</Button>
                <Button variant="outline" onClick={archive} disabled={busy}><Archive className="size-4" />{ar ? "أرشفة" : "Archive"}</Button>
                <Button variant="danger" onClick={permDelete} disabled={busy}><Trash2 className="size-4" />{ar ? "طلب حذف نهائي" : "Request permanent delete"}</Button>
              </>
            )}
          </div>
          {canManage && (
            <div className="flex items-end gap-2">
              <Field label={ar ? "مشاركة خارجية (تتطلب موافقتك)" : "External share (requires your approval)"}><Input type="email" value={shareTo} onChange={(e) => setShareTo(e.target.value)} dir="ltr" placeholder="name@example.com" /></Field>
              <Button variant="outline" onClick={share} disabled={!shareTo || busy}><Share2 className="size-4" />{ar ? "طلب" : "Request"}</Button>
            </div>
          )}
          {cadKind === "ifc" && (
            <div className="flex items-end gap-2">
              <Field label={ar ? "فحص التعارضات — رقم نموذج IFC آخر (اختياري، مثلاً الكهروميكانيكال)" : "Clash check — another IFC model id (optional, e.g. MEP)"}><Input value={otherId} onChange={(e) => setOtherId(e.target.value.replace(/\D/g, ""))} dir="ltr" placeholder="12" /></Field>
              <Button variant="outline" onClick={clash} disabled={busy}><Boxes className="size-4" />{ar ? "افحص" : "Check"}</Button>
            </div>
          )}
          {cad?._id === id && (
            <Card title={cad.title}>
              <p className="mb-2 text-xs text-muted">{ar ? "الأرقام مقروءة من الملف نفسه فقط. أي رسم أو نتيجة تحتاج مراجعة مهندس قبل الاعتماد." : "Figures are read from the file only. Results need an engineer's review before use."}</p>
              <DataView value={cad.data} />
            </Card>
          )}
          {preview?._id === id && <pre className="max-h-96 overflow-auto whitespace-pre-wrap rounded-lg border border-line bg-panel-2 p-3 text-xs">{preview.text || (ar ? "لا يمكن عرض هذا النوع من الملفات" : "No text preview for this file type")}</pre>}
        </div>
      )}
    </Modal>
  );
}

function UploadModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { t, lang } = useI18n();
  const ar = lang === "ar";
  const [f, setF] = useState<any>({ title: "", category: "upload", confidentiality: "internal", discipline: "", add_to_knowledge: false, kb_category: "project" });
  const [file, setFile] = useState<File | null>(null);
  const { data: cats } = useApi<string[]>(open ? "/knowledge/categories" : null);
  const { run, toast, busy } = useAction();
  const submit = () => run(async () => {
    const form = new FormData();
    form.append("file", file!);
    Object.entries(f).forEach(([k, v]) => v !== "" && form.append(k, String(v)));
    await api("/documents", { form });
    setFile(null);
    onClose();
  });
  return (
    <Modal open={open} onClose={onClose} title={t("upload")}>
      {toast}
      <div className="space-y-3">
        <input type="file" onChange={(e) => setFile(e.target.files?.[0] || null)} className="block w-full text-sm" accept=".pdf,.docx,.xlsx,.pptx,.txt,.md,.csv,.dwg,.dxf,.ifc,.png,.jpg,.jpeg,.zip" />
        <Field label={t("title")}><Input value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label={ar ? "الفئة" : "Category"}><Select value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })} options={CATS} /></Field>
          <Field label={ar ? "السرية" : "Confidentiality"}><Select value={f.confidentiality} onChange={(e) => setF({ ...f, confidentiality: e.target.value })} options={CONF} /></Field>
        </div>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.add_to_knowledge} onChange={(e) => setF({ ...f, add_to_knowledge: e.target.checked })} />{ar ? "أضف أيضاً إلى قاعدة المعرفة" : "Also add to the Knowledge Base"}</label>
        {f.add_to_knowledge && <Field label={ar ? "فئة المعرفة" : "KB category"}><Select value={f.kb_category} onChange={(e) => setF({ ...f, kb_category: e.target.value })} options={cats || ["project"]} /></Field>}
        <Button onClick={submit} disabled={busy || !file}><Upload className="size-4" />{t("upload")}</Button>
      </div>
    </Modal>
  );
}
