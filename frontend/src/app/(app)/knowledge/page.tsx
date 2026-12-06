"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Plus, Search, Upload } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import { useI18n } from "@/lib/i18n";
import { cn, fmtDate } from "@/lib/format";
import { Badge, Button, Card, Empty, Field, Input, Loading, Markdown, Modal, PageHeader, Select, Textarea, useAction } from "@/components/ui";

export default function KnowledgePage() {
  const { t, lang } = useI18n();
  const { canManage } = useAuth();
  const sp = useSearchParams();
  const [cat, setCat] = useState("");
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<any[] | null>(null);
  const [sel, setSel] = useState<number | null>(null);
  const [editing, setEditing] = useState<any>(null);
  const [uploading, setUploading] = useState(false);
  const { data: cats } = useApi<string[]>("/knowledge/categories");
  const { data: docs, reload } = useApi<any[]>(`/knowledge${cat ? `?category=${cat}` : ""}`);
  useEffect(() => {
    if (sp.get("id")) setSel(Number(sp.get("id")));
  }, [sp]);
  const ar = lang === "ar";
  const search = async () => setHits(q.trim() ? await api(`/knowledge/search?q=${encodeURIComponent(q)}${cat ? `&category=${cat}` : ""}`) : null);
  return (
    <div className="space-y-4">
      <PageHeader
        title={t("knowledge")}
        subtitle={ar ? "مصدر الحقيقة للموظفين: يستشهدون منه بأرقام المراجع، ويرون فقط ما تسمح به صلاحياتهم." : "The agents' source of truth: they cite it by reference and only see what their permissions allow."}
        actions={canManage && (
          <>
            <Button variant="outline" onClick={() => setUploading(true)}><Upload className="size-4" />{t("upload")}</Button>
            <Button onClick={() => setEditing({ title: "", content: "", category: cat || "sops", confidentiality: "internal", language: lang })}><Plus className="size-4" />{t("add")}</Button>
          </>
        )}
      />
      <div className="flex flex-wrap gap-2">
        <div className="relative min-w-64 flex-1">
          <Search className="pointer-events-none absolute start-2.5 top-2.5 size-4 text-muted" />
          <Input value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && search()} placeholder={ar ? "ابحث في قاعدة المعرفة…" : "Search the knowledge base…"} className="ps-8" />
        </div>
        <Select value={cat} onChange={(e) => setCat(e.target.value)} options={[["", t("all")], ...(cats || [])]} className="w-48" />
        <Button variant="outline" onClick={search}>{ar ? "بحث" : "Search"}</Button>
      </div>
      {hits && (
        <Card title={ar ? `نتائج البحث (${hits.length})` : `Search results (${hits.length})`} actions={<button className="text-xs text-primary" onClick={() => setHits(null)}>{t("close")}</button>}>
          {hits.length ? hits.map((h, i) => (
            <button key={i} onClick={() => setSel(h.kb_id)} className="block w-full border-b border-line/60 py-2 text-start last:border-0 hover:bg-panel-2">
              <div className="flex items-center gap-2 text-sm font-medium"><code className="text-xs text-primary">{h.citation}</code><Badge>{h.category}</Badge><span className="text-xs text-muted">score {h.score}</span></div>
              <div className="line-clamp-2 text-xs text-muted">{h.excerpt}</div>
            </button>
          )) : <Empty />}
        </Card>
      )}
      <div className="grid gap-4 xl:grid-cols-[24rem_1fr]">
        <Card pad={false}>
          {!docs ? <Loading /> : docs.length ? (
            <ul className="max-h-[calc(100vh-18rem)] divide-y divide-line overflow-y-auto">
              {docs.map((d) => (
                <li key={d.id}>
                  <button onClick={() => setSel(d.id)} className={cn("w-full px-3 py-2.5 text-start", sel === d.id ? "bg-primary/10" : "hover:bg-panel-2")}>
                    <div className="truncate text-sm font-medium">{d.title}</div>
                    <div className="mt-1 flex flex-wrap gap-1"><Badge>{d.category}</Badge><Badge color="blue">v{d.version}</Badge><Badge color="amber">{d.confidentiality}</Badge></div>
                  </button>
                </li>
              ))}
            </ul>
          ) : <Empty />}
        </Card>
        {sel ? <KbView id={sel} onEdit={(k) => setEditing({ ...k, _id: k.id })} /> : <Card><Empty /></Card>}
      </div>
      <Modal open={!!editing} onClose={() => setEditing(null)} wide title={editing?._id ? (ar ? "إصدار جديد" : "New version") : (ar ? "مستند معرفة جديد" : "New knowledge document")}>
        {editing && <KbForm value={editing} cats={cats || []} onDone={() => { setEditing(null); reload(); }} />}
      </Modal>
      <UploadKb open={uploading} cats={cats || []} onClose={() => { setUploading(false); reload(); }} />
    </div>
  );
}

function KbView({ id, onEdit }: { id: number; onEdit: (k: any) => void }) {
  const { lang } = useI18n();
  const { canManage } = useAuth();
  const { data: k } = useApi<any>(`/knowledge/${id}`);
  const ar = lang === "ar";
  if (!k) return <Card><Loading /></Card>;
  return (
    <Card title={<span className="flex items-center gap-2">{k.title}<Badge color="blue">v{k.version}</Badge>{k.status === "superseded" && <Badge color="amber">{ar ? "قديم" : "superseded"}</Badge>}</span>}
      actions={canManage && k.status !== "superseded" && <Button size="sm" variant="outline" onClick={() => onEdit(k)}>{ar ? "إصدار جديد" : "New version"}</Button>}>
      <div className="mb-2 flex flex-wrap gap-2 text-xs text-muted">
        <span>{ar ? "الاستشهاد" : "Citation"}: <code>[KB-{k.id}: {k.title} v{k.version}]</code></span>
        <span>{ar ? "المصدر" : "Source"}: {k.source}</span>
        <span>{fmtDate(k.updated_at, lang, true)}</span>
        {k.history?.length > 0 && <span>{ar ? "إصدارات سابقة" : "Previous versions"}: {k.history.map((h: any) => `v${h.version}`).join(", ")}</span>}
      </div>
      <div className="max-h-[calc(100vh-20rem)] overflow-y-auto" dir="auto"><Markdown text={k.content} /></div>
    </Card>
  );
}

function KbForm({ value, cats, onDone }: { value: any; cats: string[]; onDone: () => void }) {
  const { t, lang } = useI18n();
  const [f, setF] = useState<any>(value);
  const { run, toast, busy } = useAction();
  const ar = lang === "ar";
  const submit = () => run(async () => {
    const body = { title: f.title, content: f.content, category: f.category, confidentiality: f.confidentiality, language: f.language || "en", tags: f.tags || [], project_id: f.project_id || null };
    await api(f._id ? `/knowledge/${f._id}` : "/knowledge", { method: f._id ? "PUT" : "POST", body });
    onDone();
  });
  return (
    <div className="space-y-3">
      {toast}
      <Field label={t("title")}><Input value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></Field>
      <div className="grid grid-cols-3 gap-3">
        <Field label={ar ? "الفئة" : "Category"}><Select value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })} options={cats} /></Field>
        <Field label={ar ? "السرية" : "Confidentiality"}><Select value={f.confidentiality} onChange={(e) => setF({ ...f, confidentiality: e.target.value })} options={["public", "internal", "confidential", "restricted"]} /></Field>
        <Field label={t("language")}><Select value={f.language || "en"} onChange={(e) => setF({ ...f, language: e.target.value })} options={["ar", "en"]} /></Field>
      </div>
      <Field label={ar ? "المحتوى (Markdown)" : "Content (Markdown)"}><Textarea value={f.content} onChange={(e) => setF({ ...f, content: e.target.value })} className="min-h-72 font-mono text-xs" dir="auto" /></Field>
      <Button onClick={submit} disabled={busy || !f.title || !f.content}>{t("save")}</Button>
    </div>
  );
}

function UploadKb({ open, cats, onClose }: { open: boolean; cats: string[]; onClose: () => void }) {
  const { t, lang } = useI18n();
  const [file, setFile] = useState<File | null>(null);
  const [cat, setCat] = useState("standards");
  const [conf, setConf] = useState("internal");
  const { run, toast, busy } = useAction();
  const ar = lang === "ar";
  const submit = () => run(async () => {
    const form = new FormData();
    form.append("file", file!);
    form.append("category", cat);
    form.append("confidentiality", conf);
    await api("/knowledge/upload", { form });
    onClose();
  });
  return (
    <Modal open={open} onClose={onClose} title={ar ? "رفع ملف لقاعدة المعرفة" : "Upload to knowledge base"}>
      {toast}
      <div className="space-y-3">
        <input type="file" accept=".pdf,.docx,.xlsx,.pptx,.txt,.md,.csv" onChange={(e) => setFile(e.target.files?.[0] || null)} className="block w-full text-sm" />
        <div className="grid grid-cols-2 gap-3">
          <Field label={ar ? "الفئة" : "Category"}><Select value={cat} onChange={(e) => setCat(e.target.value)} options={cats} /></Field>
          <Field label={ar ? "السرية" : "Confidentiality"}><Select value={conf} onChange={(e) => setConf(e.target.value)} options={["public", "internal", "confidential", "restricted"]} /></Field>
        </div>
        <Button onClick={submit} disabled={busy || !file}><Upload className="size-4" />{t("upload")}</Button>
      </div>
    </Modal>
  );
}
