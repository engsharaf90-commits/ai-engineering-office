"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import Link from "next/link";
import { api } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import { useI18n } from "@/lib/i18n";
import { cn, fmtDate } from "@/lib/format";
import { Button, Card, Empty, PageHeader, StatusBadge } from "@/components/ui";

export default function NotificationsPage() {
  const { t, lang } = useI18n();
  const { data, reload } = useApi<any>("/notifications?limit=200");
  const markAll = async () => {
    await api("/notifications/read", { method: "POST" });
    reload();
  };
  return (
    <div>
      <PageHeader title={t("notifications")} actions={<Button variant="outline" onClick={markAll}>{t("markAllRead")}</Button>} />
      <Card pad={false}>
        {data?.items?.length ? (
          <ul className="divide-y divide-line">
            {data.items.map((n: any) => (
              <li key={n.id} className={cn("flex gap-3 px-4 py-3", !n.read && "bg-primary/5")}>
                <StatusBadge value={n.severity} />
                <div className="min-w-0 flex-1">
                  <div className="font-medium">{n.link ? <Link href={n.link} className="hover:underline">{n.title}</Link> : n.title}</div>
                  <div className="text-sm text-muted">{n.body}</div>
                </div>
                <span className="shrink-0 text-xs text-muted">{fmtDate(n.created_at, lang, true)}</span>
              </li>
            ))}
          </ul>
        ) : (
          <Empty />
        )}
      </Card>
    </div>
  );
}
