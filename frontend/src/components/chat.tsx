"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useEffect, useRef, useState } from "react";
import { Bot, Plus, SendHorizontal, User as UserIcon } from "lucide-react";
import { api } from "@/lib/api";
import { useApi, useOfficeEvents } from "@/lib/hooks";
import { useI18n } from "@/lib/i18n";
import { cn, fmtRel } from "@/lib/format";
import { Button, Empty, ErrorBox, Markdown, Textarea } from "./ui";

/** Conversation list + thread. agentId=null → AI Office Command Center (routes instructions). */
export function ChatPanel({ agentId, height = "h-[calc(100vh-13rem)]", placeholder }: { agentId: string | null; height?: string; placeholder?: string }) {
  const { t, lang } = useI18n();
  const { data: sessions, reload: reloadSessions } = useApi<any[]>("/chat/sessions");
  const mine = (sessions || []).filter((s) => (agentId ? s.agent_id === agentId : s.agent_id === null));
  const [sid, setSid] = useState<number | null>(null);
  useEffect(() => {
    if (sid === null && mine.length) setSid(mine[0].id);
  }, [mine, sid]);
  const newSession = async () => {
    const s = await api("/chat/sessions", { body: { agent_id: agentId, title: "New conversation" } });
    await reloadSessions();
    setSid(s.id);
  };
  return (
    <div className={cn("flex overflow-hidden rounded-xl border border-line bg-panel", height)}>
      <div className="hidden w-60 shrink-0 flex-col border-e border-line md:flex">
        <div className="border-b border-line p-2">
          <Button variant="outline" size="sm" className="w-full" onClick={newSession}>
            <Plus className="size-3.5" /> {t("newConversation")}
          </Button>
        </div>
        <div className="flex-1 overflow-y-auto p-1">
          {mine.map((s) => (
            <button key={s.id} onClick={() => setSid(s.id)} className={cn("block w-full rounded-md px-2 py-1.5 text-start text-sm", sid === s.id ? "bg-primary/10 text-primary" : "hover:bg-panel-2")}>
              <div className="truncate">{s.title}</div>
              <div className="text-[10px] text-muted">{fmtRel(s.updated_at, lang)}</div>
            </button>
          ))}
        </div>
      </div>
      <Thread key={sid ?? "none"} sessionId={sid} onNeedSession={newSession} onSent={reloadSessions} placeholder={placeholder || (agentId ? t("typeMessage") : t("typeCommand"))} />
    </div>
  );
}

function Thread({ sessionId, onNeedSession, onSent, placeholder }: { sessionId: number | null; onNeedSession: () => Promise<void>; onSent: () => void; placeholder: string }) {
  const { lang } = useI18n();
  const { data: msgs, reload, setData } = useApi<any[]>(sessionId ? `/chat/sessions/${sessionId}/messages` : null, { live: false });
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const pending = (msgs || []).some((m) => m.status === "pending");
  useOfficeEvents((e) => {
    if (e.type === "chat_message" && e.session_id === sessionId) reload();
  });
  useEffect(() => {
    if (!pending) return;
    const id = setInterval(reload, 3000);
    return () => clearInterval(id);
  }, [pending, reload]);
  useEffect(() => {
    end.current?.scrollIntoView({ behavior: "smooth" });
  }, [msgs?.length, pending]);
  const send = async () => {
    const content = text.trim();
    if (!content) return;
    if (!sessionId) {
      await onNeedSession();
      return;
    }
    setBusy(true);
    setError(null);
    setData([...(msgs || []), { id: -1, role: "user", content, created_at: new Date().toISOString() }]);
    setText("");
    try {
      await api(`/chat/sessions/${sessionId}/messages`, { body: { content } });
      await reload();
      onSent();
    } catch (e: any) {
      setError(e.message);
      reload();
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="flex min-w-0 flex-1 flex-col">
      <div className="flex-1 space-y-3 overflow-y-auto p-4">
        {!sessionId && <Empty text={lang === "ar" ? "ابدأ محادثة جديدة" : "Start a new conversation"} />}
        {(msgs || []).map((m) => {
          const mine = m.role === "user";
          return (
            <div key={m.id} className={cn("flex gap-2", mine && "flex-row-reverse")}>
              <div className={cn("flex size-7 shrink-0 items-center justify-center rounded-full", mine ? "bg-accent text-white" : "bg-primary text-primary-fg")}>
                {mine ? <UserIcon className="size-4" /> : <Bot className="size-4" />}
              </div>
              <div className={cn("max-w-[80%] rounded-2xl px-3.5 py-2", mine ? "bg-accent/15" : "bg-panel-2", m.status === "pending" && "animate-pulse")}>
                {m.status === "pending" ? <span className="text-sm text-muted">{lang === "ar" ? "يكتب…" : "Thinking…"}</span> : <Markdown text={m.content} />}
                {m.meta?.task_code && <div className="mt-1 text-[11px] text-muted">→ {m.meta.task_code}</div>}
                <div className="mt-0.5 text-[10px] text-muted">{fmtRel(m.created_at, lang)}</div>
              </div>
            </div>
          );
        })}
        <div ref={end} />
      </div>
      <div className="border-t border-line p-3">
        <ErrorBox error={error} />
        <div className="mt-1 flex items-end gap-2">
          <Textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                send();
              }
            }}
            placeholder={placeholder}
            className="min-h-11 flex-1 resize-none"
            rows={2}
          />
          <Button onClick={send} disabled={busy || !text.trim()} className="h-11">
            <SendHorizontal className="size-4 rtl:rotate-180" />
          </Button>
        </div>
      </div>
    </div>
  );
}
