// A question set from one JD:  generate → review & select (≥20, every section) → signals → match resume → interview.

import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import { toast } from "sonner";
import {
  AlertTriangle,
  ArrowUpRight,
  Check,
  CheckCircle2,
  ChevronDown,
  Clock,
  FileText,
  FileUp,
  Loader2,
  Mic,
  Pencil,
  RotateCcw,
  ScanSearch,
  ShieldCheck,
  Sparkles,
  Target,
  Undo2,
  UserRound,
  WandSparkles,
  X,
} from "lucide-react";
import {
  api,
  ApiError,
  sets,
  type MatchResult,
  type MatchView,
  type QuestionSetView,
  type SessionView,
  type SetSection,
  type SetSuggestion,
} from "@/lib/api";
import { cn, humanize } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label, Skeleton, Textarea } from "@/components/ui/form-controls";
import { Progress, Select, SelectContent, SelectItem, SelectTrigger, SelectValue, Tabs, TabsContent, TabsList, TabsTrigger, Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/radix";
import { useDocumentTitle } from "@/components/chrome";
import { Crumbs } from "@/components/shell";
import { CopyButton, examUrl, voiceUrl } from "@/components/copy";
import { InfoButton } from "@/components/inspector";
import { KindBadge } from "@/components/status";

const EASE = [0.22, 1, 0.36, 1] as const;
const POLL_MS = 2000;
const money = (n: number) => (n < 0.01 ? `$${n.toFixed(4)}` : `$${n.toFixed(3)}`);

/* ================================================================== data */

function useQuestionSet(id: string) {
  const [qs, setQs] = useState<QuestionSetView | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(async () => {
    try {
      setQs(await sets.get(id));
      setError(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't load this question set.");
    }
  }, [id]);
  useEffect(() => {
    void load();
  }, [load]);
  const busy = qs?.status === "generating" || qs?.status === "preparing";
  useEffect(() => {
    if (!busy) return;
    const h = window.setInterval(() => document.visibilityState === "visible" && void load(), POLL_MS);
    return () => window.clearInterval(h);
  }, [busy, load]);
  return { qs, setQs, error, reload: load };
}

/* ================================================================== page */

export default function QuestionSetPage() {
  const { setId = "" } = useParams();
  const { qs, setQs, error, reload } = useQuestionSet(setId);
  useDocumentTitle(qs ? `${qs.title} · Question set` : "Question set");

  return (
    <div className="pb-24">
      <Crumbs className="mb-4" items={[{ label: "Dashboard", to: "/" }, { label: "Question sets", to: "/sets" }, { label: qs?.title ?? "…" }]} />
      <div>
        {error && !qs ? (
          <Card>
            <CardContent className="py-12 text-center text-sm text-muted-foreground">{error}</CardContent>
          </Card>
        ) : !qs ? (
          <div className="space-y-4">
            <Skeleton className="h-24 w-full" />
            <Skeleton className="h-96 w-full" />
          </div>
        ) : (
          <>
            <Header qs={qs} />
            <Steps qs={qs} />
            {(qs.status === "failed" || qs.stalled) && <Problem qs={qs} onRetry={async () => setQs(await sets.retry(qs.id))} />}
            {qs.status === "generating" && <Generating qs={qs} />}
            {qs.status === "review" && <Review qs={qs} setQs={setQs} />}
            {qs.status === "preparing" && <Preparing qs={qs} />}
            {qs.status === "ready" && <Ready qs={qs} onReopen={async () => setQs(await sets.reopen(qs.id))} />}
            {qs.status === "failed" && <SectionList qs={qs} readOnly />}
            <ModelLog qs={qs} onRefresh={reload} />
          </>
        )}
      </div>
    </div>
  );
}

/* ================================================================== header + steps */

function Header({ qs }: { qs: QuestionSetView }) {
  const [showJd, setShowJd] = useState(false);
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="text-2xl font-semibold tracking-tight">{qs.title}</h1>
          <p className="mt-1 flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
            <Badge variant="outline" className="capitalize">{qs.level}</Badge>
            <span>{qs.sections.length || "…"} sections</span>
            <span aria-hidden>·</span>
            <span>{qs.suggestions.length} suggested</span>
            <span aria-hidden>·</span>
            <button type="button" className="underline-offset-4 hover:underline" onClick={() => setShowJd((v) => !v)}>
              {showJd ? "Hide JD" : "Show JD"}
            </button>
          </p>
        </div>
        <Tooltip>
          <TooltipTrigger asChild>
            <span className="flex cursor-help items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs text-muted-foreground">
              <Sparkles className="size-3.5 text-violet-500" />
              {qs.llm_usage.calls} model calls · {(qs.llm_usage.prompt_tokens + qs.llm_usage.completion_tokens).toLocaleString()} tokens ·{" "}
              <b className="tabular text-foreground">{money(qs.llm_usage.usd)}</b>
              <InfoButton tag="qs-get" label="Question set API" />
            </span>
          </TooltipTrigger>
          <TooltipContent>Cost of generating this set so far (list prices).</TooltipContent>
        </Tooltip>
      </div>
      <AnimatePresence initial={false}>
        {showJd && (
          <motion.pre
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            className="max-h-72 overflow-auto whitespace-pre-wrap rounded-lg border bg-muted/30 p-3 text-xs leading-5"
          >
            {qs.jd_text}
          </motion.pre>
        )}
      </AnimatePresence>
    </div>
  );
}

const STEPS = [
  { key: "generating", label: "Suggest", icon: WandSparkles },
  { key: "review", label: "Review & select", icon: CheckCircle2 },
  { key: "preparing", label: "Scoring signals", icon: ScanSearch },
  { key: "ready", label: "Match & interview", icon: Target },
];

function Steps({ qs }: { qs: QuestionSetView }) {
  const phase = qs.status === "failed" ? (qs.progress.phase === "signals" ? "preparing" : qs.suggestions.length ? "review" : "generating") : qs.status;
  const current = STEPS.findIndex((s) => s.key === phase);
  return (
    <ol className="my-6 grid grid-cols-2 gap-2 sm:grid-cols-4">
      {STEPS.map((s, i) => {
        const Icon = s.icon;
        const state = i < current ? "done" : i === current ? "now" : "next";
        return (
          <li
            key={s.key}
            className={cn(
              "flex items-center gap-2 rounded-lg border px-3 py-2 text-sm",
              state === "now" && "border-foreground/30 bg-card shadow-sm",
              state === "next" && "text-muted-foreground",
            )}
          >
            <span
              className={cn(
                "grid size-6 place-items-center rounded-full text-xs",
                state === "done" ? "bg-success/15 text-success" : state === "now" ? "bg-primary text-primary-foreground" : "bg-muted",
              )}
            >
              {state === "done" ? <Check className="size-3.5" /> : <Icon className="size-3.5" />}
            </span>
            <span className="font-medium">{s.label}</span>
          </li>
        );
      })}
    </ol>
  );
}

function Problem({ qs, onRetry }: { qs: QuestionSetView; onRetry: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  return (
    <div role="alert" className="mb-6 flex flex-wrap items-center gap-3 rounded-xl border border-destructive/40 bg-destructive/5 p-4 text-sm">
      <AlertTriangle className="size-5 text-destructive" />
      <div className="min-w-0 flex-1">
        <p className="font-medium">{qs.stalled ? "This job seems to have stopped (no progress for 15 minutes)." : "The last step failed."}</p>
        <p className="text-muted-foreground">{qs.error ?? "The server may have restarted."} Finished work is kept.</p>
      </div>
      <InfoButton tag="qs-retry" />
      <Button
        variant="outline"
        size="sm"
        disabled={busy}
        onClick={async () => {
          setBusy(true);
          try {
            await onRetry();
          } catch (e) {
            toast.error(e instanceof ApiError ? e.message : "Retry failed");
          } finally {
            setBusy(false);
          }
        }}
      >
        {busy ? <Loader2 className="animate-spin" /> : <RotateCcw />} Retry
      </Button>
    </div>
  );
}

/* ================================================================== generating / preparing */

function ProgressCard({ title, message, done, total, children }: { title: string; message?: string; done: number; total: number; children?: ReactNode }) {
  return (
    <Card>
      <CardContent className="space-y-3 p-5">
        <div className="flex items-center gap-2 text-sm">
          <Loader2 className="size-4 animate-spin text-violet-500" />
          <span className="font-medium">{title}</span>
          <span className="text-muted-foreground">{message}</span>
          <span className="ml-auto tabular text-muted-foreground">
            {done} / {total || "…"}
          </span>
        </div>
        <Progress value={total ? (done / total) * 100 : 5} className="h-1.5" />
        {children}
      </CardContent>
    </Card>
  );
}

function Generating({ qs }: { qs: QuestionSetView }) {
  return (
    <div className="space-y-4">
      <ProgressCard title="Suggesting questions" message={qs.progress.message} done={qs.progress.done ?? 0} total={qs.sections.length}>
        {qs.sections.length > 0 && (
          <ul className="grid gap-2 pt-1 sm:grid-cols-2">
            {qs.sections.map((s) => (
              <li key={s.id} className="flex items-center gap-2 rounded-lg border px-3 py-2 text-sm">
                {s.total >= s.target ? <Check className="size-4 text-success" /> : <Clock className="size-4 text-muted-foreground" />}
                <span className="font-medium">{s.label}</span>
                <span className="ml-auto tabular text-xs text-muted-foreground">
                  {s.total}/{s.target}
                </span>
              </li>
            ))}
          </ul>
        )}
      </ProgressCard>
      <SectionList qs={qs} readOnly />
    </div>
  );
}

function Preparing({ qs }: { qs: QuestionSetView }) {
  return (
    <ProgressCard
      title="Writing scoring signals"
      message="so the follow-up engine knows what to listen for in each answer"
      done={qs.progress.done ?? 0}
      total={qs.progress.total ?? qs.selection.selected}
    />
  );
}

/* ================================================================== review */

type Filter = "all" | "selected" | "flagged";

function Review({ qs, setQs }: { qs: QuestionSetView; setQs: (q: QuestionSetView) => void }) {
  const [filter, setFilter] = useState<Filter>("all");
  const [approving, setApproving] = useState(false);
  const pending = useRef(new Set<string>());

  const patch = async (s: SetSuggestion, body: { selected?: boolean; text?: string }) => {
    const before = qs;
    // Optimistic: flip it now, reconcile with the server's counts.
    setQs({ ...qs, suggestions: qs.suggestions.map((x) => (x.id === s.id ? { ...x, ...body } : x)) });
    pending.current.add(s.id);
    try {
      const out = await sets.update(qs.id, s.id, body);
      setQs({
        ...qs,
        suggestions: qs.suggestions.map((x) => (x.id === s.id ? out.suggestion : x)),
        selection: out.selection,
        sections: out.sections,
      });
      return true;
    } catch (e) {
      setQs(before);
      toast.error(e instanceof ApiError ? e.message : "Couldn't save");
      return false;
    } finally {
      pending.current.delete(s.id);
    }
  };

  const approve = async () => {
    setApproving(true);
    try {
      setQs(await sets.approve(qs.id));
    } catch (e) {
      toast.error("Can't approve yet", { description: e instanceof ApiError ? e.message : undefined });
    } finally {
      setApproving(false);
    }
  };

  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <p className="mr-auto text-sm text-muted-foreground">
          Pick at least <b className="text-foreground">{qs.selection.min_selected}</b> questions, with at least one from every section. You can edit wording before approving.
        </p>
        <Tabs value={filter} onValueChange={(v) => setFilter(v as Filter)}>
          <TabsList className="h-8">
            <TabsTrigger value="all" className="text-xs">All {qs.suggestions.length}</TabsTrigger>
            <TabsTrigger value="selected" className="text-xs">Selected {qs.selection.selected}</TabsTrigger>
            <TabsTrigger value="flagged" className="text-xs">Flagged {qs.suggestions.filter((s) => s.warnings.length).length}</TabsTrigger>
          </TabsList>
        </Tabs>
      </div>
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[15rem_minmax(0,1fr)]">
        <SectionNav qs={qs} />
        <SectionList qs={qs} filter={filter} onPatch={patch} />
      </div>
      <SelectionBar qs={qs} approving={approving} onApprove={approve} />
    </>
  );
}

function SectionNav({ qs }: { qs: QuestionSetView }) {
  return (
    <nav aria-label="Sections" className="hidden lg:block">
      <ul className="sticky top-20 space-y-1.5">
        {qs.sections.map((s) => (
          <li key={s.id}>
            <a href={`#section-${s.id}`} className="block rounded-lg border bg-card px-3 py-2 text-sm transition-colors hover:bg-muted/60">
              <span className="flex items-center gap-2">
                <span className="truncate font-medium">{s.label}</span>
                <span className={cn("ml-auto tabular text-xs", s.selected ? "text-success" : "text-muted-foreground")}>
                  {s.selected}/{s.total}
                </span>
              </span>
              <span className="mt-1.5 block h-1 overflow-hidden rounded-full bg-muted">
                <span className="block h-full rounded-full bg-success" style={{ width: `${s.total ? (s.selected / s.total) * 100 : 0}%` }} />
              </span>
            </a>
          </li>
        ))}
      </ul>
    </nav>
  );
}

function SectionList({
  qs,
  filter = "all",
  onPatch,
  readOnly,
}: {
  qs: QuestionSetView;
  filter?: Filter;
  onPatch?: (s: SetSuggestion, body: { selected?: boolean; text?: string }) => Promise<boolean>;
  readOnly?: boolean;
}) {
  return (
    <div className="min-w-0 space-y-8">
      {qs.sections.map((section) => {
        const items = qs.suggestions
          .filter((s) => s.section_id === section.id)
          .filter((s) => (filter === "selected" ? s.selected : filter === "flagged" ? s.warnings.length > 0 : true));
        if (readOnly && items.length === 0) return null;
        return (
          <section key={section.id} id={`section-${section.id}`} className="scroll-mt-20 space-y-3">
            <SectionHeader section={section} />
            {items.length === 0 ? (
              <p className="rounded-lg border border-dashed p-4 text-sm text-muted-foreground">Nothing here for this filter.</p>
            ) : (
              <ul className="space-y-2">
                {items.map((s) => (
                  <li key={s.id}>
                    <SuggestionCard s={s} onPatch={onPatch} readOnly={readOnly} />
                  </li>
                ))}
              </ul>
            )}
          </section>
        );
      })}
    </div>
  );
}

function SectionHeader({ section }: { section: SetSection }) {
  return (
    <div className="space-y-1">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-base font-semibold">{section.label}</h2>
        {section.competency !== "other" && <Badge variant="outline">{humanize(section.competency)}</Badge>}
        <span className="text-xs text-muted-foreground">weight {section.weight}</span>
        <span className="ml-auto tabular text-xs text-muted-foreground">
          {section.selected} selected of {section.total}
        </span>
      </div>
      <p className="text-sm text-muted-foreground">{section.focus}</p>
      {section.jd_quote && (
        <p className="flex items-start gap-1.5 text-xs text-muted-foreground">
          {section.jd_quote_verified ? (
            <ShieldCheck className="mt-0.5 size-3.5 shrink-0 text-success" />
          ) : (
            <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-warning" />
          )}
          <span>
            JD: “{section.jd_quote}”{!section.jd_quote_verified && " (not found word for word in the JD)"}
          </span>
        </p>
      )}
    </div>
  );
}

function Difficulty({ value }: { value: number }) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span className="inline-flex cursor-help gap-0.5" aria-label={`Difficulty ${value} of 5`}>
          {[1, 2, 3, 4, 5].map((i) => (
            <span key={i} className={cn("size-1.5 rounded-full", i <= value ? "bg-foreground/70" : "bg-muted-foreground/25")} />
          ))}
        </span>
      </TooltipTrigger>
      <TooltipContent>Difficulty {value} of 5</TooltipContent>
    </Tooltip>
  );
}

function SuggestionCard({
  s,
  onPatch,
  readOnly,
}: {
  s: SetSuggestion;
  onPatch?: (s: SetSuggestion, body: { selected?: boolean; text?: string }) => Promise<boolean>;
  readOnly?: boolean;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(s.text);
  const [open, setOpen] = useState(false);
  return (
    <motion.div
      layout="position"
      initial={{ opacity: 0, y: 4 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.2, ease: EASE }}
      className={cn("flex gap-3 rounded-xl border bg-card p-3.5 transition-colors", s.selected && "border-success/50 bg-success/[0.04]")}
    >
      {!readOnly && (
        <button
          type="button"
          role="checkbox"
          aria-checked={s.selected}
          aria-label={s.selected ? "Unselect question" : "Select question"}
          onClick={() => void onPatch?.(s, { selected: !s.selected })}
          className={cn(
            "mt-0.5 grid size-5 shrink-0 place-items-center rounded-md border transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
            s.selected ? "border-success bg-success text-white" : "hover:border-foreground/40",
          )}
        >
          {s.selected && <Check className="size-3.5" />}
        </button>
      )}
      <div className="min-w-0 flex-1 space-y-2">
        {editing ? (
          <div className="space-y-2">
            <Textarea value={draft} onChange={(e) => setDraft(e.target.value)} className="min-h-20 text-sm" maxLength={900} autoFocus />
            <div className="flex gap-2">
              <Button
                size="sm"
                onClick={async () => {
                  if (await onPatch!(s, { text: draft })) setEditing(false);
                }}
                disabled={draft.trim().length < 10 || draft.trim() === s.text}
              >
                Save
              </Button>
              <Button size="sm" variant="ghost" onClick={() => (setDraft(s.text), setEditing(false))}>
                Cancel
              </Button>
            </div>
          </div>
        ) : (
          <p className="text-[15px] leading-6">{s.text}</p>
        )}
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 text-xs text-muted-foreground">
          <Badge variant="secondary" className="capitalize">{s.kind}</Badge>
          <Difficulty value={s.difficulty} />
          <span className="flex items-center gap-1">
            <Clock className="size-3" /> ~{s.minutes} min
          </span>
          {s.edited && <Badge variant="info">Edited</Badge>}
          {s.warnings.map((w) => (
            <Badge key={w} variant="warning" className="gap-1">
              <AlertTriangle className="size-3" /> {w}
            </Badge>
          ))}
          <button type="button" onClick={() => setOpen((o) => !o)} className="flex items-center gap-1 hover:text-foreground" aria-expanded={open}>
            <ChevronDown className={cn("size-3.5 transition-transform", open && "rotate-180")} /> Details
          </button>
          {!readOnly && !editing && (
            <button type="button" onClick={() => (setDraft(s.text), setEditing(true))} className="ml-auto flex items-center gap-1 hover:text-foreground">
              <Pencil className="size-3" /> Edit
            </button>
          )}
        </div>
        <AnimatePresence initial={false}>
          {open && (
            <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} className="overflow-hidden">
              <div className="space-y-2 rounded-lg bg-muted/40 p-3 text-xs leading-5">
                {s.jd_quote && (
                  <p className="flex gap-1.5">
                    {s.jd_quote_verified ? <ShieldCheck className="mt-0.5 size-3.5 shrink-0 text-success" /> : <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-warning" />}
                    <span>
                      <b>Tests the JD line:</b> “{s.jd_quote}”
                    </span>
                  </p>
                )}
                {s.answer_points.length > 0 && (
                  <div>
                    <b>A strong answer covers</b> <span className="text-muted-foreground">(for you, never shown to the candidate)</span>
                    <ul className="mt-1 list-disc space-y-0.5 pl-5">
                      {s.answer_points.map((p) => (
                        <li key={p}>{p}</li>
                      ))}
                    </ul>
                  </div>
                )}
                {s.edited && (
                  <p>
                    <b>Original wording:</b> {s.original_text}
                  </p>
                )}
                {s.tags.length > 0 && <p className="text-muted-foreground">Tags: {s.tags.join(", ")}</p>}
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </motion.div>
  );
}

function SelectionBar({ qs, approving, onApprove }: { qs: QuestionSetView; approving: boolean; onApprove: () => void }) {
  const { selected, min_selected, problems } = qs.selection;
  const covered = qs.sections.filter((s) => s.selected > 0).length;
  const minutes = qs.suggestions.filter((s) => s.selected).reduce((n, s) => n + s.minutes, 0);
  return (
    <div className="fixed inset-x-0 bottom-0 z-30 border-t bg-background/85 shadow-[0_-8px_24px_-12px_rgb(0_0_0/0.15)] backdrop-blur md:left-[var(--sidebar-w,0px)]">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-5 gap-y-2 px-4 py-3 sm:px-6">
        <div className="flex min-w-48 flex-1 items-center gap-3">
          <div className="w-32">
            <div className="flex justify-between text-xs">
              <span className="font-medium tabular">
                {selected} / {min_selected}
              </span>
              <span className="text-muted-foreground">selected</span>
            </div>
            <Progress value={Math.min(100, (selected / min_selected) * 100)} className="mt-1 h-1.5" />
          </div>
          <span className="text-xs text-muted-foreground">
            <b className={cn("tabular", covered === qs.sections.length ? "text-success" : "text-foreground")}>
              {covered}/{qs.sections.length}
            </b>{" "}
            sections · ~{minutes} min of material
          </span>
        </div>
        {problems.length > 0 && <p className="hidden text-xs text-warning md:block">{problems[0]}</p>}
        <div className="flex items-center gap-1">
          <InfoButton tag="qs-update" label="Last selection change" />
          <InfoButton tag="qs-approve" />
          <Button disabled={problems.length > 0 || approving} onClick={onApprove}>
            {approving ? <Loader2 className="animate-spin" /> : <CheckCircle2 />}
            Approve {selected} questions
          </Button>
        </div>
      </div>
    </div>
  );
}

/* ================================================================== ready: match + interview */

function Ready({ qs, onReopen }: { qs: QuestionSetView; onReopen: () => Promise<void> }) {
  const approved = qs.suggestions.filter((s) => s.selected);
  return (
    <Tabs defaultValue="interview">
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <TabsList>
          <TabsTrigger value="interview">
            <UserRound className="size-4" /> Interview a candidate
          </TabsTrigger>
          <TabsTrigger value="approved">
            <CheckCircle2 className="size-4" /> Approved questions ({qs.selection.ready_for_interview})
          </TabsTrigger>
        </TabsList>
        {qs.error && <p className="text-xs text-warning">{qs.error}</p>}
        <Button variant="ghost" size="sm" className="ml-auto" onClick={() => void onReopen()}>
          <Undo2 /> Reopen selection
        </Button>
      </div>
      <TabsContent value="interview">
        <MatchPanel qs={qs} />
      </TabsContent>
      <TabsContent value="approved" className="space-y-6">
        {qs.sections.map((section) => {
          const items = approved.filter((s) => s.section_id === section.id);
          if (!items.length) return null;
          return (
            <section key={section.id} className="space-y-3">
              <SectionHeader section={section} />
              <ul className="space-y-2">
                {items.map((s) => (
                  <li key={s.id}>
                    <ApprovedCard s={s} />
                  </li>
                ))}
              </ul>
            </section>
          );
        })}
      </TabsContent>
    </Tabs>
  );
}

function ApprovedCard({ s }: { s: SetSuggestion }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="rounded-xl border bg-card p-3.5">
      <p className="text-[15px] leading-6">{s.text}</p>
      <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <Badge variant="secondary" className="capitalize">{s.kind}</Badge>
        <Difficulty value={s.difficulty} />
        <span>~{s.minutes} min</span>
        {s.signal_status === "ok" ? (
          <button type="button" className="flex items-center gap-1 hover:text-foreground" onClick={() => setOpen((o) => !o)}>
            <ChevronDown className={cn("size-3.5 transition-transform", open && "rotate-180")} /> {s.signals?.length} scoring signals
          </button>
        ) : (
          <Badge variant="destructive">No signals: {s.signal_error ?? "skipped in interviews"}</Badge>
        )}
      </div>
      {open && s.signals && (
        <ul className="mt-3 space-y-2 border-t pt-3 text-xs">
          {s.signals.map((sig) => (
            <li key={sig.id} className="space-y-0.5">
              <span className="flex items-center gap-2">
                <KindBadge kind={sig.kind} /> <b>{humanize(sig.id)}</b>
              </span>
              <p className="text-muted-foreground">{sig.description}</p>
              {sig.probe && <p>Probe if missing: “{sig.probe}”</p>}
            </li>
          ))}
          {s.extend && <li className="text-muted-foreground">Extension if everything is covered: “{s.extend}”</li>}
        </ul>
      )}
    </div>
  );
}

const FIT_STYLE: Record<number, string> = {
  3: "bg-success/15 text-success",
  2: "bg-sky-500/10 text-sky-700 dark:text-sky-300",
  1: "bg-muted text-muted-foreground",
  0: "bg-muted text-muted-foreground/70",
};

function MatchPanel({ qs }: { qs: QuestionSetView }) {
  const [candidateId, setCandidateId] = useState("");
  const [resume, setResume] = useState("");
  const [count, setCount] = useState("5");
  const [matching, setMatching] = useState(false);
  const [match, setMatch] = useState<MatchView | null>(null);
  const [chosen, setChosen] = useState<string[]>([]);
  const [creating, setCreating] = useState(false);
  const [created, setCreated] = useState<SessionView | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);

  const useSample = async () => {
    const s = await api.samples().catch(() => null);
    if (!s) return;
    setResume(s.resume_text);
    setCandidateId(`${s.candidate_id}-${Date.now().toString(36).slice(-4)}`);
  };

  const run = async () => {
    setMatching(true);
    setCreated(null);
    try {
      const m = await sets.match(qs.id, { resume_text: resume.trim(), question_count: Number(count) });
      setMatch(m);
      setChosen(m.recommended);
    } catch (e) {
      toast.error("Couldn't match", { description: e instanceof ApiError ? e.message : undefined });
    } finally {
      setMatching(false);
    }
  };

  const create = async () => {
    setCreating(true);
    try {
      // Keep the interview order the recommendation used (section order, best fit first).
      const ordered = [...match!.recommended.filter((id) => chosen.includes(id)), ...chosen.filter((id) => !match!.recommended.includes(id))];
      setCreated(await sets.interview(qs.id, { candidate_id: candidateId.trim(), suggestion_ids: ordered, match_id: match!.match_id }));
    } catch (e) {
      toast.error("Couldn't create the interview", { description: e instanceof ApiError ? e.message : undefined });
    } finally {
      setCreating(false);
    }
  };

  const byId = useMemo(() => new Map(match?.results.map((r) => [r.suggestion_id, r]) ?? []), [match]);
  const minutes = chosen.reduce((n, id) => n + (byId.get(id)?.minutes ?? 0), 0);

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
      <Card className="self-start">
        <CardHeader className="pb-4">
          <CardTitle className="text-base">Candidate</CardTitle>
          <CardDescription>The model scores each approved question against this resume, and must quote the resume for any strong fit.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="space-y-2">
            <Label htmlFor="cand">Candidate ID</Label>
            <Input id="cand" value={candidateId} onChange={(e) => setCandidateId(e.target.value)} placeholder="e.g. cand-0142" maxLength={128} />
          </div>
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <Label htmlFor="resume">Resume</Label>
              <div className="flex gap-1">
                <Button type="button" variant="ghost" size="sm" className="h-7" onClick={() => fileInput.current?.click()}>
                  <FileUp /> Upload
                </Button>
                <Button type="button" variant="ghost" size="sm" className="-mr-2 h-7" onClick={() => void useSample()}>
                  <Sparkles /> Sample
                </Button>
              </div>
              <input
                ref={fileInput}
                type="file"
                accept=".pdf,.md,.txt"
                className="hidden"
                onChange={async (e) => {
                  const file = e.target.files?.[0];
                  e.target.value = "";
                  if (!file) return;
                  try {
                    setResume((await sets.extractText(file)).text);
                  } catch (err) {
                    toast.error("Couldn't read that file", { description: err instanceof ApiError ? err.message : undefined });
                  }
                }}
              />
            </div>
            <Textarea id="resume" value={resume} onChange={(e) => setResume(e.target.value)} className="min-h-48 text-[13px] leading-6" maxLength={20000} placeholder="Paste the resume text" />
          </div>
          <div className="flex items-end gap-3">
            <div className="w-36 space-y-2">
              <Label>Interview length</Label>
              <Select value={count} onValueChange={setCount}>
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {[3, 4, 5, 6, 7, 8, 10].map((n) => (
                    <SelectItem key={n} value={String(n)}>
                      {n} questions
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <Button className="flex-1" onClick={run} disabled={matching || resume.trim().length < 50}>
              {matching ? <Loader2 className="animate-spin" /> : <Target />} Match resume
            </Button>
            <InfoButton tag="qs-match" />
          </div>
        </CardContent>
      </Card>

      <div className="min-w-0 space-y-4">
        {!match ? (
          <div className="grid h-full min-h-64 place-items-center rounded-xl border border-dashed p-8 text-center text-sm text-muted-foreground">
            <div>
              <Target className="mx-auto mb-2 size-6" />
              {qs.selection.ready_for_interview} approved questions are waiting. Add a resume to rank them by fit.
            </div>
          </div>
        ) : (
          <>
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <b>Ranked by resume fit</b>
              <Badge variant={match.method === "llm" ? "violet" : "warning"}>{match.method === "llm" ? "Model + verified quotes" : "Keyword fallback"}</Badge>
              <span className="text-xs text-muted-foreground">
                {match.llm_usage.calls ? `${(match.llm_usage.latency_ms / 1000).toFixed(1)} s · ${money(match.llm_usage.usd)}` : ""}
              </span>
            </div>
            <ol className="space-y-2">
              {match.results.map((r, i) => (
                <MatchRow
                  key={r.suggestion_id}
                  r={r}
                  rank={i + 1}
                  recommended={match.recommended.includes(r.suggestion_id)}
                  checked={chosen.includes(r.suggestion_id)}
                  onToggle={() => setChosen((c) => (c.includes(r.suggestion_id) ? c.filter((x) => x !== r.suggestion_id) : [...c, r.suggestion_id]))}
                />
              ))}
            </ol>
          </>
        )}
      </div>

      {match && (
        <div className="fixed inset-x-0 bottom-0 z-30 border-t bg-background/85 shadow-[0_-8px_24px_-12px_rgb(0_0_0/0.15)] backdrop-blur md:left-[var(--sidebar-w,0px)]">
          <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-3 px-4 py-3 sm:px-6">
            <AnimatePresence mode="wait">
              {created ? (
                <motion.div key="done" initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="flex flex-1 flex-wrap items-center gap-2 text-sm">
                  <CheckCircle2 className="size-4 text-success" />
                  <span className="mr-auto">
                    Interview ready for <b>{created.candidate_id}</b> ({created.items.length} questions)
                  </span>
                  <CopyButton value={examUrl(created.session_id)} label="Text link" />
                  <Button variant="outline" size="sm" asChild>
                    <a href={voiceUrl(created.session_id)} target="_blank" rel="noreferrer">
                      <Mic /> Voice <ArrowUpRight />
                    </a>
                  </Button>
                  <Button size="sm" asChild>
                    <Link to={`/review/${created.session_id}`}>Watch live</Link>
                  </Button>
                  <Button variant="ghost" size="icon" className="size-8" onClick={() => setCreated(null)} aria-label="Close">
                    <X />
                  </Button>
                </motion.div>
              ) : (
                <motion.div key="go" initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="flex flex-1 flex-wrap items-center gap-3 text-sm">
                  <span className="mr-auto text-muted-foreground">
                    <b className="tabular text-foreground">{chosen.length}</b> questions · ~{minutes} min ·{" "}
                    {new Set(chosen.map((id) => byId.get(id)?.section_id)).size} sections
                  </span>
                  <InfoButton tag="qs-interview" />
                  <Button disabled={!chosen.length || !candidateId.trim() || creating || chosen.length > 12} onClick={create}>
                    {creating ? <Loader2 className="animate-spin" /> : <FileText />} Create interview
                  </Button>
                </motion.div>
              )}
            </AnimatePresence>
          </div>
        </div>
      )}
    </div>
  );
}

function MatchRow({ r, rank, recommended, checked, onToggle }: { r: MatchResult; rank: number; recommended: boolean; checked: boolean; onToggle: () => void }) {
  return (
    <li className={cn("flex gap-3 rounded-xl border bg-card p-3.5", checked && "border-success/50 bg-success/[0.04]")}>
      <button
        type="button"
        role="checkbox"
        aria-checked={checked}
        aria-label={checked ? "Remove from interview" : "Add to interview"}
        onClick={onToggle}
        className={cn(
          "mt-0.5 grid size-5 shrink-0 place-items-center rounded-md border transition-colors",
          checked ? "border-success bg-success text-white" : "hover:border-foreground/40",
        )}
      >
        {checked && <Check className="size-3.5" />}
      </button>
      <div className="min-w-0 flex-1 space-y-1.5">
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="tabular text-muted-foreground">#{rank}</span>
          <span className={cn("rounded-md px-2 py-0.5 font-medium", FIT_STYLE[r.score])}>
            {r.score}/3 · {r.label}
          </span>
          <span className="text-muted-foreground">{r.section_label}</span>
          {recommended && <Badge variant="outline">Recommended</Badge>}
          <span className="ml-auto text-muted-foreground">~{r.minutes} min</span>
        </div>
        <p className="text-sm leading-6">{r.text}</p>
        {r.resume_quote && (
          <p className="flex gap-1.5 text-xs text-muted-foreground">
            <ShieldCheck className="mt-0.5 size-3.5 shrink-0 text-success" /> Resume: “{r.resume_quote}”
          </p>
        )}
        {r.reason && <p className="text-xs text-muted-foreground">{r.reason}</p>}
      </div>
    </li>
  );
}

/* ================================================================== model call log */

const PURPOSE: Record<string, string> = {
  jd_analysis: "Plan sections from the JD",
  section_questions: "Write section questions",
  question_signals: "Write scoring signals",
};

function ModelLog({ qs, onRefresh }: { qs: QuestionSetView; onRefresh: () => void }) {
  if (!qs.llm_log.length) return null;
  return (
    <details className="group mt-10 rounded-xl border bg-card text-sm">
      <summary className="flex cursor-pointer items-center gap-2 px-4 py-3 font-medium">
        <Sparkles className="size-4 text-violet-500" /> Model calls for this set ({qs.llm_log.length})
        <span className="ml-2 text-xs font-normal text-muted-foreground">what each call returned and what code kept or dropped</span>
        <ChevronDown className="ml-auto size-4 transition-transform group-open:rotate-180" />
      </summary>
      <ol className="divide-y border-t">
        {qs.llm_log.map((e, i) => (
          <li key={i} className="space-y-1 px-4 py-2.5 text-xs">
            <div className="flex flex-wrap items-center gap-2">
              <b>{PURPOSE[e.purpose] ?? humanize(e.purpose)}</b>
              <Badge variant={e.status === "ok" ? "success" : "destructive"}>{e.status}</Badge>
              <span className="tabular text-muted-foreground">
                {(e.latency_ms / 1000).toFixed(1)} s · {(e.prompt_tokens ?? 0).toLocaleString()} → {(e.completion_tokens ?? 0).toLocaleString()} tokens
                {e.rate_limit_wait_ms ? ` · waited ${(e.rate_limit_wait_ms / 1000).toFixed(0)} s for rate limit` : ""}
              </span>
            </div>
            {e.notes.map((n) => (
              <p key={n} className="text-muted-foreground">
                → {n}
              </p>
            ))}
            {e.error && <p className="text-destructive">{e.error}</p>}
          </li>
        ))}
      </ol>
      <div className="border-t px-4 py-2 text-right">
        <Button variant="ghost" size="sm" onClick={onRefresh}>
          <RotateCcw /> Refresh
        </Button>
      </div>
    </details>
  );
}
