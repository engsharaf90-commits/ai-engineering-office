"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useState } from "react";
import { ExternalLink, FlaskConical, KeyRound, Link2, RefreshCw, ShieldOff, Stethoscope } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import { useI18n } from "@/lib/i18n";
import { fmtDate } from "@/lib/format";
import { DesktopBridgeCard } from "@/components/bridge";
import { Badge, Button, Card, Field, Input, Modal, PageHeader, StatusBadge, Table, Textarea, useAction } from "@/components/ui";

export default function IntegrationsPage() {
  const { t, lang } = useI18n();
  const { isCeo } = useAuth();
  const { data, reload } = useApi<any[]>("/integrations");
  const [tokenFor, setTokenFor] = useState<any>(null);
  const [feedsFor, setFeedsFor] = useState<any>(null);
  const [logsFor, setLogsFor] = useState<string | null>(null);
  const { run, toast, busy } = useAction();
  const ar = lang === "ar";
  const act = (id: string, action: string, body?: any) => run(async () => { const r = await api(`/integrations/${id}/${action}`, { body: body ?? {} }); reload(); return r; }, ar ? "تم" : "Done");
  const oauth = (id: string) => run(async () => { const r = await api(`/integrations/${id}/authorize`); window.location.href = r.url; });
  return (
    <div className="space-y-4">
      {toast}
      <PageHeader
        title={t("integrations")}
        subtitle={ar ? "النظام لا يتظاهر أبداً بأنه متصل. البيانات التجريبية تظهر دائماً بعلامة \"تجريبي\". يمكنك إلغاء أي صلاحية في أي وقت." : "The system never pretends to be connected. Demo data is always labelled DEMO. You can revoke any access at any time."}
      />
      <DesktopBridgeCard />
      <div className="grid gap-3 lg:grid-cols-2 2xl:grid-cols-3">
        {(data || []).map((i) => (
          <Card key={i.id} title={<span className="flex items-center gap-2">{i.name}<StatusBadge value={i.status} /></span>} actions={<Badge>{i.category}</Badge>}>
            <p className="text-sm text-muted">{i.description}</p>
            <div className="mt-2 space-y-1 text-xs">
              {i.account_label && <div>{ar ? "الحساب" : "Account"}: <b>{i.account_label}</b></div>}
              {i.last_sync_at && <div>{ar ? "آخر مزامنة" : "Last sync"}: {fmtDate(i.last_sync_at, lang, true)}</div>}
              {i.last_error && <div className="text-danger">{i.last_error}</div>}
              {!i.app_configured && i.auth === "oauth_google" && <div className="text-warning">{ar ? "يتطلب إعداد GOOGLE_CLIENT_ID و GOOGLE_CLIENT_SECRET في ملف ‎.env (مجاني)." : "Requires GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env (free)."}</div>}
              {!i.app_configured && i.auth === "client_credentials" && <div className="text-warning">{ar ? "يتطلب حساب Autodesk APS (مدفوع — معطل افتراضياً)." : "Requires an Autodesk APS account (paid — off by default)."}</div>}
              {i.required_scopes?.length > 0 && <div className="flex flex-wrap gap-1">{i.required_scopes.map((s: string) => <code key={s} className="rounded bg-panel-2 px-1 text-[10px]" dir="ltr">{s.replace("https://www.googleapis.com/auth/", "")}</code>)}</div>}
            </div>
            {isCeo && (
              <div className="mt-3 flex flex-wrap gap-1.5">
                {i.auth === "oauth_google" && i.status !== "connected" && <Button size="sm" onClick={() => oauth(i.id)} disabled={busy || !i.app_configured}><Link2 className="size-3.5" />{t("connect")}</Button>}
                {i.auth === "token" && i.status !== "connected" && <Button size="sm" onClick={() => setTokenFor(i)}><KeyRound className="size-3.5" />{t("connect")}</Button>}
                {i.auth === "feeds" && <Button size="sm" variant="outline" onClick={() => setFeedsFor(i)}>{ar ? "الروابط" : "Feeds"}</Button>}
                <Button size="sm" variant="outline" onClick={() => act(i.id, "test")} disabled={busy}><Stethoscope className="size-3.5" />{ar ? "اختبار" : "Test"}</Button>
                {(i.status === "connected" || i.status === "demo" || i.local) && <Button size="sm" variant="outline" onClick={() => act(i.id, "sync")} disabled={busy}><RefreshCw className="size-3.5" />{t("sync")}</Button>}
                {i.supports_demo && (i.status === "demo"
                  ? <Button size="sm" variant="ghost" onClick={() => act(i.id, "demo-off")}><FlaskConical className="size-3.5" />{ar ? "إيقاف التجريبي" : "Demo off"}</Button>
                  : i.status !== "connected" && <Button size="sm" variant="ghost" onClick={() => act(i.id, "demo-on")}><FlaskConical className="size-3.5" />{t("demoMode")}</Button>)}
                {i.status === "connected" && <Button size="sm" variant="danger" onClick={() => act(i.id, "revoke")}><ShieldOff className="size-3.5" />{t("revoke")}</Button>}
                <Button size="sm" variant="ghost" onClick={() => setLogsFor(i.id)}>{ar ? "السجل" : "Logs"}</Button>
                {i.docs_url && <a href={i.docs_url} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1 px-2 text-xs text-primary"><ExternalLink className="size-3" />docs</a>}
              </div>
            )}
          </Card>
        ))}
      </div>
      <TokenModal i={tokenFor} onClose={() => { setTokenFor(null); reload(); }} />
      <FeedsModal i={feedsFor} onClose={() => { setFeedsFor(null); reload(); }} />
      <Logs id={logsFor} onClose={() => setLogsFor(null)} />
    </div>
  );
}

function TokenModal({ i, onClose }: { i: any; onClose: () => void }) {
  const { t, lang } = useI18n();
  const [vals, setVals] = useState<Record<string, string>>({});
  const { run, toast, busy } = useAction();
  const submit = () => run(async () => { await api(`/integrations/${i.id}/token`, { body: vals }); setVals({}); onClose(); });
  return (
    <Modal open={!!i} onClose={onClose} title={`${t("connect")} — ${i?.name}`}>
      {toast}
      <div className="space-y-3">
        <p className="text-xs text-muted">{lang === "ar" ? "تُحفظ المفاتيح مشفّرة في قاعدة البيانات ولا تظهر مرة أخرى." : "Credentials are stored encrypted and never shown again."}</p>
        {(i?.token_fields || ["access_token"]).map((f: string) => (
          <Field key={f} label={f}><Input type={f.includes("token") ? "password" : "text"} value={vals[f] || ""} onChange={(e) => setVals({ ...vals, [f]: e.target.value })} dir="ltr" /></Field>
        ))}
        <Button onClick={submit} disabled={busy}>{t("connect")}</Button>
      </div>
    </Modal>
  );
}

function FeedsModal({ i, onClose }: { i: any; onClose: () => void }) {
  const { t, lang } = useI18n();
  const [text, setText] = useState<string | null>(null);
  const { run, toast, busy } = useAction();
  const value = text ?? (i?.config?.feeds || []).join("\n");
  const submit = () => run(async () => { await api(`/integrations/${i.id}/config`, { body: { feeds: value.split("\n").map((s: string) => s.trim()).filter(Boolean) } }); setText(null); onClose(); });
  return (
    <Modal open={!!i} onClose={onClose} title={i?.name}>
      {toast}
      <Field label={lang === "ar" ? "روابط RSS/Atom الرسمية (رابط في كل سطر)" : "Official RSS/Atom feed URLs (one per line)"}>
        <Textarea value={value} onChange={(e) => setText(e.target.value)} className="min-h-40 font-mono text-xs" dir="ltr" />
      </Field>
      <Button className="mt-3" onClick={submit} disabled={busy}>{t("save")}</Button>
    </Modal>
  );
}

function Logs({ id, onClose }: { id: string | null; onClose: () => void }) {
  const { lang } = useI18n();
  const { data } = useApi<any[]>(id ? `/integrations/${id}/logs` : null);
  return (
    <Modal open={!!id} onClose={onClose} wide title={`${lang === "ar" ? "السجل" : "Logs"} — ${id}`}>
      <Table rows={data} cols={[
        { key: "at", label: "", render: (r) => fmtDate(r.at, lang, true) },
        { key: "level", label: "", render: (r) => <StatusBadge value={r.level === "error" ? "error" : "success"} /> },
        { key: "action", label: "" },
        { key: "message", label: "" },
      ]} />
    </Modal>
  );
}
