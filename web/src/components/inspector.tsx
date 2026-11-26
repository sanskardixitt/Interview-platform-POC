// POC inspector: see every API call the UI makes and what the backend did for it.
//
//   <InfoButton tag="transcribe" />  ⓘ next to a step; opens the latest call with that tag
//   <InspectorButton />              top-bar button; opens the full timeline
//   <InspectorSheet />               mounted once at the app root
//
// "Sent" / "Received" are captured in the browser. "Server trace" is fetched from
// GET /api/v2/traces/{X-Request-ID}: vendor HTTP calls (keys redacted), LLM
// prompts and outputs, and the code decisions in between, as a waterfall.

import { useEffect, useMemo, useState, useSyncExternalStore, type ReactNode } from "react";
import {
  Activity,
  ArrowLeft,
  ArrowRight,
  Bot,
  Braces,
  ChevronDown,
  Cpu,
  Globe,
  Info,
  Loader2,
  Mic2,
  Trash2,
} from "lucide-react";
import { api, ApiError, type ServerTrace, type TraceSpan } from "@/lib/api";
import { netLog, useLatestEntry, useNetLog, type NetEntry } from "@/lib/net";
import { cn } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetTitle } from "@/components/ui/overlay";
import { Tabs, TabsContent, TabsList, TabsTrigger, Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/radix";
import { CopyButton } from "@/components/copy";
import { Switch } from "@/components/ui/primitives";

/* ------------------------------------------------------------------ state */

type SheetState = { open: boolean; selected: string | null };
let sheet: SheetState = { open: false, selected: null };
const sheetListeners = new Set<() => void>();
const setSheet = (next: SheetState) => {
  sheet = next;
  sheetListeners.forEach((l) => l());
};
const useSheet = () =>
  useSyncExternalStore(
    (l) => (sheetListeners.add(l), () => sheetListeners.delete(l)),
    () => sheet,
  );

export function openInspector(entryId?: string | null) {
  setSheet({ open: true, selected: entryId ?? sheet.selected });
}

let enabledPromise: Promise<boolean> | null = null;
/** Server flag INSPECTOR_ENABLED. Plain fetch so the check itself isn't logged. */
export function useInspectorEnabled() {
  const [enabled, setEnabled] = useState(false);
  useEffect(() => {
    enabledPromise ??= fetch("/api/v2/inspector")
      .then((r) => (r.ok ? r.json() : { enabled: false }))
      .then((b) => Boolean(b.enabled))
      .catch(() => false);
    let alive = true;
    enabledPromise.then((v) => alive && setEnabled(v));
    return () => {
      alive = false;
    };
  }, []);
  return enabled;
}

/* ------------------------------------------------------------------ buttons */

export function InfoButton({
  tag,
  label,
  className,
  icon: Icon = Info,
}: {
  tag: string;
  label?: string;
  className?: string;
  icon?: typeof Info;
}) {
  const enabled = useInspectorEnabled();
  const entry = useLatestEntry(tag);
  if (!enabled) return null;
  const text = entry ? `${label ?? entry.label}: see request, response and server trace` : "No API call yet";
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <button
          type="button"
          disabled={!entry}
          onClick={() => entry && openInspector(entry.id)}
          aria-label={text}
          className={cn(
            "inline-grid size-6 shrink-0 place-items-center rounded-full text-muted-foreground transition-colors",
            "hover:bg-sky-500/10 hover:text-sky-600 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-40 dark:hover:text-sky-300",
            entry?.pending && "animate-pulse text-sky-600 dark:text-sky-300",
            entry && !entry.pending && !entry.ok && "text-destructive",
            className,
          )}
        >
          <Icon className="size-4" />
        </button>
      </TooltipTrigger>
      <TooltipContent>{text}</TooltipContent>
    </Tooltip>
  );
}

export function InspectorButton() {
  const enabled = useInspectorEnabled();
  const all = useNetLog();
  if (!enabled) return null;
  const pending = all.some((e) => e.pending);
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Button variant="outline" size="sm" onClick={() => openInspector(all.at(-1)?.id)} aria-label="Open API inspector">
          <Activity className={cn(pending && "animate-pulse text-sky-500")} />
          <span className="hidden sm:inline">Inspector</span>
          <span className="tabular text-muted-foreground">{all.length}</span>
        </Button>
      </TooltipTrigger>
      <TooltipContent>Every API call, and what the backend did for it</TooltipContent>
    </Tooltip>
  );
}

/* ------------------------------------------------------------------ sheet */

export function InspectorSheet() {
  const state = useSheet();
  const all = useNetLog();
  const [hidePolling, setHidePolling] = useState(true);
  const list = useMemo(
    () => [...all].reverse().filter((e) => !hidePolling || !["session", "trace", "costs"].includes(e.tag) || e.id === state.selected),
    [all, hidePolling, state.selected],
  );
  const selected = all.find((e) => e.id === state.selected) ?? null;

  return (
    <Sheet open={state.open} onOpenChange={(open) => setSheet({ ...state, open })}>
      <SheetContent>
        <div className="flex items-center gap-2 border-b px-4 py-3 pr-12">
          <Activity className="size-4 text-sky-500" />
          <SheetTitle className="text-sm font-semibold">API inspector</SheetTitle>
          <SheetDescription className="hidden text-xs text-muted-foreground md:block">
            Browser ⇄ API ⇄ vendors / LLM. Keys are redacted on the server.
          </SheetDescription>
          <div className="ml-auto flex items-center gap-1">
            <label className="flex cursor-pointer items-center gap-1.5 text-xs text-muted-foreground">
              <Switch checked={hidePolling} onCheckedChange={setHidePolling} className="scale-90" />
              Hide polling
            </label>
            <Button variant="ghost" size="icon" className="size-8" onClick={() => netLog.clear()} aria-label="Clear log">
              <Trash2 />
            </Button>
          </div>
        </div>
        <div className="grid min-h-0 flex-1 md:grid-cols-[17rem_1fr]">
          <ol
            className={cn("min-h-0 overflow-y-auto border-r", selected && "hidden md:block")}
            aria-label="API calls, newest first"
          >
            {list.length === 0 && <li className="p-6 text-sm text-muted-foreground">No API calls yet.</li>}
            {list.map((e) => (
              <li key={e.id}>
                <button
                  type="button"
                  onClick={() => setSheet({ open: true, selected: e.id })}
                  className={cn(
                    "flex w-full flex-col gap-0.5 border-b px-3 py-2 text-left text-xs transition-colors hover:bg-muted/60",
                    e.id === state.selected && "bg-muted",
                  )}
                >
                  <span className="flex items-center gap-1.5">
                    <StatusDot entry={e} />
                    <span className="truncate font-medium">{e.label}</span>
                  </span>
                  <span className="flex items-center gap-2 pl-3.5 font-mono text-[10.5px] text-muted-foreground">
                    <span>{e.method}</span>
                    <span className="truncate">{shortPath(e.url)}</span>
                    <span className="ml-auto tabular">{e.durationMs != null ? `${e.durationMs} ms` : "…"}</span>
                  </span>
                </button>
              </li>
            ))}
          </ol>
          <div className={cn("min-h-0 overflow-y-auto", !selected && "hidden md:block")}>
            {selected ? (
              <EntryDetail key={selected.id} entry={selected} onBack={() => setSheet({ open: true, selected: null })} />
            ) : (
              <div className="grid h-full place-items-center p-8 text-center text-sm text-muted-foreground">
                Pick a call on the left to see what was sent, what came back, and the server-side trace.
              </div>
            )}
          </div>
        </div>
      </SheetContent>
    </Sheet>
  );
}

function StatusDot({ entry }: { entry: NetEntry }) {
  return (
    <span
      aria-hidden
      className={cn(
        "size-2 shrink-0 rounded-full",
        entry.pending ? "animate-pulse bg-sky-500" : entry.ok ? "bg-success" : "bg-destructive",
      )}
    />
  );
}

const shortPath = (url: string) => url.replace(/^\/api\/v2/, "").replace(/[0-9a-f]{8}-[0-9a-f-]{27}/g, "{id}");

/* ------------------------------------------------------------------ entry detail */

function EntryDetail({ entry, onBack }: { entry: NetEntry; onBack: () => void }) {
  const [tab, setTab] = useState(entry.method === "GET" ? "received" : "trace");
  return (
    <div className="space-y-4 p-4">
      <div className="space-y-2">
        <Button variant="ghost" size="sm" className="-ml-2 md:hidden" onClick={onBack}>
          <ArrowLeft /> All calls
        </Button>
        <h3 className="text-sm font-semibold">{entry.label}</h3>
        <div className="flex flex-wrap items-center gap-2 font-mono text-xs">
          <Badge variant="outline" className="font-mono">{entry.method}</Badge>
          <span className="break-all text-muted-foreground">{entry.url}</span>
        </div>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
          <span>
            Status{" "}
            <b className={cn("tabular", entry.ok ? "text-success" : "text-destructive")}>
              {entry.pending ? "pending" : entry.status ?? entry.error}
            </b>
          </span>
          <span>
            Round trip <b className="tabular text-foreground">{entry.durationMs ?? "…"} ms</b>
          </span>
          {entry.serverMs != null && (
            <span title="Server-Timing header: time spent inside the API">
              Server <b className="tabular text-foreground">{Math.round(entry.serverMs)} ms</b>
            </span>
          )}
          <span className="flex items-center gap-1">
            X-Request-ID <code className="rounded bg-muted px-1 py-0.5 text-[10.5px]">{entry.id}</code>
          </span>
        </div>
      </div>

      <Tabs value={tab} onValueChange={setTab}>
        <TabsList className="h-8">
          <TabsTrigger value="sent" className="text-xs">Sent</TabsTrigger>
          <TabsTrigger value="received" className="text-xs">Received</TabsTrigger>
          <TabsTrigger value="trace" className="text-xs">Server trace</TabsTrigger>
        </TabsList>
        <TabsContent value="sent" className="mt-3">
          <JsonBlock value={entry.requestBody} empty="No request body (GET)." />
        </TabsContent>
        <TabsContent value="received" className="mt-3">
          <JsonBlock value={entry.responseBody} empty={entry.pending ? "Waiting for the response…" : "Empty response."} />
        </TabsContent>
        <TabsContent value="trace" className="mt-3">
          {entry.pending ? (
            <p className="flex items-center gap-2 text-sm text-muted-foreground">
              <Loader2 className="size-4 animate-spin" /> The server is still working on this request…
            </p>
          ) : (
            <TraceView requestId={entry.id} />
          )}
        </TabsContent>
      </Tabs>
    </div>
  );
}

export function JsonBlock({ value, empty = "Nothing here." }: { value: unknown; empty?: string }) {
  if (value === null || value === undefined || value === "") {
    return <p className="text-sm text-muted-foreground">{empty}</p>;
  }
  const text = typeof value === "string" ? value : JSON.stringify(value, null, 2);
  return (
    <div className="relative">
      <CopyButton value={text} label="Copy" copiedLabel="Copied" className="absolute right-2 top-2 h-7 bg-background/80 px-2" />
      <pre className="max-h-[28rem] overflow-auto rounded-lg border bg-muted/40 p-3 pr-20 font-mono text-[11.5px] leading-5 [overflow-wrap:anywhere] whitespace-pre-wrap">
        {text}
      </pre>
    </div>
  );
}

/* ------------------------------------------------------------------ server trace */

const KIND: Record<TraceSpan["kind"], { label: string; icon: typeof Globe; bar: string; badge: "info" | "violet" | "warning" | "secondary" }> = {
  http: { label: "Vendor HTTP", icon: Globe, bar: "bg-sky-500", badge: "info" },
  vendor: { label: "STT / TTS", icon: Mic2, bar: "bg-violet-500", badge: "violet" },
  llm: { label: "LLM", icon: Bot, bar: "bg-amber-500", badge: "warning" },
  logic: { label: "Code", icon: Cpu, bar: "bg-zinc-400 dark:bg-zinc-500", badge: "secondary" },
};

function TraceView({ requestId }: { requestId: string }) {
  const [trace, setTrace] = useState<ServerTrace | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    api
      .trace(requestId)
      .then((t) => alive && setTrace(t))
      .catch((e) => alive && setError(e instanceof ApiError ? e.message : "Couldn't load the trace."));
    return () => {
      alive = false;
    };
  }, [requestId]);

  if (error) return <p className="text-sm text-muted-foreground">{error}</p>;
  if (!trace) return <p className="flex items-center gap-2 text-sm text-muted-foreground"><Loader2 className="size-4 animate-spin" /> Loading trace…</p>;

  const total = Math.max(trace.duration_ms ?? 1, ...trace.spans.map((s) => s.start_ms + (s.duration_ms ?? 0)), 1);
  const depth = (s: TraceSpan): number => {
    const parent = trace.spans.find((p) => p.id === s.parent_id);
    return parent ? 1 + depth(parent) : 0;
  };

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
        <span className="font-medium text-foreground">Browser</span>
        <ArrowRight className="size-3" />
        <span className="font-mono">{trace.method} {trace.path}</span>
        <ArrowRight className="size-3" />
        <span>{trace.spans.length} step{trace.spans.length === 1 ? "" : "s"} on the server</span>
        <ArrowRight className="size-3" />
        <span className="font-medium text-foreground">{trace.status_code}</span>
        <span>in {Math.round(trace.duration_ms ?? 0)} ms</span>
      </div>

      {trace.spans.length === 0 ? (
        <p className="rounded-lg border border-dashed p-3 text-xs text-muted-foreground">
          No vendor, LLM or decision steps: this request only read or wrote the database.
        </p>
      ) : (
        <ol className="space-y-1.5">
          {trace.spans.map((s) => (
            <SpanRow key={s.id} span={s} total={total} depth={depth(s)} />
          ))}
        </ol>
      )}

      <details className="group rounded-lg border">
        <summary className="flex cursor-pointer items-center gap-2 px-3 py-2 text-xs font-medium">
          <Braces className="size-3.5 text-muted-foreground" /> What the server received and returned
          <ChevronDown className="ml-auto size-3.5 transition-transform group-open:rotate-180" />
        </summary>
        <div className="space-y-2 border-t p-3">
          <JsonBlock value={{ request: trace.request, response: trace.response }} />
        </div>
      </details>
    </div>
  );
}

function SpanRow({ span, total, depth }: { span: TraceSpan; total: number; depth: number }) {
  const [open, setOpen] = useState(span.kind === "logic" && span.name.startsWith("Policy"));
  const kind = KIND[span.kind] ?? KIND.logic;
  const Icon = kind.icon;
  const left = (span.start_ms / total) * 100;
  const width = Math.max(((span.duration_ms ?? 0) / total) * 100, 0.8);
  return (
    <li className={cn("overflow-hidden rounded-lg border text-xs", span.status !== "ok" && "border-destructive/50")} style={{ marginLeft: depth * 14 }}>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="w-full space-y-1.5 px-3 py-2 text-left transition-colors hover:bg-muted/50"
      >
        <span className="flex items-center gap-2">
          <Icon className="size-3.5 shrink-0 text-muted-foreground" />
          <span className="min-w-0 flex-1 truncate font-medium">{span.name}</span>
          <Badge variant={span.status === "ok" ? kind.badge : "destructive"}>{span.status === "ok" ? kind.label : "error"}</Badge>
          <span className="w-16 text-right tabular text-muted-foreground">
            {span.duration_ms != null ? `${Math.round(span.duration_ms)} ms` : "—"}
          </span>
          <ChevronDown className={cn("size-3.5 transition-transform", open && "rotate-180")} />
        </span>
        <span className="relative block h-1.5 rounded-full bg-muted" aria-hidden>
          <span className={cn("absolute inset-y-0 rounded-full", kind.bar)} style={{ left: `${left}%`, width: `${Math.min(width, 100 - left)}%` }} />
        </span>
      </button>
      {open && (
        <div className="space-y-2 border-t bg-background/60 p-3">
          {span.error && <p className="rounded-md bg-destructive/10 p-2 text-destructive">{span.error}</p>}
          {span.request != null && (
            <Section title={span.kind === "http" ? "Request we sent to the vendor" : "Input"}>
              <JsonBlock value={span.request} />
            </Section>
          )}
          {span.response != null && (
            <Section title={span.kind === "http" ? "What the vendor returned" : "Output"}>
              <JsonBlock value={span.response} />
            </Section>
          )}
          {span.meta && Object.keys(span.meta).length > 0 && (
            <Section title="Details">
              <JsonBlock value={span.meta} />
            </Section>
          )}
        </div>
      )}
    </li>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="space-y-1">
      <p className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">{title}</p>
      {children}
    </div>
  );
}
