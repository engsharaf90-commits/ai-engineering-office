"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useState } from "react";
import { Plus, Send } from "lucide-react";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import { useI18n } from "@/lib/i18n";
import { fmtDate } from "@/lib/format";
import { Badge, Button, Card, DataView, Empty, Loading, PageHeader, StatusBadge, Tabs, useAction } from "@/components/ui";
import { NewContent, PLATFORMS } from "@/components/content";

export default function SocialPage() {
  const { t, lang } = useI18n();
  const { canManage } = useAuth();
  const [platform, setPlatform] = useState("linkedin");
  const [creating, setCreating] = useState(false);
  const { data, reload } = useApi<any[]>(`/content?platform=${platform}`);
  const { run, toast, busy } = useAction();
  const ar = lang === "ar";
  const publish = (id: number) => run(async () => { await api(`/content/${id}/request-publish`, { method: "POST" }); reload(); }, ar ? "أُرسل لمركز الموافقات" : "Sent to the Approval Center");
  return (
    <div className="space-y-4">
      {toast}
      <PageHeader
        title={t("social")}
        subtitle={ar ? "الموظفون يكتبون المحتوى ويتحققون منه. النشر الفعلي يتم فقط بعد موافقتك." : "Agents write and fact-check content. Actual publishing happens only after your approval."}
        actions={canManage && <Button onClick={() => setCreating(true)}><Plus className="size-4" />{ar ? "محتوى جديد" : "New content"}</Button>}
      />
      <Tabs value={platform} onChange={setPlatform} tabs={PLATFORMS.map((p) => [p, p === "linkedin" ? "LinkedIn" : p === "facebook" ? "Facebook" : "YouTube"] as [string, string])} />
      {!data ? <Loading /> : !data.length ? <Card><Empty /></Card> : (
        <div className="grid gap-3 lg:grid-cols-2">
          {data.map((c) => (
            <Card key={c.id} title={<span className="flex items-center gap-2">{c.title}<StatusBadge value={c.status} /></span>}
              actions={canManage && !["published", "awaiting_ceo"].includes(c.status) && <Button size="sm" onClick={() => publish(c.id)} disabled={busy}><Send className="size-3.5" />{ar ? "طلب النشر" : "Request publish"}</Button>}>
              <div className="mb-2 flex flex-wrap gap-1 text-xs">
                <Badge>{c.kind}</Badge><Badge>{c.language}</Badge>
                {c.scheduled_at && <Badge color="blue">{fmtDate(c.scheduled_at, lang, true)}</Badge>}
                {(c.hashtags || []).map((h: string) => <Badge key={h} color="purple">#{h.replace(/^#/, "")}</Badge>)}
              </div>
              <div className="whitespace-pre-wrap text-sm">{c.body}</div>
              {c.media_notes && <div className="mt-2 text-xs text-muted">🎬 {c.media_notes}</div>}
              {c.fact_check_notes && <div className="mt-2 rounded bg-panel-2 p-2 text-xs"><b>{ar ? "التحقق من الحقائق" : "Fact-check"}:</b> {c.fact_check_notes}</div>}
              <div className="mt-2 text-xs">
                <span className="text-muted">{ar ? "التفاعل" : "Engagement"}: </span>
                {c.metrics_updated_at ? <DataView value={c.metrics} /> : <span className="text-muted">{t("noData")}</span>}
              </div>
            </Card>
          ))}
        </div>
      )}
      <NewContent open={creating} platform={platform} onClose={() => { setCreating(false); reload(); }} />
    </div>
  );
}

