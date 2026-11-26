// Client-side network log for the POC inspector.
//
// Every API call made through `tracedRequest` is recorded with exactly what the
// browser sent and received, how long it took, and the X-Request-ID that links
// it to the server-side trace (GET /api/v2/traces/{id}). The id is generated
// here, so even a request that fails or times out can be matched to server logs.

import { useSyncExternalStore } from "react";

export type NetEntry = {
  id: string; // also sent as X-Request-ID
  label: string;
  tag: string;
  method: string;
  url: string;
  requestBody: unknown;
  status: number | null;
  ok: boolean;
  responseBody: unknown;
  startedAt: number;
  durationMs: number | null;
  serverMs: number | null;
  error: string | null;
  pending: boolean;
};

const MAX_ENTRIES = 200;
let entries: NetEntry[] = [];
const listeners = new Set<() => void>();

function emit() {
  entries = [...entries];
  listeners.forEach((l) => l());
}

export const netLog = {
  subscribe(listener: () => void) {
    listeners.add(listener);
    return () => listeners.delete(listener);
  },
  snapshot: () => entries,
  clear() {
    entries = [];
    emit();
  },
};

export function useNetLog() {
  return useSyncExternalStore(netLog.subscribe, netLog.snapshot, netLog.snapshot);
}

/** Most recent entry with this tag (for the ⓘ buttons next to each step). */
export function useLatestEntry(tag: string) {
  const all = useNetLog();
  for (let i = all.length - 1; i >= 0; i--) if (all[i].tag === tag) return all[i];
  return null;
}

export function newRequestId() {
  const raw = typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `${Date.now()}${Math.random()}`;
  return raw.replace(/[^a-zA-Z0-9]/g, "").slice(0, 32);
}

function parseServerTiming(header: string | null) {
  const match = header?.match(/dur=([\d.]+)/);
  return match ? Number(match[1]) : null;
}

export type TracedResult = { status: number; ok: boolean; body: unknown; requestId: string };

/** fetch() that records itself in the network log. Throws only when offline. */
export async function tracedRequest(
  url: string,
  init: RequestInit,
  meta: { label: string; tag: string; describeBody?: unknown },
): Promise<TracedResult> {
  const id = newRequestId();
  let parsedBody: unknown = meta.describeBody;
  if (parsedBody === undefined && typeof init.body === "string") {
    try {
      parsedBody = JSON.parse(init.body);
    } catch {
      parsedBody = init.body;
    }
  }
  const entry: NetEntry = {
    id,
    label: meta.label,
    tag: meta.tag,
    method: (init.method || "GET").toUpperCase(),
    url,
    requestBody: parsedBody ?? null,
    status: null,
    ok: false,
    responseBody: null,
    startedAt: Date.now(),
    durationMs: null,
    serverMs: null,
    error: null,
    pending: true,
  };
  entries.push(entry);
  if (entries.length > MAX_ENTRIES) entries.splice(0, entries.length - MAX_ENTRIES);
  emit();

  const started = performance.now();
  const finish = (patch: Partial<NetEntry>) => {
    Object.assign(entry, { pending: false, durationMs: Math.round(performance.now() - started) }, patch);
    emit();
  };

  let response: Response;
  try {
    response = await fetch(url, { ...init, headers: { ...(init.headers || {}), "X-Request-ID": id } });
  } catch (e) {
    finish({ error: e instanceof Error ? e.message : "Network error" });
    throw e;
  }
  const text = await response.text().catch(() => "");
  let body: unknown = text;
  try {
    body = text ? JSON.parse(text) : null;
  } catch {
    /* non-JSON body stays text */
  }
  finish({
    status: response.status,
    ok: response.ok,
    responseBody: body,
    serverMs: parseServerTiming(response.headers.get("server-timing")),
    error: response.ok ? null : `HTTP ${response.status}`,
  });
  return { status: response.status, ok: response.ok, body, requestId: response.headers.get("x-request-id") || id };
}
