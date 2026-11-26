import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { useParams } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import {
  AlertTriangle,
  AudioLines,
  CircleDollarSign,
  Gauge,
  ChevronDown,
  CircleDashed,
  ExternalLink,
  FileText,
  GitBranch,
  Info,
  Quote,
  UserRound,
  Wand2,
} from "lucide-react";
import {
  api,
  ApiError,
  type ReviewItem,
  type ReviewTurn,
  type SessionCosts,
  type SessionView,
  type SignalKind,
  type CompareRow,
  type VoiceEvent,
} from "@/lib/api";
import { SttCompare } from "@/components/stt-compare";
import { LLMCalls, UsageTooltipText } from "@/components/llm-call";
import { cn, humanize, relativeTime } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/form-controls";
import { Tabs, TabsContent, TabsList, TabsTrigger, Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/radix";
import { useDocumentTitle } from "@/components/chrome";
import { Crumbs } from "@/components/shell";
import { CopyButton, examUrl, voiceUrl } from "@/components/copy";
import { KindBadge, SignalStatusBadge, StatusBadge, TurnKindBadge } from "@/components/status";

const EASE = [0.22, 1, 0.36, 1] as const;
const POLL_MS = 4000;

function useLiveSession(id: string) {
  const [session, setSession] = useState<SessionView | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const active = session?.status !== "completed";

  const load = useCallback(async () => {
    try {
      setSession(await api.session(id));
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError("Something went wrong.", 0));
    }
  }, [id]);

  useEffect(() => {
    void load();
  }, [load]);

  // Poll while the interview is running; pause in background tabs.
  useEffect(() => {
    if (!active) return;
    const tick = () => {
      if (document.visibilityState === "visible") void load();
    };
    const timer = window.setInterval(tick, POLL_MS);
    document.addEventListener("visibilitychange", tick);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", tick);
    };
  }, [active, load]);

  return { session, error, reload: load };
}

/** STT/TTS events for the session, refreshed whenever another answer lands. */
const VoiceContext = createContext<Map<string, VoiceEvent[]>>(new Map());

function useVoice(session: SessionView | null) {
  const [events, setEvents] = useState<VoiceEvent[]>([]);
  const [costs, setCosts] = useState<SessionCosts | null>(null);
  const answered = session?.items.reduce((n, i) => n + i.turns.filter((t) => t.answer).length, 0) ?? 0;
  const id = session?.session_id;
  useEffect(() => {
    if (!id) return;
    api.voiceEvents(id).then(setEvents).catch(() => {});
    api.costs(id).then(setCosts).catch(() => {});
  }, [id, answered]);
  const byTurn = useMemo(() => {
    const map = new Map<string, VoiceEvent[]>();
    for (const e of events) if (e.turn_id) map.set(e.turn_id, [...(map.get(e.turn_id) ?? []), e]);
    return map;
  }, [events]);
  return { byTurn, costs, hasVoice: events.length > 0 };
}

export default function ReviewPage() {
  const { sessionId = "" } = useParams();
  const { session, error, reload } = useLiveSession(sessionId);
  const voice = useVoice(session);
  useDocumentTitle(session ? `${session.candidate_id} · Review` : "Review");

  const activeItem = session?.items.find((i) => i.status === "active");
  const [tab, setTab] = useState<string | null>(null);
  const followedLive = useRef(true);

  // Follow the live question until the recruiter picks a tab themselves.
  useEffect(() => {
    if (!session) return;
    if (tab === null || (followedLive.current && activeItem && tab !== String(activeItem.position))) {
      setTab(String(activeItem?.position ?? session.items[0]?.position ?? 1));
    }
  }, [session, activeItem, tab]);

  return (
    <div>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <Crumbs items={[{ label: "Dashboard", to: "/" }, { label: "Interviews", to: "/interviews" }, { label: session?.candidate_id ?? "…" }]} />
        {session?.status === "active" && (
          <div className="ml-auto flex gap-2">
            <CopyButton value={examUrl(session.session_id)} label="Text link" />
            <CopyButton value={voiceUrl(session.session_id)} label="Voice link" />
          </div>
        )}
      </div>
      <div>

        {error && !session ? (
          <Card>
            <CardContent className="py-12 text-center">
              <p className="font-medium">{error.status === 404 ? "Interview not found" : "Couldn't load this interview"}</p>
              <p className="mt-1 text-sm text-muted-foreground">{error.message}</p>
              {error.status !== 404 && (
                <Button variant="outline" className="mt-4" onClick={() => void reload()}>
                  Try again
                </Button>
              )}
            </CardContent>
          </Card>
        ) : !session ? (
          <ReviewSkeleton />
        ) : (
          <>
            <SessionHeader session={session} />
            {voice.costs && (voice.hasVoice || voice.costs.llm.calls > 0) && <CostStrip costs={voice.costs} />}
            <PlanCard session={session} />

            <Tabs
              value={tab ?? undefined}
              onValueChange={(v) => {
                followedLive.current = activeItem ? v === String(activeItem.position) : false;
                setTab(v);
              }}
              className="mt-6"
            >
              <div className="-mx-4 overflow-x-auto px-4 sm:mx-0 sm:px-0">
                <TabsList>
                  {session.items.map((item) => (
                    <TabsTrigger key={item.position} value={String(item.position)}>
                      <ItemDot item={item} />
                      <span className="tabular">Q{item.position}</span>
                      <span className="hidden sm:inline">· {item.competency_label}</span>
                    </TabsTrigger>
                  ))}
                </TabsList>
              </div>
              <VoiceContext.Provider value={voice.byTurn}>
                {session.items.map((item) => (
                  <TabsContent key={item.position} value={String(item.position)}>
                    <ItemPanel item={item} live={session.status === "active"} />
                  </TabsContent>
                ))}
              </VoiceContext.Provider>
            </Tabs>

            <VersionsFooter versions={session.versions} />
          </>
        )}
      </div>
    </div>
  );
}

function ItemDot({ item }: { item: ReviewItem }) {
  return (
    <span
      aria-hidden
      className={cn(
        "size-1.5 rounded-full",
        item.status === "done" ? "bg-success" : item.status === "active" ? "animate-pulse bg-sky-500" : "bg-muted-foreground/30",
      )}
    />
  );
}

/* ------------------------------------------------------------------ header + plan */

function SessionHeader({ session }: { session: SessionView }) {
  const answered = session.items.reduce((n, i) => n + i.turns.filter((t) => t.answer).length, 0);
  return (
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="truncate text-2xl font-semibold tracking-tight">{session.candidate_id}</h1>
          <StatusBadge status={session.status} />
        </div>
        <p className="mt-1 text-sm text-muted-foreground">
          {session.job_title} · started{" "}
          <time dateTime={session.created_at} title={new Date(session.created_at).toLocaleString()}>
            {relativeTime(session.created_at)}
          </time>
          {session.completed_at && <> · finished {relativeTime(session.completed_at)}</>}
        </p>
      </div>
      <dl className="flex gap-6 text-sm">
        <Stat label="Questions" value={`${session.items.filter((i) => i.status === "done").length}/${session.items.length}`} />
        <Stat label="Answers" value={String(answered)} />
        <Stat
          label="Follow-ups"
          value={String(session.items.reduce((n, i) => n + i.turns.filter((t) => t.kind !== "main").length, 0))}
        />
        <Tooltip>
          <TooltipTrigger asChild>
            <div className="cursor-help rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring" tabIndex={0}>
              <dt className="text-xs text-muted-foreground underline decoration-dotted underline-offset-4">Model calls</dt>
              <dd className="mt-0.5 text-lg font-semibold tabular">
                {session.llm_usage.calls ? session.llm_usage.calls : "—"}
              </dd>
            </div>
          </TooltipTrigger>
          <TooltipContent side="bottom">
            {session.llm_usage.calls ? (
              <UsageTooltipText usage={session.llm_usage} />
            ) : (
              "No model calls were recorded for this interview."
            )}
          </TooltipContent>
        </Tooltip>
      </dl>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="mt-0.5 text-lg font-semibold tabular">{value}</dd>
    </div>
  );
}

function PlanCard({ session }: { session: SessionView }) {
  const [open, setOpen] = useState(false);
  const { blueprint } = session;
  return (
    <Card className="mt-6">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="flex w-full items-center justify-between gap-3 rounded-xl px-5 py-4 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <div>
          <p className="text-sm font-medium">Interview plan</p>
          <p className="text-xs text-muted-foreground">
            {blueprint.items.length} questions · {blueprint.excluded.length} excluded
            {blueprint.observed_competencies.length > 0 &&
              ` · ${blueprint.observed_competencies.map(humanize).join(", ")} observed throughout`}
          </p>
        </div>
        <ChevronDown className={cn("size-4 text-muted-foreground transition-transform", open && "rotate-180")} />
      </button>
      <AnimatePresence initial={false}>
        {open && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.25, ease: EASE }}
            className="overflow-hidden"
          >
            <div className="grid gap-6 border-t px-5 py-4 md:grid-cols-2">
              <div>
                <h3 className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Chosen</h3>
                <ol className="mt-2 space-y-3">
                  {blueprint.items.map((item, i) => (
                    <li key={item.ref} className="text-sm">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="font-medium tabular">{i + 1}.</span>
                        <span>{session.items[i]?.competency_label ?? humanize(item.competency)}</span>
                        <code className="rounded bg-muted px-1 py-0.5 text-[11px]">{item.ref}</code>
                      </div>
                      <p className="mt-1 text-xs leading-5 text-muted-foreground">{item.reason}</p>
                    </li>
                  ))}
                </ol>
              </div>
              <div>
                <h3 className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Excluded</h3>
                {blueprint.excluded.length ? (
                  <ul className="mt-2 space-y-2">
                    {blueprint.excluded.map((e) => (
                      <li key={e.ref} className="text-sm">
                        <code className="rounded bg-muted px-1 py-0.5 text-[11px]">{e.ref}</code>
                        <p className="mt-1 text-xs leading-5 text-muted-foreground">{e.reason}</p>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="mt-2 text-sm text-muted-foreground">Nothing was excluded.</p>
                )}
                {blueprint.notes.map((n) => (
                  <p key={n} className="mt-3 rounded-md bg-warning/10 px-3 py-2 text-xs text-warning">
                    {n}
                  </p>
                ))}
                {session.llm_calls.length > 0 && (
                  <div className="mt-4">
                    <h3 className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                      Model calls during planning
                    </h3>
                    <LLMCalls calls={session.llm_calls} className="mt-2" />
                  </div>
                )}
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </Card>
  );
}

/* ------------------------------------------------------------------ question panel */

function ItemPanel({ item, live }: { item: ReviewItem; live: boolean }) {
  const coverage = useMemo(() => {
    const core = item.signals.filter((s) => s.kind === "core");
    return {
      core: `${core.filter((s) => s.status === "present").length}/${core.length}`,
      prompted: item.signals.filter((s) => s.elicited === "prompted").length,
      redFlags: item.signals.filter((s) => s.kind === "red_flag" && s.status !== "absent").length,
    };
  }, [item.signals]);
  const kinds = useMemo(
    () => Object.fromEntries(item.signals.map((s) => [s.id, s.kind])) as Record<string, SignalKind>,
    [item.signals],
  );

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant={item.source === "resume_template" ? "violet" : item.source === "question_set" ? "info" : "secondary"}>
            {item.source === "resume_template" ? (
              <>
                <FileText className="size-3" /> Resume probe
              </>
            ) : item.source === "question_set" ? (
              "From JD question set"
            ) : (
              "Bank question"
            )}
          </Badge>
          <code className="rounded bg-muted px-1.5 py-0.5 text-[11px] text-muted-foreground">{item.ref}</code>
          <span className="text-xs text-muted-foreground">
            Core {coverage.core} · {coverage.prompted} prompted · {coverage.redFlags} red flag
            {coverage.redFlags === 1 ? "" : "s"}
          </span>
        </div>
        {item.claim_quote && (
          <blockquote className="mt-3 border-l-2 pl-3 text-sm italic text-muted-foreground">
            {item.source === "question_set" ? "Resume evidence for this pick" : "Resume claim"}: “{item.claim_quote}”
          </blockquote>
        )}
        {item.llm_calls.length > 0 && (
          <div className="mt-3">
            <p className="mb-1.5 text-[11px] font-medium uppercase tracking-wide text-muted-foreground">
              How this question was generated
            </p>
            <LLMCalls
              calls={item.llm_calls}
              context={{ kind: "resume", claim: item.claim_quote, question: item.question }}
            />
          </div>
        )}

        {item.turns.length === 0 ? (
          <div className="mt-6 grid place-items-center rounded-xl border border-dashed py-14 text-center">
            <CircleDashed className="size-6 text-muted-foreground/60" />
            <p className="mt-2 text-sm text-muted-foreground">Not reached yet.</p>
          </div>
        ) : (
          <ol className="mt-5 space-y-5">
            <AnimatePresence initial={false}>
              {item.turns.map((turn) => (
                <motion.li
                  key={turn.turn_index}
                  layout
                  initial={{ opacity: 0, y: 10 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.35, ease: EASE }}
                >
                  <TurnCard turn={turn} kinds={kinds} live={live && item.status === "active"} />
                </motion.li>
              ))}
            </AnimatePresence>
          </ol>
        )}
      </div>

      <SignalPanel item={item} />
    </div>
  );
}

function TurnCard({ turn, kinds, live }: { turn: ReviewTurn; kinds: Record<string, SignalKind>; live: boolean }) {
  const [showObs, setShowObs] = useState(false);
  // Phrasing wrote this turn's prompt; detection read this turn's answer.
  const phraseCalls = turn.llm_calls.filter((c) => c.purpose === "phrase_followup");
  const detectCalls = turn.llm_calls.filter((c) => c.purpose === "detect_signals");
  const phrasing = {
    verbatim: { label: "Verbatim", tip: "Asked exactly as written in the reviewed bank." },
    llm: { label: "Reworded", tip: "The model reworded a reviewed template; guardrails passed." },
    template: {
      label: "Template",
      tip: turn.phrasing_rejected_reason
        ? `Model wording rejected (${turn.phrasing_rejected_reason}); reviewed template used.`
        : "Reviewed template used as written.",
    },
  }[turn.phrasing_source];

  return (
    <div className="rounded-xl border bg-card">
      <div className="p-4">
        <div className="flex flex-wrap items-center gap-1.5">
          <TurnKindBadge kind={turn.kind} />
          {turn.target_signal_id && (
            <Badge variant="outline" className="font-normal">
              targets <span className="font-medium text-foreground">{humanize(turn.target_signal_id)}</span>
            </Badge>
          )}
          <Tooltip>
            <TooltipTrigger asChild>
              <span className="ml-auto inline-flex cursor-help items-center gap-1 text-[11px] text-muted-foreground">
                <Wand2 className="size-3" /> {phrasing.label}
              </span>
            </TooltipTrigger>
            <TooltipContent side="left">{phrasing.tip}</TooltipContent>
          </Tooltip>
        </div>
        <p className="mt-2.5 text-pretty text-[15px] font-medium leading-6">{turn.prompt}</p>
        {turn.decision_reason && turn.kind !== "main" && (
          <p className="mt-2 flex items-start gap-1.5 text-xs leading-5 text-muted-foreground">
            <GitBranch className="mt-0.5 size-3.5 shrink-0" />
            {turn.decision_reason}
          </p>
        )}
        <LLMCalls
          calls={phraseCalls}
          className="mt-3"
          context={{
            kind: "phrase",
            template: turn.template_text,
            asked: turn.prompt,
            source: turn.phrasing_source,
            rejectedReason: turn.phrasing_rejected_reason,
          }}
        />
      </div>

      <div className="border-t bg-muted/30 p-4">
        <p className="mb-1.5 flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wide text-muted-foreground">
          <UserRound className="size-3" /> Candidate
        </p>
        <VoiceEvidence turnId={turn.turn_id} />
        {turn.answer ? (
          <p className="whitespace-pre-wrap break-words text-sm leading-6">{turn.answer}</p>
        ) : live ? (
          <p className="flex items-center gap-2 text-sm text-muted-foreground">
            <span className="flex gap-1" aria-hidden>
              {[0, 1, 2].map((i) => (
                <motion.span
                  key={i}
                  className="size-1.5 rounded-full bg-muted-foreground/60"
                  animate={{ opacity: [0.3, 1, 0.3] }}
                  transition={{ duration: 1.2, repeat: Infinity, delay: i * 0.2 }}
                />
              ))}
            </span>
            Waiting for the candidate…
          </p>
        ) : (
          <p className="text-sm text-muted-foreground">No answer.</p>
        )}

        {detectCalls.length > 0 ? (
          <LLMCalls
            calls={detectCalls}
            className="mt-3"
            context={{ kind: "detect", observations: turn.observations, kinds }}
          />
        ) : turn.observations.length > 0 && (
          // Interviews recorded before the call log existed: the plain signal list.
          <div className="mt-3">
            <button
              type="button"
              onClick={() => setShowObs((v) => !v)}
              aria-expanded={showObs}
              className="flex items-center gap-1 text-xs font-medium text-muted-foreground hover:text-foreground"
            >
              <ChevronDown className={cn("size-3.5 transition-transform", !showObs && "-rotate-90")} />
              Signals detected after this answer
            </button>
            <AnimatePresence initial={false}>
              {showObs && (
                <motion.ul
                  className="overflow-hidden"
                  initial={{ height: 0, opacity: 0 }}
                  animate={{ height: "auto", opacity: 1 }}
                  exit={{ height: 0, opacity: 0 }}
                  transition={{ duration: 0.2, ease: EASE }}
                >
                  {turn.observations.map((o) => {
                    const downgraded = !o.verified && o.model_status !== "absent" && o.model_status !== "missing";
                    return (
                      <li key={o.signal_id} className="mt-2 text-xs leading-5">
                        <span className="font-medium">{humanize(o.signal_id)}</span>{" "}
                        <span className="text-muted-foreground">→ {o.status}</span>
                        {downgraded && (
                          <span className="ml-1 inline-flex items-center gap-1 text-warning">
                            <AlertTriangle className="size-3" /> model said “{o.model_status}” but its quote wasn&apos;t in the answer
                          </span>
                        )}
                        {o.verified && o.quote && <span className="block text-muted-foreground">“{o.quote}”</span>}
                      </li>
                    );
                  })}
                </motion.ul>
              )}
            </AnimatePresence>
          </div>
        )}
      </div>
    </div>
  );
}

function SignalPanel({ item }: { item: ReviewItem }) {
  return (
    <aside className="lg:sticky lg:top-20 lg:self-start">
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-sm">Signals</CardTitle>
          <p className="text-xs text-muted-foreground">Only verified quotes count. No quote, no credit.</p>
        </CardHeader>
        <CardContent className="space-y-2.5">
          {item.signals.map((s) => (
            <motion.div
              key={s.id}
              layout
              className={cn(
                "rounded-lg border p-3 transition-colors",
                s.kind === "red_flag" && s.status !== "absent" && "border-destructive/40 bg-destructive/5",
              )}
            >
              <div className="flex flex-wrap items-center gap-1.5">
                <KindBadge kind={s.kind} />
                <AnimatePresence mode="wait" initial={false}>
                  <motion.span
                    key={s.status}
                    initial={{ opacity: 0, scale: 0.85 }}
                    animate={{ opacity: 1, scale: 1 }}
                    exit={{ opacity: 0, scale: 0.85 }}
                    transition={{ duration: 0.2 }}
                  >
                    <SignalStatusBadge status={s.status} kind={s.kind} />
                  </motion.span>
                </AnimatePresence>
                {s.elicited === "prompted" && (
                  <Tooltip>
                    <TooltipTrigger asChild>
                      <Badge variant="warning" className="cursor-help">
                        Prompted
                      </Badge>
                    </TooltipTrigger>
                    <TooltipContent>Shown only after a follow-up targeted it. This caps the rubric level.</TooltipContent>
                  </Tooltip>
                )}
              </div>
              <p className="mt-2 text-sm font-medium capitalize">{humanize(s.id)}</p>
              {s.quote && (
                <p className="mt-1 flex gap-1.5 text-xs leading-5 text-muted-foreground">
                  <Quote className="mt-0.5 size-3 shrink-0" />
                  <span>{s.quote}</span>
                </p>
              )}
            </motion.div>
          ))}
        </CardContent>
      </Card>
    </aside>
  );
}

/* ------------------------------------------------------------------ misc */

function VersionsFooter({ versions }: { versions: Record<string, string> }) {
  return (
    <div className="mt-10 flex items-center gap-2 border-t pt-4 text-xs text-muted-foreground">
      <Tooltip>
        <TooltipTrigger asChild>
          <span className="inline-flex cursor-help items-center gap-1">
            <Info className="size-3.5" /> Reproducibility
          </span>
        </TooltipTrigger>
        <TooltipContent side="top" className="max-w-sm">
          <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5">
            {Object.entries(versions).map(([k, v]) => (
              <div key={k} className="contents">
                <dt className="opacity-70">{humanize(k)}</dt>
                <dd className="font-mono">{v}</dd>
              </div>
            ))}
          </dl>
        </TooltipContent>
      </Tooltip>
      <span aria-hidden>·</span>
      <span>Model: {versions.model}</span>
      <span className="ml-auto hidden items-center gap-1 sm:inline-flex">
        <ExternalLink className="size-3" /> Decision support only; a person makes the hiring decision.
      </span>
    </div>
  );
}

function ReviewSkeleton() {
  return (
    <div className="space-y-4" aria-busy="true" aria-label="Loading interview">
      <Skeleton className="h-8 w-56" />
      <Skeleton className="h-4 w-72" />
      <Skeleton className="h-16 w-full rounded-xl" />
      <div className="grid gap-6 lg:grid-cols-[1fr_340px]">
        <Skeleton className="h-64 w-full rounded-xl" />
        <Skeleton className="h-64 w-full rounded-xl" />
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ voice */

const money = (n: number) => (n < 0.01 ? `$${n.toFixed(4)}` : `$${n.toFixed(3)}`);

function CostStrip({ costs }: { costs: SessionCosts }) {
  const parts = [
    { label: "Speech-to-text", value: costs.stt.usd, hint: `${costs.stt.units.toFixed(0)} s` },
    { label: "Text-to-speech", value: costs.tts.usd, hint: `${Math.round(costs.tts.units).toLocaleString()} chars` },
    { label: "LLM", value: costs.llm.usd, hint: `${(costs.llm.prompt_tokens + costs.llm.completion_tokens).toLocaleString()} tokens` },
  ];
  return (
    <div className="mt-4 flex flex-wrap items-center gap-x-5 gap-y-2 rounded-xl border bg-card px-4 py-3 text-sm">
      <span className="flex items-center gap-1.5 font-medium">
        <CircleDollarSign className="size-4 text-success" /> {money(costs.total_usd)}
        <span className="text-xs font-normal text-muted-foreground">≈ ₹{(costs.total_usd * costs.inr_per_usd).toFixed(2)}</span>
      </span>
      {parts.map((p) => (
        <span key={p.label} className="text-xs text-muted-foreground">
          {p.label} <b className="tabular text-foreground">{money(p.value)}</b> · {p.hint}
        </span>
      ))}
      <span className="ml-auto text-[11px] text-muted-foreground">Budget {money(costs.budget_usd)} · list prices</span>
    </div>
  );
}

function VoiceEvidence({ turnId }: { turnId: string }) {
  const events = useContext(VoiceContext).get(turnId) ?? [];
  const [comparing, setComparing] = useState(false);
  const stt = events.filter((e) => e.kind === "stt" && e.status === "ok");
  const takes = stt.filter((e) => e.purpose === "answer");
  const used = stt.find((e) => e.used_for_answer);
  // The candidate's own recording that the comparison (if any) was run on.
  const source = takes.find((e) => e.audio_url === used?.audio_url) ?? takes.at(-1);
  const compared = stt.filter((e) => e.purpose === "compare" && e.audio_url === source?.audio_url);
  const initialRows: CompareRow[] = source
    ? [source, ...compared].map((e) => ({
        event_id: e.id, provider: e.provider, label: e.provider, model: e.model, is_original: e.id === source.id,
        status: e.status, error: e.error, text: e.text ?? "", latency_ms: e.latency_ms, cost_usd: e.cost_usd,
      }))
    : [];
  if (!takes.length) return null;
  const edited = used?.edit_ratio ?? 0;
  return (
    <div className="mb-2.5 space-y-2 rounded-lg border bg-background/70 p-2.5 text-xs">
      <div className="flex flex-wrap items-center gap-1.5">
        <Badge variant="violet" className="gap-1">
          <AudioLines className="size-3" /> Spoken
        </Badge>
        {used && (
          <span className="text-muted-foreground">
            {used.provider} · {used.units.toFixed(1)} s · {(used.latency_ms / 1000).toFixed(1)} s to transcribe
          </span>
        )}
        {used && (
          <Tooltip>
            <TooltipTrigger asChild>
              <span className="cursor-help">
                <Badge variant={edited > 0.3 ? "warning" : edited > 0 ? "outline" : "success"}>
                  {edited === 0 ? "Sent as transcribed" : `${Math.round(edited * 100)}% edited`}
                </Badge>
              </span>
            </TooltipTrigger>
            <TooltipContent>Share of words changed between the transcript and the submitted answer.</TooltipContent>
          </Tooltip>
        )}
        {takes.length > 1 && <span className="text-muted-foreground">{takes.length} takes recorded</span>}
        {used && used.purpose === "compare" && <Badge variant="info">picked from vendor comparison</Badge>}
        {source?.audio_url && (
          <Button variant="ghost" size="sm" className="ml-auto h-6 px-2 text-xs" onClick={() => setComparing((v) => !v)}>
            <Gauge className="size-3.5" /> {comparing ? "Hide" : compared.length ? `Vendor comparison (${compared.length + 1})` : "Compare vendors"}
          </Button>
        )}
        {!used && <span className="text-muted-foreground">transcribed, not sent yet</span>}
      </div>
      {used?.audio_url && <audio controls preload="none" src={used.audio_url} className="h-8 w-full" />}
      {comparing && source && <SttCompare sourceEventId={source.id} initial={initialRows} audioUrl={source.audio_url} />}
      {used && edited > 0 && used.text && (
        <details>
          <summary className="cursor-pointer text-muted-foreground">Raw transcript (before the candidate's edits)</summary>
          <p className="mt-1 whitespace-pre-wrap text-muted-foreground">{used.text}</p>
        </details>
      )}
    </div>
  );
}
