"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useState } from "react";
import { FileDown, Plus, Trash2 } from "lucide-react";
import { api, fileUrl } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import { useI18n } from "@/lib/i18n";
import { fmtNum } from "@/lib/format";
import { Badge, Button, Card, Empty, Field, Input, Markdown, Modal, PageHeader, Select, Table, Tabs, Textarea, useAction } from "@/components/ui";

export default function CompanyProfilePage() {
  const { t, lang } = useI18n();
  const { isCeo, canManage } = useAuth();
  const [tab, setTab] = useState("sections");
  const { data: sections, reload } = useApi<any[]>("/profile/sections");
  const { data: refs, reload: reloadRefs } = useApi<any[]>("/profile/reference-projects");
  const [edit, setEdit] = useState<any>(null);
  const [addRef, setAddRef] = useState(false);
  const [fmt, setFmt] = useState("pptx");
  const [glang, setGlang] = useState(lang);
  const { run, toast, busy } = useAction();
  const ar = lang === "ar";
  const generate = () => run(async () => {
    const d = await api(`/profile/generate?fmt=${fmt}&lang=${glang}`, { method: "POST" });
    window.open(fileUrl(`/documents/${d.id}/download`), "_blank");
  }, ar ? "تم إنشاء ملف الشركة" : "Company profile generated");
  const saveSection = () => run(async () => { await api("/profile/sections", { body: edit }); setEdit(null); reload(); });
  const delRef = (id: number) => run(async () => { await api(`/profile/reference-projects/${id}`, { method: "DELETE" }); reloadRefs(); });
  return (
    <div className="space-y-4">
      {toast}
      <PageHeader
        title={t("profile")}
        subtitle={ar ? "ملف الشركة يُبنى فقط من بيانات تعتمدها أنت. لا يضيف الموظفون مشاريع أو مؤهلات غير موثقة." : "The profile is built only from data you approve. Agents never add unverified projects or qualifications."}
        actions={canManage && (
          <>
            <Select value={glang} onChange={(e) => setGlang(e.target.value as any)} options={[["ar", "العربية"], ["en", "English"]]} className="w-28" />
            <Select value={fmt} onChange={(e) => setFmt(e.target.value)} options={["pptx", "pdf", "docx"]} className="w-24" />
            <Button onClick={generate} disabled={busy}><FileDown className="size-4" />{t("generate")}</Button>
          </>
        )}
      />
      <Tabs value={tab} onChange={setTab} tabs={[["sections", ar ? "الأقسام" : "Sections"], ["refs", ar ? "المشاريع المرجعية" : "Reference projects"]]} />
      {tab === "sections" && (
        <div className="space-y-3">
          {isCeo && <Button variant="outline" onClick={() => setEdit({ key: "", title_en: "", title_ar: "", body_en: "", body_ar: "", sort_order: 50 })}><Plus className="size-4" />{ar ? "قسم جديد" : "New section"}</Button>}
          {!sections?.length ? <Card><Empty text={ar ? "أضف أقسام ملف الشركة (من نحن، الخدمات، الرؤية…). يمكن للموظف المختص اقتراح تحديثات تنتظر موافقتك." : "Add company profile sections (about, services, vision…). The Company Profile Engineer can propose updates that await your approval."} /></Card> :
            sections.map((s) => (
              <Card key={s.id} title={<span className="flex items-center gap-2">{ar ? s.title_ar || s.title_en : s.title_en} <Badge>v{s.version}</Badge>{s.verified ? <Badge color="green">{ar ? "معتمد" : "verified"}</Badge> : <Badge color="amber">{ar ? "غير معتمد" : "unverified"}</Badge>}</span>}
                actions={isCeo && <Button size="sm" variant="outline" onClick={() => setEdit({ key: s.key, title_en: s.title_en, title_ar: s.title_ar || "", body_en: s.body_en, body_ar: s.body_ar, sort_order: s.sort_order })}>{ar ? "تعديل" : "Edit"}</Button>}>
                <div className="grid gap-4 md:grid-cols-2">
                  <div dir="ltr"><Markdown text={s.body_en} /></div>
                  <div dir="rtl"><Markdown text={s.body_ar} /></div>
                </div>
              </Card>
            ))}
        </div>
      )}
      {tab === "refs" && (
        <Card pad={false} actions={isCeo && <Button size="sm" variant="outline" onClick={() => setAddRef(true)}><Plus className="size-3.5" />{t("add")}</Button>} title={ar ? "المشاريع المرجعية المعتمدة" : "Verified reference projects"}>
          <Table rows={refs} cols={[
            { key: "name", label: ar ? "المشروع" : "Project" },
            { key: "client_name", label: ar ? "العميل" : "Client" },
            { key: "location", label: ar ? "الموقع" : "Location" },
            { key: "sector", label: ar ? "القطاع" : "Sector" },
            { key: "services", label: ar ? "الخدمات" : "Services", render: (r) => (r.services || []).join(", ") },
            { key: "year_completed", label: ar ? "السنة" : "Year" },
            { key: "value", label: ar ? "القيمة" : "Value", render: (r) => (r.value ? `${fmtNum(r.value)} ${r.currency || ""}` : "—") },
            { key: "x", label: "", render: (r) => isCeo && <button onClick={() => delRef(r.id)} className="text-muted hover:text-danger"><Trash2 className="size-4" /></button> },
          ]} />
        </Card>
      )}
      <Modal open={!!edit} onClose={() => setEdit(null)} wide title={ar ? "قسم ملف الشركة" : "Profile section"}>
        {edit && (
          <div className="space-y-3">
            <div className="grid grid-cols-3 gap-3">
              <Field label={ar ? "المفتاح" : "Key"}><Input value={edit.key} onChange={(e) => setEdit({ ...edit, key: e.target.value })} placeholder="about" dir="ltr" /></Field>
              <Field label="Title (EN)"><Input value={edit.title_en} onChange={(e) => setEdit({ ...edit, title_en: e.target.value })} dir="ltr" /></Field>
              <Field label="العنوان (AR)"><Input value={edit.title_ar} onChange={(e) => setEdit({ ...edit, title_ar: e.target.value })} dir="rtl" /></Field>
            </div>
            <div className="grid gap-3 md:grid-cols-2">
              <Field label="Body (EN)"><Textarea value={edit.body_en} onChange={(e) => setEdit({ ...edit, body_en: e.target.value })} className="min-h-48" dir="ltr" /></Field>
              <Field label="النص (AR)"><Textarea value={edit.body_ar} onChange={(e) => setEdit({ ...edit, body_ar: e.target.value })} className="min-h-48" dir="rtl" /></Field>
            </div>
            <Button onClick={saveSection} disabled={busy || !edit.key || !edit.title_en}>{t("save")}</Button>
          </div>
        )}
      </Modal>
      <NewRef open={addRef} onClose={() => { setAddRef(false); reloadRefs(); }} />
    </div>
  );
}

function NewRef({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { t, lang } = useI18n();
  const ar = lang === "ar";
  const [f, setF] = useState<any>({ name: "", client_name: "", location: "", sector: "", services: "", year_completed: "", value: "", currency: "AED", description_en: "", description_ar: "" });
  const { run, toast, busy } = useAction();
  const set = (k: string) => (ev: any) => setF({ ...f, [k]: ev.target.value });
  const submit = () => run(async () => {
    await api("/profile/reference-projects", { body: { ...f, services: f.services.split(",").map((s: string) => s.trim()).filter(Boolean), year_completed: f.year_completed ? Number(f.year_completed) : null, value: f.value ? Number(f.value) : null } });
    onClose();
  });
  return (
    <Modal open={open} onClose={onClose} title={ar ? "مشروع مرجعي (موثق)" : "Reference project (verified)"}>
      {toast}
      <div className="space-y-3">
        <Field label={ar ? "اسم المشروع" : "Project name"}><Input value={f.name} onChange={set("name")} /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label={ar ? "العميل" : "Client"}><Input value={f.client_name} onChange={set("client_name")} /></Field>
          <Field label={ar ? "الموقع" : "Location"}><Input value={f.location} onChange={set("location")} /></Field>
          <Field label={ar ? "القطاع" : "Sector"}><Input value={f.sector} onChange={set("sector")} /></Field>
          <Field label={ar ? "سنة الإنجاز" : "Year completed"}><Input type="number" value={f.year_completed} onChange={set("year_completed")} /></Field>
          <Field label={ar ? "القيمة" : "Value"}><Input type="number" value={f.value} onChange={set("value")} /></Field>
          <Field label={ar ? "الخدمات (مفصولة بفواصل)" : "Services (comma separated)"}><Input value={f.services} onChange={set("services")} /></Field>
        </div>
        <Field label="Description (EN)"><Textarea value={f.description_en} onChange={set("description_en")} className="min-h-16" dir="ltr" /></Field>
        <Field label="الوصف (AR)"><Textarea value={f.description_ar} onChange={set("description_ar")} className="min-h-16" dir="rtl" /></Field>
        <Button onClick={submit} disabled={busy || !f.name}>{t("save")}</Button>
      </div>
    </Modal>
  );
}
