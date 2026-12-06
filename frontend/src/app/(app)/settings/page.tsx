"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useEffect, useState } from "react";
import { CheckCircle2, Cpu, XCircle } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import { useI18n } from "@/lib/i18n";
import { fmtDate } from "@/lib/format";
import { Badge, Button, Card, Field, Input, Loading, Modal, PageHeader, Select, StatusBadge, Table, Tabs, useAction } from "@/components/ui";

export default function SettingsPage() {
  const { t, lang } = useI18n();
  const { user } = useAuth();
  const [tab, setTab] = useState("system");
  const ar = lang === "ar";
  const admin = user && ["ceo", "admin"].includes(user.role);
  return (
    <div className="space-y-4">
      <PageHeader title={t("settings")} />
      <Tabs value={tab} onChange={setTab} tabs={[
        ["system", ar ? "النظام" : "System"],
        ["account", ar ? "حسابي" : "My account"],
        ...(admin ? ([["users", ar ? "المستخدمون" : "Users"], ["audit", ar ? "سجل التدقيق" : "Audit log"], ["security", ar ? "الأمان" : "Security"]] as [string, string][]) : []),
      ]} />
      {tab === "system" && <System />}
      {tab === "account" && <Account />}
      {tab === "users" && <Users />}
      {tab === "audit" && <Audit />}
      {tab === "security" && <Security />}
    </div>
  );
}

function System() {
  const { t, lang } = useI18n();
  const { isCeo } = useAuth();
  const { data, reload } = useApi<any>("/settings");
  const { data: health } = useApi<any>("/system/health");
  const [f, setF] = useState<any>(null);
  const { run, toast, busy } = useAction();
  const ar = lang === "ar";
  useEffect(() => { if (data && !f) setF(data.settings); }, [data, f]);
  if (!data || !f) return <Loading />;
  const save = () => run(async () => {
    const { automation_stopped: _ignored, ...rest } = f;
    void _ignored;
    await api("/settings", { method: "PUT", body: { ...rest, daily_budget_usd: Number(rest.daily_budget_usd) } });
    reload();
  }, ar ? "تم الحفظ" : "Saved");
  const e = data.engine;
  return (
    <div className="grid gap-4 xl:grid-cols-2">
      {toast}
      <Card title={<span className="flex items-center gap-2"><Cpu className="size-4" />{ar ? "محرك الذكاء الاصطناعي" : "AI engine"}</span>}>
        <div className="flex items-center gap-2 text-sm">
          {e.available ? <CheckCircle2 className="size-5 text-success" /> : <XCircle className="size-5 text-danger" />}
          <b>{e.available ? (ar ? "متصل" : "Connected") : (ar ? "غير متصل" : "Not connected")}</b>
          <Badge>{e.auth_mode === "subscription" ? (ar ? "خطة Claude (مجاني ضمن الخطة)" : "Claude plan (included in plan)") : e.auth_mode === "api_key" ? (ar ? "مفتاح API (مدفوع حسب الاستخدام)" : "API key (pay per use)") : (ar ? "لا يوجد" : "none")}</Badge>
        </div>
        {e.reason && <p className="mt-2 text-xs text-muted">{e.reason}</p>}
        <div className="mt-3 grid grid-cols-3 gap-2 text-xs">
          {Object.entries(data.models).map(([k, v]) => <div key={k} className="rounded-lg bg-panel-2 p-2"><div className="text-muted">{k}</div><code>{String(v)}</code></div>)}
        </div>
        <div className="mt-3 grid grid-cols-2 gap-2 text-xs">
          {Object.entries(data.limits).map(([k, v]) => <div key={k} className="flex justify-between rounded-lg bg-panel-2 p-2"><span className="text-muted">{k.replaceAll("_", " ")}</span><b>{String(v)}</b></div>)}
        </div>
      </Card>
      <Card title={ar ? "الإعدادات العامة" : "General settings"}>
        <div className="space-y-3">
          <Field label={ar ? "اسم الشركة" : "Company name"}><Input value={f.company_name || ""} onChange={(ev) => setF({ ...f, company_name: ev.target.value })} disabled={!isCeo} /></Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label={ar ? "المنطقة الزمنية" : "Timezone"}><Input value={f.timezone || ""} onChange={(ev) => setF({ ...f, timezone: ev.target.value })} disabled={!isCeo} dir="ltr" /></Field>
            <Field label={ar ? "لغة التقارير الافتراضية" : "Default report language"}><Select value={f.default_language || "ar"} onChange={(ev) => setF({ ...f, default_language: ev.target.value })} options={[["ar", "العربية"], ["en", "English"]]} disabled={!isCeo} /></Field>
            <Field label={ar ? "سقف الإنفاق اليومي ($)" : "Daily AI budget ($)"} hint={ar ? "يُطبق فقط عند استخدام مفتاح API مدفوع" : "Applies only when using a paid API key"}><Input type="number" value={f.daily_budget_usd ?? ""} onChange={(ev) => setF({ ...f, daily_budget_usd: ev.target.value })} disabled={!isCeo} /></Field>
          </div>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!f.youtube_publishing_authorised} onChange={(ev) => setF({ ...f, youtube_publishing_authorised: ev.target.checked })} disabled={!isCeo} />{ar ? "السماح برفع فيديوهات يوتيوب (بعد الموافقة على كل فيديو)" : "Allow YouTube uploads (each video still needs approval)"}</label>
          {isCeo && <Button onClick={save} disabled={busy}>{t("save")}</Button>}
        </div>
      </Card>
      {health && (
        <Card title={ar ? "صحة النظام" : "System health"}>
          <div className="grid grid-cols-2 gap-2 text-xs">
            {Object.entries(health).map(([k, v]) => <div key={k} className="flex justify-between rounded-lg bg-panel-2 p-2"><span className="text-muted">{k}</span><b>{typeof v === "object" ? JSON.stringify(v) : String(v)}</b></div>)}
          </div>
        </Card>
      )}
    </div>
  );
}

function Account() {
  const { t, lang } = useI18n();
  const [cur, setCur] = useState("");
  const [nw, setNw] = useState("");
  const { run, toast, busy } = useAction();
  const ar = lang === "ar";
  const submit = () => run(async () => { await api("/auth/change-password", { body: { current_password: cur, new_password: nw } }); setCur(""); setNw(""); }, ar ? "تم تغيير كلمة المرور" : "Password changed");
  return (
    <Card title={ar ? "تغيير كلمة المرور" : "Change password"} className="max-w-md">
      {toast}
      <div className="space-y-3">
        <Field label={ar ? "كلمة المرور الحالية" : "Current password"}><Input type="password" value={cur} onChange={(e) => setCur(e.target.value)} /></Field>
        <Field label={ar ? "كلمة المرور الجديدة (10 أحرف على الأقل)" : "New password (min 10 characters)"}><Input type="password" value={nw} onChange={(e) => setNw(e.target.value)} /></Field>
        <Button onClick={submit} disabled={busy || nw.length < 10}>{t("save")}</Button>
      </div>
    </Card>
  );
}

function Users() {
  const { t, lang } = useI18n();
  const { isCeo } = useAuth();
  const { data, reload } = useApi<any[]>("/users");
  const [open, setOpen] = useState(false);
  const [f, setF] = useState<any>({ email: "", name: "", role: "viewer", password: "" });
  const { run, toast, busy } = useAction();
  const ar = lang === "ar";
  const create = () => run(async () => { await api("/users", { body: f }); setOpen(false); setF({ email: "", name: "", role: "viewer", password: "" }); reload(); });
  const toggle = (u: any) => run(async () => { await api(`/users/${u.id}?is_active=${!u.is_active}`, { method: "PATCH" }); reload(); });
  return (
    <Card pad={false} title={ar ? "المستخدمون والصلاحيات" : "Users & roles"} actions={isCeo && <Button size="sm" onClick={() => setOpen(true)}>{t("add")}</Button>}>
      {toast}
      <Table rows={data} cols={[
        { key: "name", label: ar ? "الاسم" : "Name" },
        { key: "email", label: t("email_") },
        { key: "role", label: ar ? "الدور" : "Role", render: (u) => <Badge color={u.role === "ceo" ? "gold" : "blue"}>{u.role}</Badge> },
        { key: "is_active", label: t("status"), render: (u) => <StatusBadge value={u.is_active ? "active" : "disabled"} /> },
        { key: "x", label: "", render: (u) => isCeo && u.role !== "ceo" && <Button size="sm" variant="ghost" onClick={() => toggle(u)}>{u.is_active ? (ar ? "تعطيل" : "Deactivate") : (ar ? "تفعيل" : "Activate")}</Button> },
      ]} />
      <Modal open={open} onClose={() => setOpen(false)} title={ar ? "مستخدم جديد" : "New user"}>
        <div className="space-y-3">
          <Field label={ar ? "الاسم" : "Name"}><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
          <Field label={t("email_")}><Input type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} dir="ltr" /></Field>
          <Field label={ar ? "الدور" : "Role"}><Select value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })} options={[["admin", ar ? "مسؤول النظام" : "admin"], ["manager", ar ? "مدير" : "manager"], ["viewer", ar ? "مشاهد" : "viewer"]]} /></Field>
          <Field label={t("password")}><Input type="password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} /></Field>
          <Button onClick={create} disabled={busy || f.password.length < 10}>{t("create")}</Button>
        </div>
      </Modal>
    </Card>
  );
}

function Audit() {
  const { lang } = useI18n();
  const { data } = useApi<any[]>("/audit?limit=300");
  return (
    <Card pad={false}>
      <Table rows={data} cols={[
        { key: "at", label: "", render: (r) => <span className="whitespace-nowrap text-xs">{fmtDate(r.at, lang, true)}</span> },
        { key: "actor", label: "Actor", render: (r) => <span className="text-xs">{r.actor_type}:{r.actor_id}</span> },
        { key: "action", label: "Action", render: (r) => <code className="text-xs">{r.action}</code> },
        { key: "target", label: "Target", render: (r) => <span className="text-xs">{[r.target_type, r.target_id].filter(Boolean).join(" ")}</span> },
        { key: "details", label: "Details", render: (r) => <span className="line-clamp-2 text-xs text-muted">{r.details ? JSON.stringify(r.details) : ""}</span> },
      ]} />
    </Card>
  );
}

function Security() {
  const { lang } = useI18n();
  const { data } = useApi<any[]>("/security/flags");
  const ar = lang === "ar";
  return (
    <Card pad={false} title={ar ? "محاولات حقن التعليمات المكتشفة في المحتوى الخارجي" : "Prompt-injection attempts detected in external content"}>
      <Table rows={data} empty={ar ? "لم يتم رصد أي محاولات" : "No attempts detected"} cols={[
        { key: "at", label: "", render: (r) => <span className="whitespace-nowrap text-xs">{fmtDate(r.at, lang, true)}</span> },
        { key: "source", label: ar ? "المصدر" : "Source", render: (r) => <span className="text-xs">{r.source_type} {r.source_id}</span> },
        { key: "severity", label: ar ? "الخطورة" : "Severity", render: (r) => <StatusBadge value={r.severity} /> },
        { key: "patterns", label: ar ? "الأنماط" : "Patterns", render: (r) => <span className="text-xs">{Array.isArray(r.findings) ? r.findings.map((x: any) => (typeof x === "string" ? x : x.pattern || x.label || JSON.stringify(x))).join(", ") : JSON.stringify(r.findings)}</span> },
        { key: "excerpt", label: ar ? "مقتطف" : "Excerpt", render: (r) => <span className="line-clamp-2 text-xs text-muted">{r.excerpt}</span> },
      ]} />
    </Card>
  );
}
