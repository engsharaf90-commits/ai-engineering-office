"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Plus } from "lucide-react";
import { useApi } from "@/lib/hooks";
import { useEnum, useI18n } from "@/lib/i18n";
import { useAuth } from "@/lib/auth";
import { Button, Card, Input, PageHeader, Select } from "@/components/ui";
import { NewTaskModal, STATUSES, TaskDetail, TaskTable } from "@/components/tasks";

export default function TasksPage() {
  const { t, lang } = useI18n();
  const e = useEnum();
  const { canManage } = useAuth();
  const sp = useSearchParams();
  const router = useRouter();
  const code = sp.get("code");
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const [openId, setOpenId] = useState<number | null>(null);
  const [creating, setCreating] = useState(false);
  const { data: byCode } = useApi<any[]>(code ? `/tasks?code=${code}` : null, { live: false });
  useEffect(() => {
    if (byCode?.[0]) setOpenId(byCode[0].id);
  }, [byCode]);
  const query = new URLSearchParams({ ...(status ? { status } : {}), ...(q ? { q } : {}), limit: "300" }).toString();
  return (
    <div>
      <PageHeader
        title={lang === "ar" ? "كل المهام" : "All tasks"}
        actions={
          <>
            <Input placeholder="…" value={q} onChange={(ev) => setQ(ev.target.value)} className="w-48" />
            <Select value={status} onChange={(ev) => setStatus(ev.target.value)} options={[["", t("all")], ...STATUSES.map((s) => [s, e(s)] as [string, string])]} className="w-48" />
            {canManage && <Button onClick={() => setCreating(true)}><Plus className="size-4" />{t("newTask")}</Button>}
          </>
        }
      />
      <Card pad={false}><TaskTable query={query} onOpen={setOpenId} /></Card>
      <TaskDetail taskId={openId} onClose={() => { setOpenId(null); if (code) router.replace("/tasks"); }} />
      <NewTaskModal open={creating} onClose={() => setCreating(false)} onCreated={(r) => setOpenId(r.id)} />
    </div>
  );
}
