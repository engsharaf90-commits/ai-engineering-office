"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useState } from "react";
import { api } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { Button, Field, Input, Modal, Select, Textarea, useAction } from "./ui";

export const PLATFORMS = ["linkedin", "facebook", "youtube"];

export function NewContent({ open, onClose, platform = "linkedin", date }: { open: boolean; onClose: () => void; platform?: string; date?: string }) {
  const { t, lang } = useI18n();
  const ar = lang === "ar";
  const [f, setF] = useState<any>({ platform, kind: "post", title: "", body: "", language: lang, hashtags: "", scheduled_at: date || "" });
  const { run, toast, busy } = useAction();
  const set = (k: string) => (ev: any) => setF({ ...f, [k]: ev.target.value });
  const submit = () => run(async () => {
    await api("/content", { body: { ...f, hashtags: f.hashtags.split(/[,\s]+/).filter(Boolean), scheduled_at: f.scheduled_at ? new Date(f.scheduled_at).toISOString() : null, status: "draft" } });
    onClose();
  });
  return (
    <Modal open={open} onClose={onClose} title={ar ? "محتوى جديد" : "New content"}>
      {toast}
      <div className="space-y-3">
        <div className="grid grid-cols-3 gap-3">
          <Field label={ar ? "المنصة" : "Platform"}><Select value={f.platform} onChange={set("platform")} options={PLATFORMS} /></Field>
          <Field label={ar ? "النوع" : "Kind"}><Select value={f.kind} onChange={set("kind")} options={["post", "article", "video", "short", "carousel", "newsletter"]} /></Field>
          <Field label={t("language")}><Select value={f.language} onChange={set("language")} options={["ar", "en"]} /></Field>
        </div>
        <Field label={t("title")}><Input value={f.title} onChange={set("title")} /></Field>
        <Field label={ar ? "النص" : "Body"}><Textarea value={f.body} onChange={set("body")} className="min-h-32" /></Field>
        <Field label={ar ? "الوسوم" : "Hashtags"}><Input value={f.hashtags} onChange={set("hashtags")} /></Field>
        <Field label={ar ? "موعد النشر المقترح" : "Proposed schedule"}><Input type="datetime-local" value={f.scheduled_at} onChange={set("scheduled_at")} /></Field>
        <Button onClick={submit} disabled={busy || !f.title}>{t("create")}</Button>
      </div>
    </Modal>
  );
}
