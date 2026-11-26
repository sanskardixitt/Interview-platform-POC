import { useEffect, useMemo, useState, type ReactNode } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { AlertTriangle, Braces, Check, ChevronDown, FileText, ScanSearch, Wand2, X } from "lucide-react";
import {
  api,
  ApiError,
  type LLMAttempt,
  type LLMCallDetail,
  type LLMCallSummary,
  type Observation,
  type SignalKind,
} from "@/lib/api";
import { cn, humanize } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/form-controls";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/radix";
import { CopyButton } from "@/components/copy";
import { SignalStatusBadge } from "@/components/status";

const EASE = [0.22, 1, 0.36, 1] as const;

const PURPOSES: Record<string, { label: string; icon: typeof Braces }> = {
  detect_signals: { label: "Signal detection", icon: ScanSearch },
  phrase_followup: { label: "Follow-up wording", icon: Wand2 },
  resume_probe: { label: "Resume probe", icon: FileText },
  bank_draft: { label: "Question draft", icon: FileText },
};

const MATCH_LABEL: Record<string, string> = {
  exact: "exact",
  normalized: "ignoring case and spacing",
  fuzzy: "near-exact",
  elided: "with a clause skipped",
};

/** What the call was about, so the "Code checks" tab can show what code did with the output. */
export type CallContext =
  | { kind: "detect"; observations: Observation[]; kinds: Record<string, SignalKind> }
  | { kind: "phrase"; template: string | null; asked: string; source: string; rejectedReason: string | null }
  | { kind: "resume"; claim: string | null; question: string };

const secs = (ms: number) => `${(ms / 1000).toFixed(ms < 10_000 ? 1 : 0)} s`;
const num = (n: number | null | undefined) => (n ?? 0).toLocaleString();
const shortModel = (model: string) => model.split("/").at(-1) ?? model;
const size = (chars: number) => (chars < 1024 ? `${chars} B` : `${(chars / 1024).toFixed(1)} KB`);

// Call records never change once written, so one fetch per call is enough.
const detailCache = new Map<string, Promise<LLMCallDetail>>();
function loadDetail(id: string) {
  let pending = detailCache.get(id);
  if (!pending) {
    pending = api.llmCall(id);
    detailCache.set(id, pending);
    pending.catch(() => detailCache.delete(id));
  }
  return pending;
}

/* ------------------------------------------------------------------ public */

export function LLMCalls({ calls, context, className }: { calls: LLMCallSummary[]; context?: CallContext; className?: string }) {
  if (!calls.length) return null;
  return (
    <div className={cn("space-y-1.5", className)}>
      {calls.map((call) => (
        <LLMCallBlock key={call.id} call={call} context={context} />
      ))}
    </div>
  );
}

export function LLMCallBlock({ call, context }: { call: LLMCallSummary; context?: CallContext }) {
  const [open, setOpen] = useState(false);
  const [detail, setDetail] = useState<LLMCallDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const purpose = PURPOSES[call.purpose] ?? { label: humanize(call.purpose), icon: Braces };
  const Icon = purpose.icon;
  const panelId = `llm-call-${call.id}`;

  useEffect(() => {
    if (!open || detail) return;
    let alive = true;
    setError(null);
    loadDetail(call.id)
      .then((d) => alive && setDetail(d))
      .catch((e) => alive && setError(e instanceof ApiError ? e.message : "Couldn't load this model call."));
    return () => {
      alive = false;
    };
  }, [open, detail, call.id]);

  return (
    <div
      className={cn(
        "overflow-hidden rounded-lg border bg-background/70 text-xs transition-shadow",
        open && "shadow-sm",
        !call.step_saved && "border-dashed",
      )}
    >
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-controls={panelId}
        className="flex w-full flex-wrap items-center gap-x-2 gap-y-1 px-3 py-2 text-left transition-colors hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring"
      >
        <span className="flex items-center gap-1.5 font-medium text-foreground">
          <Braces className="size-3.5 text-muted-foreground" />
          Model output
        </span>
        <span className="flex items-center gap-1 text-muted-foreground">
          <span aria-hidden>·</span>
          <Icon className="size-3.5" />
          {purpose.label}
        </span>
        <span className="ml-auto flex items-center gap-2.5 text-muted-foreground tabular">
          <span className="hidden sm:inline">{shortModel(call.model)}</span>
          <span title={call.rate_limit_wait_ms ? `includes ${secs(call.rate_limit_wait_ms)} waiting for the rate limit` : undefined}>
            {secs(call.latency_ms)}
          </span>
          {call.prompt_tokens != null && (
            <span className="hidden md:inline">
              {num(call.prompt_tokens)} → {num(call.completion_tokens)} tokens
            </span>
          )}
          {!call.step_saved && <Badge variant="outline">Not saved</Badge>}
          <CallStatus call={call} />
          <ChevronDown className={cn("size-3.5 transition-transform duration-200", open && "rotate-180")} />
        </span>
      </button>

      <AnimatePresence initial={false}>
        {open && (
          <motion.div
            id={panelId}
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.22, ease: EASE }}
            className="overflow-hidden border-t"
          >
            <div className="space-y-3 p-3">
              <Decisions call={call} />
              {error ? (
                <ErrorBox>{error}</ErrorBox>
              ) : !detail ? (
                <div className="space-y-2" aria-busy="true" aria-label="Loading model output">
                  <Skeleton className="h-7 w-56" />
                  <Skeleton className="h-40 w-full" />
                </div>
              ) : (
                <DetailTabs detail={detail} context={context} />
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

/* ------------------------------------------------------------------ pieces */

function CallStatus({ call }: { call: LLMCallSummary }) {
  if (call.status === "error")
    return (
      <Badge variant="destructive">
        <X className="size-3" /> Call failed
      </Badge>
    );
  if (call.status === "invalid")
    return (
      <Badge variant="destructive">
        <AlertTriangle className="size-3" /> Invalid output
      </Badge>
    );
  if (call.attempts > 1)
    return (
      <Badge variant="warning">
        <Check className="size-3" /> OK after retry
      </Badge>
    );
  return (
    <Badge variant="success">
      <Check className="size-3" /> OK
    </Badge>
  );
}

function Decisions({ call }: { call: LLMCallSummary }) {
  if (!call.notes.length && call.step_saved) return null;
  return (
    <div className="rounded-md bg-muted/60 px-3 py-2 leading-5">
      <p className="mb-0.5 text-[11px] font-medium uppercase tracking-wide text-muted-foreground">What code did with it</p>
      {call.notes.map((note) => (
        <p key={note}>{note}</p>
      ))}
      {!call.step_saved && (
        <p className="text-warning">
          This step was rolled back, so nothing from it was saved. The candidate was asked to submit the answer again.
        </p>
      )}
    </div>
  );
}

function DetailTabs({ detail, context }: { detail: LLMCallDetail; context?: CallContext }) {
  const showChecks = !!context && detail.status === "ok" && detail.step_saved;
  return (
    <Tabs defaultValue="response">
      <TabsList className="h-8">
        <TabsTrigger value="response" className="px-2.5 text-xs">
          JSON response
        </TabsTrigger>
        {showChecks && (
          <TabsTrigger value="checks" className="px-2.5 text-xs">
            Code checks
          </TabsTrigger>
        )}
        <TabsTrigger value="prompt" className="px-2.5 text-xs">
          Prompt
        </TabsTrigger>
      </TabsList>
      <TabsContent value="response" className="mt-3">
        <ResponseView detail={detail} />
      </TabsContent>
      {showChecks && context && (
        <TabsContent value="checks" className="mt-3">
          <Checks context={context} />
        </TabsContent>
      )}
      <TabsContent value="prompt" className="mt-3">
        <PromptView detail={detail} />
      </TabsContent>
      <Meta detail={detail} />
    </Tabs>
  );
}

function ResponseView({ detail }: { detail: LLMCallDetail }) {
  const pretty = useMemo(
    () => (detail.response_json === null || detail.response_json === undefined ? null : JSON.stringify(detail.response_json, null, 2)),
    [detail.response_json],
  );
  const [mode, setMode] = useState<"formatted" | "raw">(pretty === null ? "raw" : "formatted");
  const formatted = mode === "formatted" && pretty !== null;
  const text = formatted ? pretty : (detail.response_text ?? "");

  return (
    <div className="space-y-2">
      {(detail.attempt_log.length > 1 || detail.status !== "ok") && <Attempts attempts={detail.attempt_log} />}
      {detail.error && <ErrorBox>{detail.error}</ErrorBox>}
      {text ? (
        <CodePanel
          title={formatted ? "Parsed JSON" : "Exactly as received"}
          text={text}
          language={formatted ? "json" : "text"}
          toolbar={
            <Segmented
              value={mode}
              onChange={setMode}
              options={[
                ["formatted", "Formatted"],
                ["raw", "Raw"],
              ]}
              disabled={pretty === null}
            />
          }
        />
      ) : (
        !detail.error && <p className="text-muted-foreground">The model returned no output.</p>
      )}
    </div>
  );
}

function Attempts({ attempts }: { attempts: LLMAttempt[] }) {
  return (
    <ol className="space-y-1.5">
      {attempts.map((a) => (
        <li
          key={a.attempt}
          className={cn(
            "rounded-md border px-2.5 py-1.5 leading-5",
            a.error ? "border-warning/40 bg-warning/5" : "border-success/30 bg-success/5",
          )}
        >
          <div className="flex flex-wrap items-baseline gap-x-2">
            <span className="font-medium">Attempt {a.attempt}</span>
            {a.latency_ms != null && <span className="text-muted-foreground tabular">{secs(a.latency_ms)}</span>}
            <span className={cn("min-w-0 flex-1 truncate", a.error ? "text-warning" : "text-success")} title={a.error}>
              {a.error ? `Rejected: ${a.error}` : "Accepted"}
            </span>
          </div>
          {a.feedback && <p className="mt-0.5 line-clamp-2 text-muted-foreground">Sent back to the model: “{a.feedback}”</p>}
        </li>
      ))}
    </ol>
  );
}

function PromptView({ detail }: { detail: LLMCallDetail }) {
  const system = detail.request.system_prompt;
  return (
    <div className="space-y-2">
      <p className="leading-5 text-muted-foreground">
        Sent to {detail.provider} · {detail.model}. Untrusted text (the candidate&apos;s answer, the resume) is wrapped in
        tags so the model treats it as data, never as instructions.
      </p>
      {system && (
        <details className="group rounded-md border">
          <summary className="flex cursor-pointer list-none items-center gap-1.5 px-2.5 py-1.5 text-muted-foreground hover:text-foreground">
            <ChevronDown className="size-3.5 -rotate-90 transition-transform group-open:rotate-0" />
            System message (asks for JSON matching the output schema)
          </summary>
          <div className="border-t p-2">
            <CodePanel title="System message" text={system} language="text" />
          </div>
        </details>
      )}
      <CodePanel title="Prompt" text={detail.prompt} language="text" />
    </div>
  );
}

function Checks({ context }: { context: CallContext }) {
  if (context.kind === "detect") {
    return (
      <div className="space-y-2">
        <div className="overflow-x-auto rounded-md border">
          <table className="w-full min-w-[560px] text-left">
            <thead className="bg-muted/50 text-[11px] text-muted-foreground">
              <tr>
                {["Signal", "Model said", "Quote the model gave", "Code check", "Counted as"].map((h) => (
                  <th key={h} className="px-2.5 py-1.5 font-medium">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y">
              {context.observations.map((o) => {
                const claimed = o.model_status === "present" || o.model_status === "partial";
                return (
                  <tr key={o.signal_id} className="align-top">
                    <td className="px-2.5 py-2 font-medium capitalize">{humanize(o.signal_id)}</td>
                    <td className="px-2.5 py-2">
                      <Badge variant="outline">{o.model_status}</Badge>
                    </td>
                    <td className="max-w-[16rem] px-2.5 py-2 text-muted-foreground">{o.quote ? `“${o.quote}”` : "—"}</td>
                    <td className="px-2.5 py-2">
                      {!claimed ? (
                        <span className="text-muted-foreground">—</span>
                      ) : o.verified ? (
                        <span className="inline-flex items-center gap-1 text-success">
                          <Check className="size-3" /> Found in answer ({MATCH_LABEL[o.match_type] ?? o.match_type})
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 text-destructive">
                          <X className="size-3" /> Not in answer, so absent
                        </span>
                      )}
                    </td>
                    <td className="px-2.5 py-2">
                      <SignalStatusBadge status={o.status} kind={context.kinds[o.signal_id] ?? "core"} />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="text-muted-foreground">A status only counts when its quote is found in the candidate&apos;s own words.</p>
      </div>
    );
  }
  if (context.kind === "phrase") {
    const usedModel = context.source === "llm";
    return (
      <div className="space-y-2">
        <div className="grid gap-2 sm:grid-cols-2">
          <TextCard label="Reviewed template (what code chose)">{context.template ?? "—"}</TextCard>
          <TextCard
            label={usedModel ? "Asked: the model's wording" : "Asked: the template, model wording rejected"}
            tone={usedModel ? "good" : "warn"}
          >
            {context.asked}
          </TextCard>
        </div>
        {context.rejectedReason && <p className="text-warning">Rejected because: {context.rejectedReason}</p>}
      </div>
    );
  }
  return (
    <div className="grid gap-2 sm:grid-cols-2">
      <TextCard label="Claim taken word for word from the resume">{context.claim ? `“${context.claim}”` : "—"}</TextCard>
      <TextCard label="Question asked" tone="good">
        {context.question}
      </TextCard>
    </div>
  );
}

function TextCard({ label, tone, children }: { label: string; tone?: "good" | "warn"; children: ReactNode }) {
  return (
    <div
      className={cn(
        "rounded-md border p-2.5 leading-5",
        tone === "good" && "border-success/40 bg-success/5",
        tone === "warn" && "border-warning/40 bg-warning/5",
      )}
    >
      <p className="mb-1 text-[11px] font-medium uppercase tracking-wide text-muted-foreground">{label}</p>
      <p className="text-[13px]">{children}</p>
    </div>
  );
}

function Meta({ detail }: { detail: LLMCallDetail }) {
  const rows: [string, string | number | null | undefined][] = [
    ["Prompt version", detail.prompt_version],
    ["Output schema", detail.schema_name],
    ["Temperature", detail.request.temperature],
    ["Max tokens", detail.request.max_tokens?.toLocaleString()],
    ["Seed", detail.request.seed],
    ["Finish reason", detail.finish_reason],
    [
      "Time",
      `${secs(detail.latency_ms)}${detail.rate_limit_wait_ms ? ` (incl. ${secs(detail.rate_limit_wait_ms)} rate-limit wait)` : ""}`,
    ],
    ["Tokens", detail.prompt_tokens != null ? `${num(detail.prompt_tokens)} in · ${num(detail.completion_tokens)} out` : null],
    ["Called at", detail.created_at ? new Date(detail.created_at).toLocaleString() : null],
  ];
  return (
    <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1.5 border-t pt-2.5 text-[11px] sm:grid-cols-3">
      {rows
        .filter(([, value]) => value !== null && value !== undefined && value !== "")
        .map(([label, value]) => (
          <div key={label} className="min-w-0">
            <dt className="text-muted-foreground">{label}</dt>
            <dd className="truncate font-medium tabular" title={String(value)}>
              {String(value)}
            </dd>
          </div>
        ))}
    </dl>
  );
}

function ErrorBox({ children }: { children: ReactNode }) {
  return (
    <div className="flex gap-2 rounded-md border border-destructive/40 bg-destructive/5 px-2.5 py-2 leading-5 text-destructive">
      <AlertTriangle className="mt-0.5 size-3.5 shrink-0" />
      <p className="min-w-0 [overflow-wrap:anywhere]">{children}</p>
    </div>
  );
}

function Segmented<T extends string>({
  value,
  onChange,
  options,
  disabled,
}: {
  value: T;
  onChange: (value: T) => void;
  options: [T, string][];
  disabled?: boolean;
}) {
  return (
    <div className="inline-flex rounded-md border bg-background p-0.5" role="radiogroup" aria-label="Response view">
      {options.map(([option, label]) => (
        <button
          key={option}
          type="button"
          role="radio"
          aria-checked={value === option}
          disabled={disabled}
          onClick={() => onChange(option)}
          className={cn(
            "rounded px-2 py-0.5 text-[11px] font-medium transition-colors disabled:opacity-50",
            value === option ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground",
          )}
        >
          {label}
        </button>
      ))}
    </div>
  );
}

/* ------------------------------------------------------------------ code panel */

function CodePanel({
  title,
  text,
  language,
  toolbar,
}: {
  title: string;
  text: string;
  language: "json" | "text";
  toolbar?: ReactNode;
}) {
  const lines = useMemo(() => text.split("\n"), [text]);
  return (
    <div className="overflow-hidden rounded-md border bg-muted/30">
      <div className="flex flex-wrap items-center gap-2 border-b bg-muted/50 px-2.5 py-1.5">
        <span className="text-[11px] font-medium">{title}</span>
        <span className="text-[11px] text-muted-foreground tabular">
          {lines.length} {lines.length === 1 ? "line" : "lines"} · {size(text.length)}
        </span>
        <div className="ml-auto flex items-center gap-1.5">
          {toolbar}
          <CopyButton value={text} label="Copy" className="h-6 px-2 text-[11px] [&_svg]:size-3" />
        </div>
      </div>
      <div className="max-h-[26rem] overflow-auto py-2 font-mono text-[12px] leading-5">
        <table className="w-full border-collapse">
          <tbody>
            {lines.map((line, i) => (
              <tr key={i} className="align-top">
                <td className="w-px select-none whitespace-nowrap px-3 text-right text-muted-foreground/50 tabular" aria-hidden>
                  {i + 1}
                </td>
                <td className="whitespace-pre-wrap pr-3 [overflow-wrap:anywhere]">
                  {language === "json" ? highlightJson(line) : highlightPrompt(line)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

// One line of pretty-printed JSON. Strings never span lines in JSON.stringify output.
const JSON_TOKEN = /("(?:\\.|[^"\\])*")(\s*:)?|\b(true|false|null)\b|(-?\b\d+(?:\.\d+)?(?:[eE][+-]?\d+)?\b)/g;
// Signal statuses read at a glance in their meaning's colour.
const STATUS_TONE: Record<string, string> = {
  '"present"': "text-success",
  '"partial"': "text-warning",
  '"absent"': "text-muted-foreground",
};

function highlightJson(line: string): ReactNode[] {
  const out: ReactNode[] = [];
  let last = 0;
  for (const match of line.matchAll(JSON_TOKEN)) {
    const at = match.index ?? 0;
    const [whole, str, colon, literal, number] = match;
    if (at > last) out.push(line.slice(last, at));
    if (str !== undefined && colon !== undefined) {
      out.push(
        <span key={at} className="text-sky-700 dark:text-sky-300">
          {str}
        </span>,
        colon,
      );
    } else if (str !== undefined) {
      out.push(
        <span key={at} className={STATUS_TONE[str] ?? "text-emerald-700 dark:text-emerald-300"}>
          {str}
        </span>,
      );
    } else if (literal !== undefined) {
      out.push(
        <span key={at} className="text-violet-700 dark:text-violet-300">
          {literal}
        </span>,
      );
    } else if (number !== undefined) {
      out.push(
        <span key={at} className="text-amber-700 dark:text-amber-300">
          {number}
        </span>,
      );
    }
    last = at + whole.length;
  }
  if (last < line.length) out.push(line.slice(last));
  return out;
}

// Mark where untrusted data starts and ends inside a prompt.
const PROMPT_MARK = /(<\/?candidate_answer>|<\/?resume>|<\/?source>|\[(?:INTERVIEWER|CANDIDATE)\])/g;

function highlightPrompt(line: string): ReactNode[] {
  return line.split(PROMPT_MARK).map((part, i) =>
    i % 2 === 1 ? (
      <span key={i} className="rounded bg-sky-500/10 px-0.5 text-sky-700 dark:text-sky-300">
        {part}
      </span>
    ) : (
      part
    ),
  );
}

/* ------------------------------------------------------------------ usage */

export function UsageTooltipText({
  usage,
}: {
  usage: { calls: number; failed: number; prompt_tokens: number; completion_tokens: number; latency_ms: number; rate_limit_wait_ms: number };
}) {
  return (
    <span className="block space-y-0.5">
      <span className="block">
        {num(usage.prompt_tokens)} tokens in · {num(usage.completion_tokens)} out
      </span>
      <span className="block">
        {secs(usage.latency_ms)} of model time{usage.rate_limit_wait_ms ? `, incl. ${secs(usage.rate_limit_wait_ms)} rate-limit waits` : ""}
      </span>
      {usage.failed > 0 && <span className="block">{usage.failed} failed or invalid</span>}
    </span>
  );
}
