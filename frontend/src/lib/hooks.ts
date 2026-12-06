"use client";
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";

type Listener = (ev: { type: string; [k: string]: any }) => void;
const listeners = new Set<Listener>();
export function emitOfficeEvent(ev: { type: string; [k: string]: any }) {
  listeners.forEach((l) => l(ev));
}
export function useOfficeEvents(fn: Listener) {
  const ref = useRef(fn);
  useEffect(() => {
    ref.current = fn;
  });
  useEffect(() => {
    const l: Listener = (e) => ref.current(e);
    listeners.add(l);
    return () => {
      listeners.delete(l);
    };
  }, []);
}

/** Fetch JSON from the API; refreshes on live office events (debounced). */
export function useApi<T = any>(path: string | null, opts: { live?: boolean; interval?: number } = {}) {
  const [data, setData] = useState<T | undefined>(undefined);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(!!path);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const reload = useCallback(async () => {
    if (!path) return;
    try {
      const d = await api<T>(path);
      setData(d);
      setError(null);
    } catch (e: any) {
      setError(e.message || String(e));
    } finally {
      setLoading(false);
    }
  }, [path]);

  useEffect(() => {
    setLoading(!!path);
    reload();
  }, [reload, path]);

  useEffect(() => {
    if (!opts.interval) return;
    const id = setInterval(reload, opts.interval);
    return () => clearInterval(id);
  }, [reload, opts.interval]);

  useOfficeEvents(() => {
    if (opts.live === false) return;
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(reload, 700);
  });

  return { data, error, loading, reload, setData };
}
