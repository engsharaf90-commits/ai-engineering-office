"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useState } from "react";
import { Play } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import { useI18n } from "@/lib/i18n";
import { fmtDate } from "@/lib/format";
import { Badge, Button, Card, DataView, Input, Loading, Modal, PageHeader, StatusBadge, Table, useAction } from "@/components/ui";
import { StartWorkflowModal } from "@/components/department";

export default function AutomationPage() {
  const { t, lang, pick } = useI18n();
  const { isCeo, canManage } = useAuth();
  const { data, reload } = useApi<any[]>("/workflows");
  const { data: settings } = useApi<any>("/settings");
  const [runsOf, setRunsOf] = useState<string | null>(null);
  const [starting, setStarting] = useState<string | null>(null);
  const [cron, setCron] = useState<Record<string, string>>({});
  const { run, toast, busy } = useAction();
  const ar = lang === "ar";
  const patch = (id: string, body: any) => run(async () => { await api(`/workflows/${id}`, { method: "PATCH", body }); reload(); }, ar ? "تم الحفظ" : "Saved");
  const runNow = (w: any) => {
    if (w.kind === "pipeline") return setStarting(w.id);
    run(async () => { await api(`/workflows/${w.id}/run`, { body: {} }); reload(); }, ar ? "بدأ التشغيل" : "Run started");
  };
  if (!data) return <Loading />;
  return (
    <div className="space-y-4">
      {toast}
      <PageHeader
        title={t("automation")}
        subtitle={(ar ? "المنطقة الزمنية: " : "Timezone: ") + (settings?.settings?.timezone || "Asia/Dubai") + (ar ? " · يمكنك إيقاف أي سير عمل أو إيقاف كل الأتمتة من الشريط العلوي." : " · You can disable any workflow, or stop all automation from the top bar.")}
      />
      <div className="grid gap-3 lg:grid-cols-2">
        {data.map((w) => (
          <Card key={w.id} title={<span className="flex items-center gap-2">{pick(w.name, w.name_ar)}<Badge color={w.kind === "pipeline" ? "purple" : "blue"}>{w.kind}</Badge>{!w.enabled && <Badge>{t("disabled")}</Badge>}</span>}
            actions={
              <>
                {canManage && <Button size="sm" variant="outline" onClick={() => runNow(w)} disabled={busy || !w.enabled}><Play className="size-3.5" />{t("run")}</Button>}
                {isCeo && <Button size="sm" variant={w.enabled ? "ghost" : "success"} onClick={() => patch(w.id, { enabled: !w.enabled })}>{w.enabled ? t("pause") : t("resume")}</Button>}
              </>
            }>
            <p className="text-sm text-muted">{w.description}</p>
            {w.definition?.stages && (
              <ol className="mt-2 flex flex-wrap gap-1 text-[11px]">
                {w.definition.stages.map((s: any, i: number) => <li key={s.key}><Badge color={s.gates?.length ? "gold" : "gray"}>{i + 1}. {s.key}</Badge></li>)}
              </ol>
            )}
            {w.definition?.steps && (
              <ol className="mt-2 flex flex-wrap gap-1 text-[11px]">
                {w.definition.steps.map((s: any, i: number) => <li key={i}><Badge>{i + 1}. {s.type || s.action || s.key}</Badge></li>)}
              </ol>
            )}
            <div className="mt-3 grid gap-2 text-xs sm:grid-cols-3">
              <div>
                <div className="text-muted">{t("schedule")}</div>
                {w.kind === "pipeline" ? <span>{ar ? "يدوي / عند الطلب" : "manual / on demand"}</span> : isCeo ? (
                  <div className="flex gap-1">
                    <Input value={cron[w.id] ?? w.cron ?? ""} onChange={(e) => setCron({ ...cron, [w.id]: e.target.value })} className="h-7 font-mono text-xs" dir="ltr" />
                    {cron[w.id] !== undefined && cron[w.id] !== w.cron && <Button size="sm" onClick={() => patch(w.id, { cron: cron[w.id] })}>{t("save")}</Button>}
                  </div>
                ) : <code dir="ltr">{w.cron}</code>}
              </div>
              <div><div className="text-muted">{ar ? "التشغيل القادم" : "Next run"}</div>{fmtDate(w.next_run_at, lang, true)}</div>
              <div>
                <div className="text-muted">{ar ? "آخر تشغيل" : "Last run"}</div>
                {w.last_run ? <button className="flex items-center gap-1 hover:underline" onClick={() => setRunsOf(w.id)}><StatusBadge value={w.last_run.status} />{fmtDate(w.last_run.started_at, lang, true)}</button> : "—"}
              </div>
            </div>
          </Card>
        ))}
      </div>
      <Runs wid={runsOf} onClose={() => setRunsOf(null)} />
      {starting && <StartWorkflowModal open workflow={starting} withProject={starting === "engineering_workflow"} onClose={() => { setStarting(null); reload(); }} />}
    </div>
  );
}

function Runs({ wid, onClose }: { wid: string | null; onClose: () => void }) {
  const { lang } = useI18n();
  const { data } = useApi<any[]>(wid ? `/workflows/${wid}/runs` : null);
  const [sel, setSel] = useState<any>(null);
  const ar = lang === "ar";
  return (
    <Modal open={!!wid} onClose={() => { setSel(null); onClose(); }} wide title={ar ? "سجل التشغيل" : "Run history"}>
      {sel ? (
        <div className="space-y-3 text-sm">
          <button className="text-xs text-primary" onClick={() => setSel(null)}>← {ar ? "رجوع" : "Back"}</button>
          {sel.error && <div className="rounded bg-danger/10 p-2 text-danger">{sel.error}</div>}
          <Card title={ar ? "الخطوات" : "Steps"}><DataView value={sel.steps} /></Card>
          <Card title={ar ? "المخرجات" : "Output"}><DataView value={sel.output} /></Card>
        </div>
      ) : (
        <Table rows={data} onRow={setSel} cols={[
          { key: "id", label: "#" },
          { key: "trigger", label: ar ? "المُشغّل" : "Trigger" },
          { key: "status", label: ar ? "الحالة" : "Status", render: (r) => <StatusBadge value={r.status} /> },
          { key: "started_at", label: ar ? "البداية" : "Started", render: (r) => fmtDate(r.started_at, lang, true) },
          { key: "finished_at", label: ar ? "النهاية" : "Finished", render: (r) => fmtDate(r.finished_at, lang, true) },
          { key: "error", label: ar ? "خطأ" : "Error", render: (r) => <span className="text-xs text-danger">{r.error}</span> },
        ]} />
      )}
    </Modal>
  );
}
