"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import Link from "next/link";
import { Crown } from "lucide-react";
import { useApi } from "@/lib/hooks";
import { useI18n } from "@/lib/i18n";
import { Avatar } from "@/lib/agents";
import { cn } from "@/lib/format";
import { Loading, PageHeader, StatusBadge } from "@/components/ui";

function Box({ n, compact }: { n: any; compact?: boolean }) {
  const { pick } = useI18n();
  const isCeo = n.id === "ceo";
  const inner = (
    <div className={cn("rounded-xl border bg-panel shadow-sm transition", isCeo ? "border-accent" : "border-line hover:border-primary/50", compact ? "flex items-center gap-2 p-2" : "w-56 p-3 text-center")}>
      <div className={cn(!compact && "flex justify-center")}>
        {isCeo ? <div className="flex size-10 items-center justify-center rounded-full bg-accent text-white"><Crown className="size-5" /></div> : <Avatar agent={n} size={compact ? 30 : 40} />}
      </div>
      <div className={cn("min-w-0", compact ? "flex-1" : "mt-1.5")}>
        <div className="truncate text-sm font-semibold">{pick(n.name, n.name_ar)}</div>
        <div className="truncate text-[11px] text-muted">{pick(n.position, n.position_ar)}</div>
      </div>
      {!isCeo && <div className={cn(!compact && "mt-1 flex justify-center")}><StatusBadge value={n.availability} /></div>}
    </div>
  );
  return isCeo ? inner : <Link href={`/agents/${n.id}`}>{inner}</Link>;
}

const Line = () => <div className="mx-auto h-5 w-px bg-line" />;

/** A department branch: its head plus everyone below it, listed compactly. */
function Branch({ n }: { n: any }) {
  const flat: any[] = [];
  const walk = (x: any) => (x.children || []).forEach((c: any) => { flat.push(c); walk(c); });
  walk(n);
  return (
    <div className="flex flex-col items-center">
      <Box n={n} />
      {flat.length > 0 && (
        <>
          <Line />
          <div className={cn("grid gap-2 rounded-xl border border-dashed border-line p-2", flat.length > 4 ? "grid-cols-1 sm:grid-cols-2" : "grid-cols-1")}>
            {flat.map((c) => <div key={c.id} className="w-60"><Box n={c} compact /></div>)}
          </div>
        </>
      )}
    </div>
  );
}

export default function OrgChart() {
  const { t, lang } = useI18n();
  const { data } = useApi<any>("/agents/org-chart");
  return (
    <div>
      <PageHeader title={t("orgChart")} subtitle={lang === "ar" ? "الرئيس التنفيذي يملك القرار النهائي؛ الموظفون الأذكياء يجهّزون والرئيس يعتمد." : "The CEO has final authority; AI employees prepare, the CEO approves."} />
      {!data ? <Loading /> : (
        <div className="flex flex-col items-center pb-8">
          <Box n={data} />
          {data.children.map((root: any) => (
            <div key={root.id} className="flex flex-col items-center">
              <Line />
              <Box n={root} />
              {root.children?.length > 0 && (
                <>
                  <Line />
                  <div className="flex flex-wrap items-start justify-center gap-6 border-t border-line pt-5">
                    {root.children.map((c: any) => <Branch key={c.id} n={c} />)}
                  </div>
                </>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
