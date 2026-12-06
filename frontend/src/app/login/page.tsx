"use client";
import { Suspense, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Languages, Moon, Sun } from "lucide-react";
import { api, setToken } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { useTheme } from "@/lib/theme";
import { Button, ErrorBox, Field, Input } from "@/components/ui";

function LoginForm() {
  const { t, lang, setLang } = useI18n();
  const { theme, toggle } = useTheme();
  const router = useRouter();
  const next = useSearchParams().get("next") || "/";
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const r = await api<{ access_token: string }>("/auth/login", { body: { email, password } });
      setToken(r.access_token);
      router.replace(next.startsWith("/") ? next : "/");
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="flex min-h-screen items-center justify-center bg-gradient-to-br from-primary/15 via-bg to-accent/10 p-4">
      <div className="absolute end-4 top-4 flex gap-1">
        <button className="rounded-lg p-2 hover:bg-panel-2" onClick={() => setLang(lang === "ar" ? "en" : "ar")}>
          <Languages className="size-4" />
        </button>
        <button className="rounded-lg p-2 hover:bg-panel-2" onClick={toggle}>
          {theme === "dark" ? <Sun className="size-4" /> : <Moon className="size-4" />}
        </button>
      </div>
      <form onSubmit={submit} className="w-full max-w-sm space-y-4 rounded-2xl border border-line bg-panel p-6 shadow-xl">
        <div className="text-center">
          <div className="mx-auto mb-3 flex size-12 items-center justify-center rounded-xl bg-primary text-lg font-bold text-primary-fg">AI</div>
          <h1 className="text-lg font-bold">{t("appName")}</h1>
          <p className="text-xs text-muted">AI OFFICE COMMAND CENTER</p>
        </div>
        <Field label={t("email_")}>
          <Input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" dir="ltr" />
        </Field>
        <Field label={t("password")}>
          <Input type="password" required value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" dir="ltr" />
        </Field>
        <ErrorBox error={error} />
        <Button className="w-full" disabled={busy}>
          {t("login")}
        </Button>
      </form>
    </div>
  );
}

export default function LoginPage() {
  return (
    <Suspense>
      <LoginForm />
    </Suspense>
  );
}
