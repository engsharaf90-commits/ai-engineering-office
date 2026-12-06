"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useState } from "react";
import { ChevronLeft, ChevronRight, Plus } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { useApi } from "@/lib/hooks";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/format";
import { Button, Card, PageHeader } from "@/components/ui";
import { NewContent } from "@/components/content";

const PCOLOR: Record<string, string> = { linkedin: "bg-[#0a66c2]", facebook: "bg-[#1877f2]", youtube: "bg-[#ff0000]" };

export default function CalendarPage() {
  const { t, lang } = useI18n();
  const { canManage } = useAuth();
  const [month, setMonth] = useState(() => { const d = new Date(); return new Date(d.getFullYear(), d.getMonth(), 1); });
  const [creating, setCreating] = useState<string | null>(null);
  const start = new Date(month.getFullYear(), month.getMonth(), 1);
  const end = new Date(month.getFullYear(), month.getMonth() + 1, 0, 23, 59);
  const { data, reload } = useApi<any[]>(`/content?start=${start.toISOString()}&end=${end.toISOString()}`);
  const ar = lang === "ar";
  const first = (start.getDay() + 1) % 7; // week starts Saturday (UAE)
  const days = end.getDate();
  const cells = Array.from({ length: Math.ceil((first + days) / 7) * 7 }, (_, i) => i - first + 1);
  const wd = ar ? ["السبت", "الأحد", "الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة"] : ["Sat", "Sun", "Mon", "Tue", "Wed", "Thu", "Fri"];
  const byDay: Record<number, any[]> = {};
  (data || []).forEach((c) => { const d = new Date(c.scheduled_at).getDate(); (byDay[d] ||= []).push(c); });
  const today = new Date();
  const Prev = ar ? ChevronRight : ChevronLeft;
  const Next = ar ? ChevronLeft : ChevronRight;
  return (
    <div className="space-y-4">
      <PageHeader
        title={t("calendar")}
        actions={
          <div className="flex items-center gap-2">
            <Button variant="outline" size="sm" onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() - 1, 1))}><Prev className="size-4" /></Button>
            <span className="w-40 text-center font-semibold">{month.toLocaleDateString(ar ? "ar-AE" : "en-GB", { month: "long", year: "numeric" })}</span>
            <Button variant="outline" size="sm" onClick={() => setMonth(new Date(month.getFullYear(), month.getMonth() + 1, 1))}><Next className="size-4" /></Button>
          </div>
        }
      />
      <Card pad={false}>
        <div className="grid grid-cols-7 border-b border-line text-center text-xs font-semibold text-muted">
          {wd.map((d) => <div key={d} className="py-2">{d}</div>)}
        </div>
        <div className="grid grid-cols-7">
          {cells.map((d, i) => {
            const valid = d >= 1 && d <= days;
            const isToday = valid && today.getFullYear() === month.getFullYear() && today.getMonth() === month.getMonth() && today.getDate() === d;
            return (
              <div key={i} className={cn("group min-h-28 border-b border-e border-line/60 p-1.5", !valid && "bg-panel-2/50")}>
                {valid && (
                  <>
                    <div className="flex items-center justify-between">
                      <span className={cn("flex size-6 items-center justify-center rounded-full text-xs", isToday && "bg-primary text-primary-fg")}>{d}</span>
                      {canManage && (
                        <button className="hidden rounded p-0.5 text-muted hover:bg-panel-2 group-hover:block" onClick={() => setCreating(new Date(month.getFullYear(), month.getMonth(), d, 10).toISOString().slice(0, 16))}>
                          <Plus className="size-3.5" />
                        </button>
                      )}
                    </div>
                    <div className="mt-1 space-y-1">
                      {(byDay[d] || []).map((c) => (
                        <a key={c.id} href="/social" className={cn("block truncate rounded px-1.5 py-0.5 text-[11px] text-white", PCOLOR[c.platform] || "bg-primary", c.status === "published" ? "opacity-60" : "")} title={`${c.platform} · ${c.status}`}>
                          {c.title}
                        </a>
                      ))}
                    </div>
                  </>
                )}
              </div>
            );
          })}
        </div>
      </Card>
      {creating && <NewContent open date={creating} onClose={() => { setCreating(null); reload(); }} />}
    </div>
  );
}
