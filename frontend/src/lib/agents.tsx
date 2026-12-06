"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import Link from "next/link";
import { useApi } from "./hooks";
import { useI18n } from "./i18n";

export function useAgents() {
  const { data, reload } = useApi<any[]>("/agents");
  const map: Record<string, any> = {};
  (data || []).forEach((a) => (map[a.id] = a));
  return { agents: data, map, reload };
}

const COLORS = ["#0f3d5c", "#1f8a5b", "#b7791f", "#2b6cb0", "#8e44ad", "#c0392b", "#16a085", "#d35400", "#2c3e50", "#7f8c8d"];
export function Avatar({ agent, size = 36 }: { agent?: any; size?: number }) {
  const name: string = agent?.name || "?";
  const initials = name.replace(/^Eng\.\s*/, "").split(/\s+/).map((p) => p[0]).slice(0, 2).join("");
  const color = COLORS[(agent?.sort_order ?? name.length) % COLORS.length];
  return (
    <div className="flex shrink-0 items-center justify-center rounded-full font-semibold text-white" style={{ width: size, height: size, background: color, fontSize: size * 0.36 }}>
      {initials}
    </div>
  );
}

export function AgentName({ id, map, link = true }: { id?: string | null; map: Record<string, any>; link?: boolean }) {
  const { pick } = useI18n();
  if (!id) return <span className="text-muted">—</span>;
  const a = map[id];
  const label = a ? pick(a.name, a.name_ar) : id;
  return link ? (
    <Link href={`/agents/${id}`} className="hover:underline" onClick={(e) => e.stopPropagation()}>
      {label}
    </Link>
  ) : (
    <span>{label}</span>
  );
}
