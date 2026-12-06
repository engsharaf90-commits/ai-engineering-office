"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import Link from "next/link";
import { useState } from "react";
import { useEnum, useI18n } from "@/lib/i18n";
import { Avatar, useAgents } from "@/lib/agents";
import { Badge, Loading, PageHeader, Select, StatusBadge } from "@/components/ui";

export default function AgentsPage() {
  const { t, pick, lang } = useI18n();
  const e = useEnum();
  const { agents } = useAgents();
  const [dept, setDept] = useState("");
  if (!agents) return <Loading />;
  const depts = Array.from(new Set(agents.map((a) => a.department)));
  const list = agents.filter((a) => !dept || a.department === dept);
  return (
    <div>
      <PageHeader
        title={t("employees")}
        subtitle={lang === "ar" ? `${agents.length} موظفاً ذكياً — كل موظف له دور وصلاحيات وأدوات وذاكرة خاصة` : `${agents.length} AI employees — each with its own role, permissions, tools and memory`}
        actions={<Select value={dept} onChange={(ev) => setDept(ev.target.value)} options={[["", t("all")], ...depts.map((d) => [d, e(d)] as [string, string])]} className="w-48" />}
      />
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
        {list.map((a) => (
          <Link key={a.id} href={`/agents/${a.id}`} className="group rounded-xl border border-line bg-panel p-4 shadow-sm transition hover:border-primary/50 hover:shadow-md">
            <div className="flex items-start gap-3">
              <Avatar agent={a} size={44} />
              <div className="min-w-0 flex-1">
                <div className="flex items-center justify-between gap-2">
                  <div className="truncate font-semibold">{pick(a.name, a.name_ar)}</div>
                  <StatusBadge value={a.availability} />
                </div>
                <div className="truncate text-xs text-muted">{pick(a.position, a.position_ar)}</div>
                <div className="mt-1 flex flex-wrap gap-1">
                  <Badge>{a.code}</Badge>
                  <Badge color="blue">{e(a.department)}</Badge>
                  <Badge color="gold">{a.model_tier}</Badge>
                </div>
              </div>
            </div>
            <div className="mt-3 rounded-lg bg-panel-2 px-3 py-2 text-xs">
              <div className="text-muted">{t("current")}</div>
              <div className="truncate font-medium">{a.current_assignment ? `${a.current_assignment.code} · ${a.current_assignment.title}` : t("none")}</div>
            </div>
            <div className="mt-2 flex justify-between text-xs text-muted">
              <span>
                {t("openTasks")}: <b className="text-ink">{a.open_tasks}</b>
              </span>
              <span>
                {t("completed")}: <b className="text-ink">{a.completed_tasks}</b>
              </span>
            </div>
          </Link>
        ))}
      </div>
    </div>
  );
}
