import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { useParams } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import { toast } from "sonner";
import {
  ArrowRight,
  Check,
  ChevronDown,
  Clock,
  CornerDownRight,
  Layers,
  Loader2,
  Lock,
  MessageSquareText,
  Save,
  ShieldCheck,
  UserRound,
} from "lucide-react";
import { api, ApiError, type ExamState, type ThreadTurn } from "@/lib/api";
import { cn, countWords, formatClock, isMac } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Kbd, Skeleton } from "@/components/ui/form-controls";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/radix";
import { Mark, TopBar, useDocumentTitle } from "@/components/chrome";
import { TextGenerate } from "@/components/text-generate";
import { AnswerModeSwitch } from "@/components/mode-switch";

const EASE = [0.22, 1, 0.36, 1] as const;
const SHORT_ANSWER_WORDS = 8;

/* ------------------------------------------------------------------ storage */

const store = {
  get(key: string) {
    try {
      return localStorage.getItem(key) ?? "";
    } catch {
      return "";
    }
  },
  set(key: string, value: string) {
    try {
      if (value) localStorage.setItem(key, value);
      else localStorage.removeItem(key);
    } catch {
      /* storage unavailable: drafts just won't persist */
    }
  },
  clearPrefix(prefix: string) {
    try {
      Object.keys(localStorage)
        .filter((k) => k.startsWith(prefix))
        .forEach((k) => localStorage.removeItem(k));
    } catch {
      /* ignore */
    }
  },
};

/** Autosaved draft for one specific prompt (question or follow-up). */
function useDraft(key: string) {
  const [state, setState] = useState(() => ({ key, value: store.get(key) }));
  const [savedAt, setSavedAt] = useState<number | null>(null);

  // A new prompt means a new draft slot: switch synchronously during render so
  // the previous answer never flashes or gets written into the wrong slot.
  if (state.key !== key) {
    setState({ key, value: store.get(key) });
    setSavedAt(null);
  }

  useEffect(() => {
    const handle = window.setTimeout(() => {
      store.set(state.key, state.value);
      setSavedAt(state.value ? Date.now() : null);
    }, 400);
    return () => window.clearTimeout(handle);
  }, [state]);

  return {
    value: state.key === key ? state.value : store.get(key),
    setValue: (value: string) => setState({ key, value }),
    savedAt,
    clear: () => store.set(key, ""),
  };
}

/* ------------------------------------------------------------------ data */

function useExam(sessionId: string) {
  const [state, setState] = useState<ExamState | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  // Server clock minus client clock, so timers are right even if the laptop clock is off.
  const [offset, setOffset] = useState(0);

  const accept = useCallback((next: ExamState) => {
    setOffset(Date.parse(next.server_time) - Date.now());
    setState(next);
    setError(null);
  }, []);

  const refresh = useCallback(async () => {
    try {
      accept(await api.exam(sessionId));
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError("Something went wrong.", 0));
    }
  }, [sessionId, accept]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return { state, error, offset, accept, refresh };
}

/* ------------------------------------------------------------------ page */

export default function ExamPage() {
  const { sessionId = "" } = useParams();
  const { state, error, offset, accept, refresh } = useExam(sessionId);
  const startedKey = `exam-started:${sessionId}`;
  const [started, setStarted] = useState(() => store.get(startedKey) === "1");

  useDocumentTitle(
    state?.status === "completed"
      ? "Interview complete"
      : state?.current
        ? `Question ${state.current.position} of ${state.total_questions} · Interview`
        : "Interview",
  );

  const resumed = !!state && (state.completed_questions > 0 || (state.current?.thread.length ?? 0) > 0);
  const showWelcome = !!state && state.status === "active" && !started && !resumed;

  const begin = () => {
    store.set(startedKey, "1");
    setStarted(true);
  };

  return (
    <div className="flex min-h-dvh flex-col">
      <ExamHeader state={state} offset={offset} showProgress={!!state && !showWelcome} />
      <main className="flex-1">
        {error && !state ? (
          <InvalidLink error={error} onRetry={refresh} />
        ) : !state ? (
          <ExamSkeleton />
        ) : state.status === "completed" ? (
          <Completed state={state} />
        ) : showWelcome ? (
          <Welcome state={state} onBegin={begin} />
        ) : (
          <QuestionFlow state={state} sessionId={sessionId} onState={accept} onConflict={refresh} />
        )}
      </main>
      <footer className="border-t py-4 text-center text-xs text-muted-foreground">
        AI helps choose follow-up questions. A person reviews your answers and makes every decision.
      </footer>
    </div>
  );
}

/* ------------------------------------------------------------------ header */

function ExamHeader({ state, offset, showProgress }: { state: ExamState | null; offset: number; showProgress: boolean }) {
  const current = state?.current;
  const total = state?.total_questions ?? 0;
  const done = state?.status === "completed" ? total : (state?.completed_questions ?? 0);

  return (
    <TopBar
      left={
        <>
          <Mark />
          <div className="min-w-0 leading-tight">
            <p className="truncate text-sm font-semibold tracking-tight">{state?.job_title ?? "Interview"}</p>
            <p className="hidden text-xs text-muted-foreground sm:block">Technical interview</p>
          </div>
        </>
      }
      center={
        showProgress && total > 0 ? (
          <SegmentedProgress total={total} done={done} current={current?.position ?? null} />
        ) : undefined
      }
      mobileBelow={
        showProgress && total > 0 ? (
          <SegmentedProgress total={total} done={done} current={current?.position ?? null} compact />
        ) : undefined
      }
      right={
        showProgress && current ? (
          <QuestionTimer startedAt={current.question_started_at} offset={offset} suggested={current.suggested_minutes} />
        ) : undefined
      }
    />
  );
}

function SegmentedProgress({
  total,
  done,
  current,
  compact = false,
}: {
  total: number;
  done: number;
  current: number | null;
  compact?: boolean;
}) {
  const label = current ? `Question ${current} of ${total}` : `${done} of ${total} complete`;
  return (
    <div className={cn("flex w-full flex-col gap-1.5", compact ? "items-start" : "max-w-xs items-center")}>
      {/* Only the desktop copy announces changes, so screen readers don't hear it twice. */}
      <p className="text-xs font-medium text-muted-foreground tabular" aria-live={compact ? undefined : "polite"}>
        {label}
      </p>
      <div
        className="flex w-full gap-1"
        role="progressbar"
        aria-label="Interview progress"
        aria-valuemin={0}
        aria-valuemax={total}
        aria-valuenow={done}
      >
        {Array.from({ length: total }, (_, i) => {
          const position = i + 1;
          const isDone = position <= done;
          const isCurrent = position === current;
          return (
            <div key={position} className="relative h-1 flex-1 overflow-hidden rounded-full bg-primary/10">
              <motion.div
                className="absolute inset-y-0 left-0 rounded-full bg-primary"
                initial={false}
                animate={{ width: isDone ? "100%" : isCurrent ? "35%" : "0%", opacity: isCurrent ? 0.55 : 1 }}
                transition={{ duration: 0.6, ease: EASE }}
              />
            </div>
          );
        })}
      </div>
    </div>
  );
}

function QuestionTimer({ startedAt, offset, suggested }: { startedAt: string; offset: number; suggested: number | null }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, []);
  const elapsed = (now + offset - Date.parse(startedAt)) / 1000;
  const over = suggested ? elapsed > suggested * 60 : false;

  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <div
          className={cn(
            "flex h-8 items-center gap-1.5 rounded-md border px-2.5 text-xs font-medium tabular transition-colors",
            over ? "border-warning/40 bg-warning/10 text-warning" : "text-muted-foreground",
          )}
          // The tooltip carries the meaning; the ticking value would be noisy for screen readers.
          aria-label={`Time on this question: ${Math.floor(elapsed / 60)} minutes`}
        >
          <Clock className="size-3.5" />
          <span>{formatClock(elapsed)}</span>
          {suggested ? <span className="hidden text-muted-foreground/80 sm:inline">/ ~{suggested} min</span> : null}
        </div>
      </TooltipTrigger>
      <TooltipContent side="bottom">
        {over
          ? "Past the suggested time. Take what you need; it's a guide, not a limit."
          : `Suggested about ${suggested ?? "?"} minutes for this question, including follow-ups. There's no hard limit.`}
      </TooltipContent>
    </Tooltip>
  );
}

/* ------------------------------------------------------------------ welcome */

function Welcome({ state, onBegin }: { state: ExamState; onBegin: () => void }) {
  const beginRef = useRef<HTMLButtonElement>(null);
  useEffect(() => beginRef.current?.focus({ preventScroll: true }), []);

  const facts = [
    { icon: Layers, label: `${state.total_questions} questions` },
    { icon: Clock, label: `About ${state.suggested_total_minutes} min` },
    { icon: MessageSquareText, label: "Typed answers" },
  ];
  const rules = [
    { icon: CornerDownRight, text: "Each question can have a few follow-ups that build on what you wrote. That's normal and expected." },
    { icon: Clock, text: "The timer is a guide, not a limit. Take the time you need to explain your thinking." },
    { icon: Save, text: "Your draft saves automatically on this device, so a refresh won't lose your work." },
    { icon: Lock, text: "Once you submit an answer you move on. You can't go back to an earlier question." },
  ];

  return (
    <section className="relative isolate overflow-hidden">
      <div aria-hidden className="absolute inset-0 -z-10 bg-dot-grid mask-fade-b" />
      <motion.div
        className="mx-auto max-w-2xl px-4 pb-16 pt-12 sm:px-6 sm:pt-20"
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.5, ease: EASE }}
      >
        <Badge variant="outline" className="bg-background">
          <ShieldCheck className="size-3" /> Before you start
        </Badge>
        <h1 className="mt-4 text-balance text-3xl font-semibold tracking-tight sm:text-4xl">
          Welcome to your interview for {state.job_title}
        </h1>
        <p className="mt-3 text-pretty text-[15px] leading-7 text-muted-foreground">
          You&apos;ll answer a few questions in writing, the way you&apos;d explain things to a colleague. We care about
          how you reason, so walk us through your thinking, not just the final answer.
        </p>

        <ul className="mt-6 flex flex-wrap gap-2">
          {facts.map(({ icon: Icon, label }) => (
            <li key={label} className="flex items-center gap-1.5 rounded-full border bg-background px-3 py-1 text-sm">
              <Icon className="size-3.5 text-muted-foreground" />
              {label}
            </li>
          ))}
        </ul>

        <div className="mt-6">
          <AnswerModeSwitch sessionId={state.session_id} current="text" />
        </div>

        <div className="mt-8 rounded-xl border bg-card p-5 shadow-sm sm:p-6">
          <h2 className="text-sm font-semibold">How it works</h2>
          <ul className="mt-4 space-y-4">
            {rules.map(({ icon: Icon, text }, i) => (
              <motion.li
                key={text}
                className="flex gap-3 text-sm leading-6"
                initial={{ opacity: 0, x: -6 }}
                animate={{ opacity: 1, x: 0 }}
                transition={{ delay: 0.15 + i * 0.06, duration: 0.35, ease: EASE }}
              >
                <span className="mt-0.5 grid size-6 shrink-0 place-items-center rounded-md bg-muted text-muted-foreground">
                  <Icon className="size-3.5" />
                </span>
                <span className="text-pretty text-muted-foreground">{text}</span>
              </motion.li>
            ))}
          </ul>
        </div>

        <div className="mt-8 flex flex-col-reverse items-stretch gap-3 sm:flex-row sm:items-center sm:justify-between">
          <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <UserRound className="size-3.5" />A person reviews every interview. No decision is made automatically.
          </p>
          <Button ref={beginRef} size="lg" onClick={onBegin} className="group">
            Begin interview
            <ArrowRight className="transition-transform group-hover:translate-x-0.5" />
          </Button>
        </div>
      </motion.div>
    </section>
  );
}

/* ------------------------------------------------------------------ question flow */

function QuestionFlow({
  state,
  sessionId,
  onState,
  onConflict,
}: {
  state: ExamState;
  sessionId: string;
  onState: (s: ExamState) => void;
  onConflict: () => void;
}) {
  const current = state.current!;
  const draftKey = `draft:${sessionId}:${current.position}:${current.turn_index}`;
  const draft = useDraft(draftKey);
  const [pending, setPending] = useState<string | null>(null);
  const [confirmShort, setConfirmShort] = useState(false);
  const [hint, setHint] = useState<string | null>(null);
  const busy = useRef(false);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const topRef = useRef<HTMLDivElement>(null);
  const promptRef = useRef<HTMLDivElement>(null);
  const firstRender = useRef(true);

  const words = countWords(draft.value);
  const chars = draft.value.length;
  const max = state.max_answer_chars;

  // Reset per-prompt UI state and bring the new prompt into view. A new main
  // question starts at the top of the page; a follow-up scrolls to the prompt
  // itself, because the thread above it grows with every turn (on a phone the
  // new question would otherwise sit below the fold).
  useEffect(() => {
    setConfirmShort(false);
    setHint(null);
    const behavior: ScrollBehavior = matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
    if (!firstRender.current) {
      if (current.kind === "follow_up") {
        window.setTimeout(() => promptRef.current?.scrollIntoView({ behavior, block: "start" }), 60);
      } else {
        window.scrollTo({ top: 0, behavior });
      }
    } else if (current.kind === "follow_up" && current.thread.length > 1) {
      // Resuming mid-question (e.g. after a refresh): land on the open prompt.
      promptRef.current?.scrollIntoView({ block: "start" });
    }
    firstRender.current = false;
    const t = window.setTimeout(() => textareaRef.current?.focus({ preventScroll: true }), 450);
    return () => window.clearTimeout(t);
  }, [draftKey]);

  // Auto-grow the answer box with its content (capped; it scrolls after that).
  useLayoutEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, Math.round(window.innerHeight * 0.55))}px`;
  }, [draft.value, pending]);

  const submit = async () => {
    if (busy.current) return;
    const text = draft.value.trim();
    if (!text) {
      setHint("Write your answer before submitting.");
      textareaRef.current?.focus();
      return;
    }
    if (words < SHORT_ANSWER_WORDS && !confirmShort) {
      setConfirmShort(true);
      setHint("That's quite short. Add more detail if you can, or submit again to send it as it is.");
      return;
    }
    busy.current = true;
    setHint(null);
    setPending(text);
    try {
      const next = await api.answer(sessionId, text);
      draft.clear();
      if (next.status === "completed") store.clearPrefix(`draft:${sessionId}:`);
      onState(next);
    } catch (e) {
      const err = e instanceof ApiError ? e : new ApiError("Something went wrong.", 0);
      if (err.status === 409) onConflict();
      toast.error("Your answer wasn't submitted", { description: `${err.message} Your text is still in the box.` });
    } finally {
      busy.current = false;
      setPending(null);
    }
  };

  const onKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
      e.preventDefault();
      void submit();
    }
  };

  const nearLimit = chars > max * 0.9;

  return (
    <div ref={topRef} className="mx-auto max-w-2xl scroll-mt-20 px-4 pb-24 pt-8 sm:px-6 sm:pt-12">
      <AnimatePresence mode="wait" initial={false}>
        <motion.div
          key={current.position}
          initial={{ opacity: 0, x: 24 }}
          animate={{ opacity: 1, x: 0 }}
          exit={{ opacity: 0, x: -24 }}
          transition={{ duration: 0.35, ease: EASE }}
        >
          {/* Topic line */}
          <div className="flex items-center gap-2 text-xs font-medium text-muted-foreground">
            <span className="tabular">Question {current.position}</span>
            <span aria-hidden>·</span>
            <span>{current.topic}</span>
          </div>

          <Thread turns={current.thread} />

          {/* Prompt / thinking */}
          {/* scroll-margin clears the sticky header (+ the progress strip on phones). */}
          <div ref={promptRef} className="mt-5 scroll-mt-32 md:scroll-mt-20" aria-live="polite">
            <AnimatePresence mode="wait" initial={false}>
              {pending ? (
                <motion.div key="pending" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
                  <SubmittedAnswer text={pending} />
                  <Thinking />
                </motion.div>
              ) : (
                <motion.div
                  key={`${current.position}-${current.turn_index}`}
                  initial={{ opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, y: -8 }}
                  transition={{ duration: 0.3, ease: EASE }}
                >
                  {current.kind === "follow_up" && (
                    <Badge variant="secondary" className="mb-3">
                      <CornerDownRight className="size-3" /> Follow-up
                    </Badge>
                  )}
                  <h1 className="sr-only">{current.kind === "follow_up" ? "Follow-up question" : "Question"}</h1>
                  <TextGenerate
                    key={`${current.position}-${current.turn_index}`}
                    text={current.prompt}
                    className="text-pretty text-xl font-semibold leading-snug tracking-tight sm:text-[22px]"
                  />
                </motion.div>
              )}
            </AnimatePresence>
          </div>

          {/* Answer */}
          {!pending && (
            <motion.div
              className="mt-6"
              initial={{ opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ delay: 0.15, duration: 0.3, ease: EASE }}
            >
              <label htmlFor="answer" className="sr-only">
                Your answer
              </label>
              <div
                className={cn(
                  "rounded-xl border bg-card shadow-sm transition-[border-color,box-shadow] focus-within:border-ring/60 focus-within:ring-4 focus-within:ring-ring/10",
                  hint && !confirmShort && "border-destructive/50",
                )}
              >
                <textarea
                  id="answer"
                  ref={textareaRef}
                  value={draft.value}
                  onChange={(e) => {
                    draft.setValue(e.target.value);
                    if (hint) {
                      setHint(null);
                      setConfirmShort(false);
                    }
                  }}
                  onKeyDown={onKeyDown}
                  maxLength={max}
                  rows={6}
                  spellCheck
                  autoComplete="off"
                  aria-describedby="answer-meta answer-hint"
                  placeholder="Type your answer. Explain your reasoning and the trade-offs you'd consider."
                  className="block min-h-[176px] w-full resize-none rounded-t-xl bg-transparent px-4 py-3.5 text-[15px] leading-7 outline-none placeholder:text-muted-foreground/70"
                />
                <div className="flex flex-wrap items-center justify-between gap-3 border-t px-3 py-2.5">
                  <div id="answer-meta" className="flex items-center gap-3 text-xs text-muted-foreground tabular">
                    <span>
                      {words} {words === 1 ? "word" : "words"}
                    </span>
                    <span className={cn(nearLimit && "text-warning", chars >= max && "text-destructive")}>
                      {chars.toLocaleString()} / {max.toLocaleString()}
                    </span>
                    <AnimatePresence>
                      {draft.savedAt && (
                        <motion.span
                          key={draft.savedAt}
                          className="hidden items-center gap-1 sm:flex"
                          initial={{ opacity: 0 }}
                          animate={{ opacity: 1 }}
                          exit={{ opacity: 0 }}
                        >
                          <Check className="size-3" /> Draft saved
                        </motion.span>
                      )}
                    </AnimatePresence>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="hidden items-center gap-1 text-xs text-muted-foreground md:flex">
                      <Kbd>{isMac ? "⌘" : "Ctrl"}</Kbd>
                      <Kbd>↵</Kbd>
                    </span>
                    <Button onClick={() => void submit()} className="group">
                      {confirmShort ? "Submit anyway" : "Submit answer"}
                      <ArrowRight className="transition-transform group-hover:translate-x-0.5" />
                    </Button>
                  </div>
                </div>
              </div>
              <AnimatePresence>
                {hint && (
                  <motion.p
                    id="answer-hint"
                    role="status"
                    className={cn("mt-2 text-sm", confirmShort ? "text-warning" : "text-destructive")}
                    initial={{ opacity: 0, y: -4 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0 }}
                  >
                    {hint}
                  </motion.p>
                )}
              </AnimatePresence>
              <p className="mt-3 flex items-center gap-1.5 text-xs text-muted-foreground md:hidden">
                <Save className="size-3.5" /> Your draft saves automatically on this device.
              </p>
            </motion.div>
          )}
        </motion.div>
      </AnimatePresence>
    </div>
  );
}

/** Earlier prompts and answers within the current question, for context. */
function Thread({ turns }: { turns: ThreadTurn[] }) {
  const [open, setOpen] = useState(true);
  if (!turns.length) return null;
  return (
    <div className="mt-4">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="flex items-center gap-1.5 rounded-md text-xs font-medium text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <ChevronDown className={cn("size-3.5 transition-transform duration-200", !open && "-rotate-90")} />
        Earlier in this question
        <span className="rounded bg-muted px-1.5 tabular">{turns.length}</span>
      </button>
      <AnimatePresence initial={false}>
        {open && (
          <motion.ol
            className="overflow-hidden"
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            transition={{ duration: 0.25, ease: EASE }}
          >
            {turns.map((turn, i) => (
              <motion.li
                key={i}
                layout
                className="relative mt-3 border-l-2 border-border pl-4"
                initial={{ opacity: 0, y: 6 }}
                animate={{ opacity: 1, y: 0 }}
              >
                <p className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">
                  {turn.kind === "question" ? "Question" : "Follow-up"}
                </p>
                <p className="mt-1 text-pretty text-sm leading-6 text-muted-foreground">{turn.prompt}</p>
                {turn.answer && <ClampedAnswer text={turn.answer} />}
              </motion.li>
            ))}
          </motion.ol>
        )}
      </AnimatePresence>
    </div>
  );
}

function ClampedAnswer({ text }: { text: string }) {
  const [expanded, setExpanded] = useState(false);
  const long = text.length > 280;
  return (
    <div className="mt-2 rounded-lg bg-muted/60 px-3 py-2.5 text-sm leading-6">
      <p className="mb-0.5 text-[11px] font-medium text-muted-foreground">Your answer</p>
      <p className={cn("whitespace-pre-wrap break-words", long && !expanded && "line-clamp-3")}>{text}</p>
      {long && (
        <button
          type="button"
          onClick={() => setExpanded((v) => !v)}
          className="mt-1 text-xs font-medium text-muted-foreground underline-offset-4 hover:text-foreground hover:underline"
        >
          {expanded ? "Show less" : "Show all"}
        </button>
      )}
    </div>
  );
}

function SubmittedAnswer({ text }: { text: string }) {
  return (
    <motion.div
      layout
      className="ml-auto max-w-[92%] rounded-xl bg-primary px-4 py-3 text-sm leading-6 text-primary-foreground shadow-sm"
      initial={{ opacity: 0, y: 12, scale: 0.98 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      transition={{ duration: 0.35, ease: EASE }}
    >
      <p className="line-clamp-6 whitespace-pre-wrap break-words">{text}</p>
    </motion.div>
  );
}

function Thinking() {
  const messages = ["Reading your answer…", "Preparing what comes next…", "Still working, this can take a few seconds…"];
  const [index, setIndex] = useState(0);
  useEffect(() => {
    const timers = [window.setTimeout(() => setIndex(1), 3500), window.setTimeout(() => setIndex(2), 10000)];
    return () => timers.forEach(window.clearTimeout);
  }, []);
  return (
    <div className="mt-6 flex items-start gap-3" role="status">
      <span className="grid size-8 shrink-0 place-items-center rounded-full border bg-card">
        <Loader2 className="size-4 animate-spin text-muted-foreground" />
      </span>
      <div className="flex-1 space-y-2 pt-1">
        <AnimatePresence mode="wait">
          <motion.p
            key={index}
            className="text-sm text-muted-foreground"
            initial={{ opacity: 0, y: 4 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -4 }}
          >
            {messages[index]}
          </motion.p>
        </AnimatePresence>
        <div className="h-2 w-3/4 rounded-full bg-[linear-gradient(90deg,hsl(var(--muted))_0%,hsl(var(--muted-foreground)/0.15)_50%,hsl(var(--muted))_100%)] bg-[length:200%_100%] animate-shimmer" />
        <div className="h-2 w-1/2 rounded-full bg-[linear-gradient(90deg,hsl(var(--muted))_0%,hsl(var(--muted-foreground)/0.15)_50%,hsl(var(--muted))_100%)] bg-[length:200%_100%] animate-shimmer" />
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ end states */

function Completed({ state }: { state: ExamState }) {
  const when = state.completed_at
    ? new Date(state.completed_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })
    : null;
  return (
    <section className="mx-auto grid max-w-md place-items-center px-4 py-20 text-center sm:py-28">
      <motion.div
        className="grid size-16 place-items-center rounded-full bg-success/10 text-success"
        initial={{ scale: 0.6, opacity: 0 }}
        animate={{ scale: 1, opacity: 1 }}
        transition={{ type: "spring", stiffness: 260, damping: 18 }}
      >
        <svg viewBox="0 0 24 24" className="size-8" fill="none" aria-hidden>
          <motion.path
            d="M5 12.5l4.2 4.2L19 7"
            stroke="currentColor"
            strokeWidth="2.4"
            strokeLinecap="round"
            strokeLinejoin="round"
            // Normalised length of 1 lets a dash offset "draw" the tick.
            pathLength={1}
            strokeDasharray="1"
            initial={{ strokeDashoffset: 1 }}
            animate={{ strokeDashoffset: 0 }}
            transition={{ delay: 0.2, duration: 0.5, ease: "easeOut" }}
          />
        </svg>
      </motion.div>
      <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.3, ease: EASE }}>
        <h1 className="mt-6 text-2xl font-semibold tracking-tight">Interview complete</h1>
        <p className="mt-2 text-pretty text-sm leading-6 text-muted-foreground">
          Thank you. All {state.total_questions} answers were submitted{when ? ` on ${when}` : ""}. A recruiter will
          review them and get back to you. You can close this tab.
        </p>
      </motion.div>
    </section>
  );
}

function InvalidLink({ error, onRetry }: { error: ApiError; onRetry: () => void }) {
  const notFound = error.status === 404;
  return (
    <section className="mx-auto max-w-md px-4 py-24 text-center">
      <h1 className="text-xl font-semibold tracking-tight">
        {notFound ? "This interview link isn't valid" : "We couldn't load your interview"}
      </h1>
      <p className="mt-2 text-sm text-muted-foreground">
        {notFound ? "Check that you opened the full link from your invitation, or contact your recruiter." : error.message}
      </p>
      {!notFound && (
        <Button variant="outline" className="mt-6" onClick={onRetry}>
          Try again
        </Button>
      )}
    </section>
  );
}

function ExamSkeleton() {
  return (
    <div className="mx-auto max-w-2xl space-y-4 px-4 pt-12 sm:px-6" aria-busy="true" aria-label="Loading interview">
      <Skeleton className="h-3 w-32" />
      <Skeleton className="h-6 w-full" />
      <Skeleton className="h-6 w-4/5" />
      <Skeleton className="mt-6 h-44 w-full rounded-xl" />
    </div>
  );
}
