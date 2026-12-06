"use client";
import { useState } from "react";
import { useSearchParams } from "next/navigation";
import { useI18n } from "@/lib/i18n";
import { Avatar, useAgents } from "@/lib/agents";
import { cn } from "@/lib/format";
import { Loading, PageHeader, StatusBadge } from "@/components/ui";
import { ChatPanel } from "@/components/chat";

export default function AgentChat() {
  const { t, pick } = useI18n();
  const { agents } = useAgents();
  const [sel, setSel] = useState<string | null>(useSearchParams().get("agent"));
  if (!agents) return <Loading />;
  const current = sel || agents[0]?.id;
  return (
    <div>
      <PageHeader title={t("chat")} />
      <div className="grid gap-4 lg:grid-cols-[16rem_1fr]">
        <div className="max-h-[calc(100vh-12rem)] space-y-1 overflow-y-auto rounded-xl border border-line bg-panel p-2">
          {agents.map((a) => (
            <button key={a.id} onClick={() => setSel(a.id)} className={cn("flex w-full items-center gap-2 rounded-lg p-2 text-start", current === a.id ? "bg-primary/10" : "hover:bg-panel-2")}>
              <Avatar agent={a} size={30} />
              <div className="min-w-0 flex-1">
                <div className="truncate text-sm font-medium">{pick(a.name, a.name_ar)}</div>
                <div className="truncate text-[11px] text-muted">{pick(a.position, a.position_ar)}</div>
              </div>
              <StatusBadge value={a.availability} />
            </button>
          ))}
        </div>
        {current && <ChatPanel key={current} agentId={current} />}
      </div>
    </div>
  );
}
