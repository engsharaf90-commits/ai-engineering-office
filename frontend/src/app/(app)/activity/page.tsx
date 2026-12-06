"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useState } from "react";
import { useApi, useOfficeEvents } from "@/lib/hooks";
import { useI18n } from "@/lib/i18n";
import { AgentName, useAgents } from "@/lib/agents";
import { fmtDate } from "@/lib/format";
import { Badge, Card, Empty, PageHeader, Select, StatusBadge } from "@/components/ui";
import { TaskDetail } from "@/components/tasks";

export default function ActivityPage() {
  const { t, lang, pick } = useI18n();
  const { agents, map } = useAgents();
  const [agent, setAgent] = useState("");
  const { data } = useApi<any>(`/activity?limit=150${agent ? `&agent_id=${agent}` : ""}`);
  const [live, setLive] = useState<any[]>([]);
  const [openId, setOpenId] = useState<number | null>(null);
  useOfficeEvents((e) => setLive((l) => [e, ...l].slice(0, 30)));
  const ar = lang === "ar";
  return (
    <div className="space-y-4">
      <PageHeader
        title={t("activity")}
        subtitle={ar ? "كل ما يفعله الموظفون الأذكياء يظهر هنا لحظة بلحظة" : "Everything the AI employees do appears here in real time"}
        actions={<Select value={agent} onChange={(e) => setAgent(e.target.value)} options={[["", t("all")], ...(agents || []).map((a) => [a.id, pick(a.name, a.name_ar)] as [string, string])]} className="w-56" />}
      />
      <div className="grid gap-4 xl:grid-cols-3">
        <Card className="xl:col-span-2" title={ar ? "سجل أحداث المهام" : "Task event log"} pad={false}>
          {data?.events?.length ? (
            <ul className="divide-y divide-line">
              {data.events.map((ev: any) => (
                <li key={ev.id} className="flex cursor-pointer gap-3 px-4 py-2.5 text-sm hover:bg-panel-2" onClick={() => setOpenId(ev.task_id)}>
                  <span className="w-28 shrink-0 text-xs text-muted">{fmtDate(ev.at, lang, true)}</span>
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <b>{ev.task_code}</b>
                      <span className="truncate">{ev.task_title}</span>
                      {ev.to_status && <StatusBadge value={ev.to_status} />}
                    </div>
                    <div className="text-xs text-muted">
                      <AgentName id={ev.agent_id} map={map} /> · {ev.actor} · {ev.event_type}
                    </div>
                    {ev.message && <div className="mt-0.5 line-clamp-2 text-xs">{ev.message}</div>}
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <Empty />
          )}
        </Card>
        <Card title={<span className="flex items-center gap-2"><span className="size-2 animate-pulse rounded-full bg-success" />{ar ? "البث المباشر" : "Live stream"}</span>}>
          {live.length ? (
            <ul className="space-y-2 text-xs">
              {live.map((e, i) => (
                <li key={i} className="rounded-lg bg-panel-2 p-2">
                  <div className="flex justify-between"><Badge color="blue">{e.type}</Badge><span className="text-muted">{fmtDate(e.at, lang, true)}</span></div>
                  <div className="mt-1 break-words">{e.title || e.message || e.code || e.task_code || JSON.stringify(e).slice(0, 140)}</div>
                </li>
              ))}
            </ul>
          ) : (
            <Empty text={ar ? "بانتظار أحداث جديدة…" : "Waiting for new events…"} />
          )}
        </Card>
      </div>
      <TaskDetail taskId={openId} onClose={() => setOpenId(null)} />
    </div>
  );
}
