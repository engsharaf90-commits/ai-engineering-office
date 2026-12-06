"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { api, getToken, setToken } from "./api";

type User = { id: number; email: string; name: string; role: "ceo" | "admin" | "manager" | "viewer"; [k: string]: any };
const Ctx = createContext<{ user: User | null; logout: () => void; isCeo: boolean; canManage: boolean; refresh: () => void }>({
  user: null, logout: () => {}, isCeo: false, canManage: false, refresh: () => {},
});

export function AuthGate({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const router = useRouter();
  const path = usePathname();
  const load = useCallback(() => {
    if (!getToken()) {
      router.replace(`/login?next=${encodeURIComponent(path || "/")}`);
      return;
    }
    api<User>("/auth/me").then(setUser).catch(() => {});
  }, [router, path]);
  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const logout = () => {
    setToken(null);
    router.replace("/login");
  };
  if (!user) return <div className="flex h-screen items-center justify-center text-sm text-muted">…</div>;
  return (
    <Ctx.Provider value={{ user, logout, isCeo: user.role === "ceo", canManage: ["ceo", "admin", "manager"].includes(user.role), refresh: load }}>
      {children}
    </Ctx.Provider>
  );
}
export const useAuth = () => useContext(Ctx);
