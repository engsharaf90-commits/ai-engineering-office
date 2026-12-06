"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import {
  LayoutDashboard, Users, Network, MessagesSquare, Terminal, Activity, HardHat, Megaphone, KanbanSquare, FileSignature,
  Contact, Mail, Share2, CalendarDays, Building2, FolderOpen, BookOpen, ShieldCheck, Bell, BarChart3, Workflow, Plug,
  Settings, ChevronsLeft, ChevronsRight, Search, Moon, Sun, Languages, LogOut, OctagonX, Play, Menu, Cpu,
} from "lucide-react";
import { api, getToken } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { cn, fmtRel } from "@/lib/format";
import { emitOfficeEvent, useApi, useOfficeEvents } from "@/lib/hooks";
import { DictKey, useI18n } from "@/lib/i18n";
import { useTheme } from "@/lib/theme";
import { Badge, Button } from "./ui";

const NAV: { group: DictKey; items: [string, DictKey, React.ComponentType<{ className?: string }>][] }[] = [
  { group: "groupCommand", items: [["/", "overview", LayoutDashboard], ["/command", "command", Terminal], ["/approvals", "approvals", ShieldCheck], ["/activity", "activity", Activity], ["/notifications", "notifications", Bell]] },
  { group: "groupDepartments", items: [["/agents", "employees", Users], ["/org-chart", "orgChart", Network], ["/chat", "chat", MessagesSquare], ["/engineering", "engineering", HardHat], ["/marketing", "marketing", Megaphone], ["/projects", "projects", KanbanSquare]] },
  { group: "groupBusiness", items: [["/tenders", "tenders", FileSignature], ["/crm", "crm", Contact], ["/email", "email", Mail], ["/social", "social", Share2], ["/calendar", "calendar", CalendarDays], ["/company-profile", "profile", Building2], ["/documents", "documents", FolderOpen], ["/knowledge", "knowledge", BookOpen]] },
  { group: "groupControl", items: [["/reports", "reports", BarChart3], ["/automation", "automation", Workflow], ["/integrations", "integrations", Plug], ["/settings", "settings", Settings]] },
];

function useLiveEvents() {
  useEffect(() => {
    let es: EventSource | null = null;
    let stop = false;
    let retry: ReturnType<typeof setTimeout>;
    const connect = () => {
      if (stop) return;
      es = new EventSource(`/api/events?token=${encodeURIComponent(getToken() || "")}`);
      es.onmessage = (m) => {
        try {
          const d = JSON.parse(m.data);
          emitOfficeEvent({ ...d, type: d.kind });
        } catch {}
      };
      es.onerror = () => {
        es?.close();
        retry = setTimeout(connect, 5000);
      };
    };
    connect();
    return () => {
      stop = true;
      clearTimeout(retry);
      es?.close();
    };
  }, []);
}

export function Shell({ children }: { children: React.ReactNode }) {
  const [collapsed, setCollapsed] = useState(false);
  const [mobile, setMobile] = useState(false);
  const path = usePathname();
  const { t, dir } = useI18n();
  const { data: settings, reload: reloadSettings } = useApi("/settings", { interval: 60000 });
  const { data: approvals } = useApi<any[]>("/approvals?status=pending");
  useLiveEvents();
  useEffect(() => {
    setCollapsed(window.localStorage.getItem("aieo_sidebar") === "1");
  }, []);
  useEffect(() => setMobile(false), [path]);
  const toggle = () => {
    setCollapsed((c) => {
      window.localStorage.setItem("aieo_sidebar", c ? "0" : "1");
      return !c;
    });
  };
  const Chevron = (collapsed ? dir === "rtl" : dir === "ltr") ? ChevronsLeft : ChevronsRight;
  const isActive = (href: string) => (href === "/" ? path === "/" : path?.startsWith(href));

  const sidebar = (
    <nav className="flex h-full flex-col">
      <div className={cn("flex h-14 items-center gap-2 border-b border-line px-3", collapsed && "justify-center")}>
        <div className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-primary font-bold text-primary-fg">AI</div>
        {!collapsed && (
          <div className="min-w-0 leading-tight">
            <div className="truncate text-sm font-bold">{t("appName")}</div>
            <div className="text-[10px] uppercase tracking-wider text-muted">Executive Command Center</div>
          </div>
        )}
      </div>
      <div className="flex-1 space-y-4 overflow-y-auto px-2 py-3">
        {NAV.map((g) => (
          <div key={g.group}>
            {!collapsed && <div className="px-2 pb-1 text-[10px] font-semibold uppercase tracking-wider text-muted">{t(g.group)}</div>}
            {g.items.map(([href, key, Icon]) => (
              <Link
                key={href}
                href={href}
                title={collapsed ? t(key) : undefined}
                className={cn(
                  "flex items-center gap-2.5 rounded-lg px-2 py-1.5 text-sm",
                  collapsed && "justify-center",
                  isActive(href) ? "bg-primary text-primary-fg" : "text-ink/80 hover:bg-panel-2",
                )}
              >
                <Icon className="size-4 shrink-0" />
                {!collapsed && <span className="flex-1 truncate">{t(key)}</span>}
                {!collapsed && key === "approvals" && approvals && approvals.length > 0 && <Badge color="red">{approvals.length}</Badge>}
              </Link>
            ))}
          </div>
        ))}
      </div>
      <button onClick={toggle} className="hidden items-center justify-center border-t border-line py-2 text-muted hover:text-ink lg:flex">
        <Chevron className="size-4" />
      </button>
    </nav>
  );

  return (
    <div className="flex h-screen overflow-hidden">
      <aside className={cn("hidden shrink-0 border-e border-line bg-panel transition-all lg:block", collapsed ? "w-16" : "w-64")}>{sidebar}</aside>
      {mobile && (
        <div className="fixed inset-0 z-40 lg:hidden" onClick={() => setMobile(false)}>
          <div className="absolute inset-0 bg-black/40" />
          <aside className="absolute inset-y-0 start-0 w-64 border-e border-line bg-panel" onClick={(e) => e.stopPropagation()}>
            {sidebar}
          </aside>
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        <Topbar onMenu={() => setMobile(true)} settings={settings} reloadSettings={reloadSettings} />
        {settings?.settings?.automation_stopped && (
          <div className="flex items-center gap-2 bg-danger px-4 py-1.5 text-sm text-white">
            <OctagonX className="size-4" /> {t("automationStopped")}
          </div>
        )}
        {settings && !settings.engine?.available && (
          <div className="flex flex-wrap items-center gap-x-2 border-b border-warning/30 bg-warning/10 px-4 py-1.5 text-xs text-warning">
            <Cpu className="size-4" /> <b>{t("engineOff")}.</b> <span>{t("engineOffHint")}</span>
          </div>
        )}
        <main className="flex-1 overflow-y-auto p-4 lg:p-6">{children}</main>
      </div>
    </div>
  );
}

function Topbar({ onMenu, settings, reloadSettings }: { onMenu: () => void; settings: any; reloadSettings: () => void }) {
  const { t, lang, setLang } = useI18n();
  const { theme, toggle } = useTheme();
  const { user, logout, isCeo } = useAuth();
  const stopped = settings?.settings?.automation_stopped;
  const killSwitch = async () => {
    const action = stopped ? "resume" : "stop";
    if (action === "stop" && !window.confirm(lang === "ar" ? "إيقاف كل الأتمتة والموظفين الأذكياء؟" : "Stop ALL automation and AI employees?")) return;
    await api(`/system/automation/${action}`, { method: "POST" });
    reloadSettings();
  };
  return (
    <header className="flex h-14 shrink-0 items-center gap-2 border-b border-line bg-panel px-3 lg:px-4">
      <button className="rounded p-1.5 hover:bg-panel-2 lg:hidden" onClick={onMenu}>
        <Menu className="size-5" />
      </button>
      <GlobalSearch />
      <div className="ms-auto flex items-center gap-1">
        {isCeo && (
          <Button size="sm" variant={stopped ? "success" : "danger"} onClick={killSwitch} title={stopped ? t("resumeAll") : t("stopAll")}>
            {stopped ? <Play className="size-3.5" /> : <OctagonX className="size-3.5" />}
            <span className="hidden md:inline">{stopped ? t("resumeAll") : t("stopAll")}</span>
          </Button>
        )}
        <button className="rounded-lg p-2 hover:bg-panel-2" onClick={() => setLang(lang === "ar" ? "en" : "ar")} title={t("language")}>
          <Languages className="size-4" />
          <span className="sr-only">{lang}</span>
        </button>
        <button className="rounded-lg p-2 hover:bg-panel-2" onClick={toggle} title={t("theme")}>
          {theme === "dark" ? <Sun className="size-4" /> : <Moon className="size-4" />}
        </button>
        <NotificationBell />
        <div className="ms-1 hidden text-end leading-tight sm:block">
          <div className="text-xs font-semibold">{user?.name}</div>
          <div className="text-[10px] uppercase text-muted">{user?.role}</div>
        </div>
        <button className="rounded-lg p-2 hover:bg-panel-2" onClick={logout} title={t("logout")}>
          <LogOut className="size-4" />
        </button>
      </div>
    </header>
  );
}

function GlobalSearch() {
  const { t, lang } = useI18n();
  const [q, setQ] = useState("");
  const [res, setRes] = useState<any>(null);
  const [open, setOpen] = useState(false);
  const router = useRouter();
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (q.trim().length < 2) {
      setRes(null);
      return;
    }
    const id = setTimeout(() => api(`/search?q=${encodeURIComponent(q)}`).then(setRes).catch(() => {}), 250);
    return () => clearTimeout(id);
  }, [q]);
  useEffect(() => {
    const h = (e: MouseEvent) => !box.current?.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, []);
  const go = (href: string) => {
    setOpen(false);
    setQ("");
    router.push(href);
  };
  const groups: [string, string, (x: any) => [string, string]][] = [
    ["agents", lang === "ar" ? "الموظفون" : "Agents", (x) => [`/agents/${x.id}`, `${x.name} — ${x.position}`]],
    ["tasks", lang === "ar" ? "المهام" : "Tasks", (x) => [`/projects?task=${x.id}`, `${x.code} · ${x.title}`]],
    ["projects", lang === "ar" ? "المشاريع" : "Projects", (x) => [`/projects?project=${x.id}`, `${x.code} · ${x.name}`]],
    ["tenders", lang === "ar" ? "المناقصات" : "Tenders", (x) => [`/tenders?id=${x.id}`, x.title]],
    ["clients", lang === "ar" ? "العملاء" : "Clients", (x) => [`/crm?id=${x.id}`, x.name]],
    ["documents", lang === "ar" ? "المستندات" : "Documents", (x) => [`/documents?id=${x.id}`, x.title]],
    ["knowledge", lang === "ar" ? "المعرفة" : "Knowledge", (x) => [`/knowledge?id=${x.kb_id}`, x.citation || x.title]],
  ];
  const total = res ? groups.reduce((n, [k]) => n + (res[k]?.length || 0), 0) : 0;
  return (
    <div ref={box} className="relative w-full max-w-md">
      <Search className="pointer-events-none absolute start-2.5 top-2.5 size-4 text-muted" />
      <input
        value={q}
        onChange={(e) => {
          setQ(e.target.value);
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
        placeholder={t("search")}
        className="h-9 w-full rounded-lg border border-line bg-panel-2 ps-8 pe-3 text-sm outline-none focus:border-primary"
      />
      {open && res && (
        <div className="absolute inset-x-0 top-11 z-50 max-h-[70vh] overflow-y-auto rounded-xl border border-line bg-panel p-2 shadow-xl">
          {total === 0 && <div className="p-3 text-sm text-muted">{t("empty")}</div>}
          {groups.map(([k, label, f]) =>
            res[k]?.length ? (
              <div key={k} className="mb-1">
                <div className="px-2 py-1 text-[10px] font-semibold uppercase text-muted">{label}</div>
                {res[k].map((x: any, i: number) => {
                  const [href, text] = f(x);
                  return (
                    <button key={i} onClick={() => go(href)} className="block w-full truncate rounded px-2 py-1.5 text-start text-sm hover:bg-panel-2">
                      {text}
                    </button>
                  );
                })}
              </div>
            ) : null,
          )}
        </div>
      )}
    </div>
  );
}

function NotificationBell() {
  const { lang, t } = useI18n();
  const { data, reload } = useApi<any>("/notifications?limit=12");
  const [open, setOpen] = useState(false);
  const [toast, setToast] = useState<any>(null);
  const box = useRef<HTMLDivElement>(null);
  useOfficeEvents((e) => {
    if (e.type === "notification") {
      setToast(e);
      setTimeout(() => setToast(null), 6000);
    }
  });
  useEffect(() => {
    const h = (e: MouseEvent) => !box.current?.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", h);
    return () => document.removeEventListener("mousedown", h);
  }, []);
  const markAll = async () => {
    await api("/notifications/read", { method: "POST" });
    reload();
  };
  return (
    <div ref={box} className="relative">
      <button className="relative rounded-lg p-2 hover:bg-panel-2" onClick={() => setOpen((o) => !o)} title={t("notifications")}>
        <Bell className="size-4" />
        {data?.unread > 0 && <span className="absolute -top-0.5 -end-0.5 rounded-full bg-danger px-1 text-[10px] font-bold text-white">{data.unread}</span>}
      </button>
      {open && (
        <div className="absolute end-0 top-11 z-50 w-80 rounded-xl border border-line bg-panel shadow-xl">
          <div className="flex items-center justify-between border-b border-line px-3 py-2 text-sm font-semibold">
            {t("notifications")}
            <button className="text-xs text-primary" onClick={markAll}>
              {t("markAllRead")}
            </button>
          </div>
          <div className="max-h-96 overflow-y-auto">
            {(data?.items || []).map((n: any) => (
              <Link key={n.id} href={n.link || "/notifications"} onClick={() => setOpen(false)} className={cn("block border-b border-line/60 px-3 py-2 hover:bg-panel-2", !n.read && "bg-primary/5")}>
                <div className="flex items-center gap-1.5 text-sm font-medium">
                  <span className={cn("size-2 shrink-0 rounded-full", n.severity === "critical" ? "bg-danger" : n.severity === "warning" ? "bg-warning" : "bg-info")} />
                  <span className="truncate">{n.title}</span>
                </div>
                <div className="line-clamp-2 text-xs text-muted">{n.body}</div>
                <div className="mt-0.5 text-[10px] text-muted">{fmtRel(n.created_at, lang)}</div>
              </Link>
            ))}
            {!data?.items?.length && <div className="p-4 text-center text-sm text-muted">{t("empty")}</div>}
          </div>
          <Link href="/notifications" onClick={() => setOpen(false)} className="block px-3 py-2 text-center text-xs text-primary">
            {t("notifications")} →
          </Link>
        </div>
      )}
      {toast && (
        <div className="fixed bottom-4 end-4 z-[60] w-80 rounded-xl border border-line bg-panel p-3 shadow-xl">
          <div className="text-sm font-semibold">{toast.title}</div>
          <div className="line-clamp-3 text-xs text-muted">{toast.body}</div>
        </div>
      )}
    </div>
  );
}
