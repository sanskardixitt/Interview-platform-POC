import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import { toast } from "sonner";
import { ArrowUpRight, FileText, Inbox, Loader2, Mic, Plus, RefreshCw, Sparkles, WandSparkles } from "lucide-react";
import { api, ApiError, sets, type Job, type QuestionSetSummary, type SessionSummary, type SessionView } from "@/lib/api";
import { cn, relativeTime } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label, Skeleton, Textarea } from "@/components/ui/form-controls";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/radix";
import { ConsoleBrand, TopBar, useDocumentTitle } from "@/components/chrome";
import { CopyButton, examUrl, voiceUrl } from "@/components/copy";
import { StatusBadge } from "@/components/status";
import { InspectorButton } from "@/components/inspector";

const EASE = [0.22, 1, 0.36, 1] as const;

export default function ConsolePage() {
  useDocumentTitle("Interviews");
  const [jobs, setJobs] = useState<Job[]>([]);
  const [jobId, setJobId] = useState("");
  const [candidateId, setCandidateId] = useState("");
  const [resume, setResume] = useState("");
  const [sample, setSample] = useState<{ candidate: string; resume: string } | null>(null);
  const [creating, setCreating] = useState(false);
  const [created, setCreated] = useState<SessionView | null>(null);
  const [sessions, setSessions] = useState<SessionSummary[] | null>(null);
  const [refreshing, setRefreshing] = useState(false);

  const loadSessions = useCallback(async () => {
    setRefreshing(true);
    try {
      setSessions(await api.sessions());
    } catch (e) {
      toast.error("Couldn't load interviews", { description: (e as Error).message });
      setSessions((s) => s ?? []);
    } finally {
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    Promise.all([api.bank(), api.samples()])
      .then(([bank, samples]) => {
        setJobs(bank.jobs);
        setJobId(samples.job_id || bank.jobs[0]?.job_id || "");
        setSample({ candidate: samples.candidate_id, resume: samples.resume_text });
      })
      .catch((e) => toast.error("Couldn't load the question bank", { description: (e as Error).message }));
    void loadSessions();
  }, [loadSessions]);

  const useSample = () => {
    if (!sample) return;
    setCandidateId(`${sample.candidate}-${Date.now().toString(36).slice(-4)}`);
    setResume(sample.resume);
  };

  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!candidateId.trim() || creating) return;
    setCreating(true);
    try {
      const session = await api.start({
        job_id: jobId,
        candidate_id: candidateId.trim(),
        resume_text: resume.trim() || null,
      });
      setCreated(session);
      void loadSessions();
    } catch (err) {
      const message = err instanceof ApiError ? err.message : "Something went wrong.";
      toast.error("Couldn't create the interview", { description: message });
    } finally {
      setCreating(false);
    }
  };

  return (
    <div className="min-h-dvh">
      <TopBar left={<ConsoleBrand />} right={<InspectorButton />} />
      <main className="mx-auto max-w-6xl px-4 py-8 sm:px-6 sm:py-10">
        <div className="mb-8">
          <h1 className="text-2xl font-semibold tracking-tight">Interviews</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Plan a text interview, send the candidate their link, and review the evidence behind every follow-up.
          </p>
        </div>

        <QuestionSetsCard />

        {/* grid-cols-1 = minmax(0,1fr): stops long, non-wrapping content widening the page on phones. */}
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
          {/* New interview */}
          <Card className="self-start">
            <CardHeader className="pb-4">
              <CardTitle className="text-base">New interview</CardTitle>
              <CardDescription>The planner picks one question per competency and explains why.</CardDescription>
            </CardHeader>
            <CardContent>
              <AnimatePresence mode="wait" initial={false}>
                {created ? (
                  <Created key="created" session={created} onAnother={() => setCreated(null)} />
                ) : (
                  <motion.form
                    key="form"
                    onSubmit={create}
                    className="space-y-4"
                    initial={{ opacity: 0 }}
                    animate={{ opacity: 1 }}
                    exit={{ opacity: 0 }}
                  >
                    <div className="space-y-2">
                      <Label htmlFor="job">Role</Label>
                      {/* Mount only once options exist: Radix's hidden native <select> would
                          otherwise fire change("") while the value and options arrive together. */}
                      {jobs.length ? (
                        <Select value={jobId} onValueChange={(v) => v && setJobId(v)}>
                          <SelectTrigger id="job" aria-label="Role">
                            <SelectValue placeholder="Select a role" />
                          </SelectTrigger>
                          <SelectContent>
                            {jobs.map((job) => (
                              <SelectItem key={job.job_id} value={job.job_id}>
                                {job.title}
                              </SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      ) : (
                        <Skeleton className="h-9 w-full" />
                      )}
                    </div>
                    <div className="space-y-2">
                      <Label htmlFor="candidate">Candidate ID</Label>
                      <Input
                        id="candidate"
                        value={candidateId}
                        onChange={(e) => setCandidateId(e.target.value)}
                        placeholder="e.g. cand-0142"
                        maxLength={128}
                        autoComplete="off"
                        required
                      />
                      <p className="text-xs text-muted-foreground">
                        Use an ID, not a name. Reusing an ID hides questions that candidate has already seen.
                      </p>
                    </div>
                    <div className="space-y-2">
                      <div className="flex items-center justify-between">
                        <Label htmlFor="resume">
                          Resume <span className="font-normal text-muted-foreground">(optional)</span>
                        </Label>
                        <Button type="button" variant="ghost" size="sm" className="-mr-2 h-7" onClick={useSample} disabled={!sample}>
                          <Sparkles /> Use sample
                        </Button>
                      </div>
                      <Textarea
                        id="resume"
                        value={resume}
                        onChange={(e) => setResume(e.target.value)}
                        placeholder="Paste resume text to generate a personalised probe from one of its claims."
                        className="min-h-[148px] resize-y text-[13px] leading-6"
                        maxLength={20000}
                      />
                    </div>
                    <div className="flex items-center justify-between gap-3 pt-1">
                      <p className="text-xs text-muted-foreground">Synthetic data only in this POC.</p>
                      <Button type="submit" disabled={creating || !candidateId.trim() || !jobId}>
                        {creating ? <Loader2 className="animate-spin" /> : <Plus />}
                        {creating ? "Planning…" : "Create interview"}
                      </Button>
                    </div>
                  </motion.form>
                )}
              </AnimatePresence>
            </CardContent>
          </Card>

          {/* Recent interviews */}
          <Card className="self-start">
            <CardHeader className="flex-row items-center justify-between space-y-0 pb-4">
              <div className="space-y-1.5">
                <CardTitle className="text-base">Recent</CardTitle>
                <CardDescription>Open one to see its live transcript and signals.</CardDescription>
              </div>
              <Button variant="ghost" size="icon" onClick={() => void loadSessions()} aria-label="Refresh list">
                <RefreshCw className={cn(refreshing && "animate-spin")} />
              </Button>
            </CardHeader>
            <CardContent className="px-3 pb-3">
              {sessions === null ? (
                <div className="space-y-2 px-3 pb-3">
                  {[0, 1, 2].map((i) => (
                    <Skeleton key={i} className="h-14 w-full" />
                  ))}
                </div>
              ) : sessions.length === 0 ? (
                <div className="grid place-items-center px-6 py-12 text-center">
                  <Inbox className="size-8 text-muted-foreground/60" />
                  <p className="mt-3 text-sm font-medium">No interviews yet</p>
                  <p className="mt-1 text-sm text-muted-foreground">Create one to get a candidate link.</p>
                </div>
              ) : (
                <ul className="divide-y">
                  <AnimatePresence initial={false}>
                    {sessions.map((s, i) => (
                      <motion.li
                        key={s.session_id}
                        layout
                        initial={{ opacity: 0, y: 6 }}
                        animate={{ opacity: 1, y: 0 }}
                        transition={{ delay: Math.min(i, 8) * 0.03, ease: EASE }}
                      >
                        <SessionRow s={s} />
                      </motion.li>
                    ))}
                  </AnimatePresence>
                </ul>
              )}
            </CardContent>
          </Card>
        </div>
      </main>
    </div>
  );
}

function SessionRow({ s }: { s: SessionSummary }) {
  const progress = s.total_questions ? s.completed_questions / s.total_questions : 0;
  return (
    <div className="group relative flex items-center gap-3 rounded-lg px-3 py-3 transition-colors hover:bg-muted/50">
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <Link
            to={`/review/${s.session_id}`}
            className="truncate text-sm font-medium after:absolute after:inset-0 focus-visible:outline-none focus-visible:underline"
          >
            {s.candidate_id}
          </Link>
          <StatusBadge status={s.status} />
        </div>
        <div className="mt-1.5 flex items-center gap-2 text-xs text-muted-foreground">
          <div className="h-1 w-16 overflow-hidden rounded-full bg-primary/10" aria-hidden>
            <div className="h-full rounded-full bg-primary/70" style={{ width: `${progress * 100}%` }} />
          </div>
          <span className="tabular">
            {s.completed_questions}/{s.total_questions} questions
          </span>
          <span aria-hidden>·</span>
          <time dateTime={s.created_at} title={new Date(s.created_at).toLocaleString()}>
            {relativeTime(s.created_at)}
          </time>
        </div>
      </div>
      <div className="relative z-10 flex shrink-0 items-center gap-1 opacity-100 transition-opacity sm:opacity-0 sm:group-focus-within:opacity-100 sm:group-hover:opacity-100">
        {s.status === "active" && <CopyButton value={examUrl(s.session_id)} label="Text" copiedLabel="Copied" />}
        {s.status === "active" && <CopyButton value={voiceUrl(s.session_id)} label="Voice" copiedLabel="Copied" />}
      </div>
    </div>
  );
}

function Created({ session, onAnother }: { session: SessionView; onAnother: () => void }) {
  const url = examUrl(session.session_id);
  return (
    <motion.div
      className="space-y-5"
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0 }}
      transition={{ ease: EASE }}
    >
      <div className="rounded-lg border bg-muted/40 p-4">
        <p className="text-sm font-medium">Interview ready for {session.candidate_id}</p>
        <p className="mt-1 text-xs text-muted-foreground">Send this private link to the candidate.</p>
        <div className="mt-3 flex items-center gap-2">
          <Input readOnly value={url} onFocus={(e) => e.currentTarget.select()} className="h-8 bg-background font-mono text-xs" aria-label="Candidate link" />
          <CopyButton value={url} />
        </div>
      </div>

      <ol className="space-y-2">
        {session.blueprint.items.map((item, i) => (
          <motion.li
            key={item.ref}
            className="flex gap-3 rounded-lg border p-3"
            initial={{ opacity: 0, x: -6 }}
            animate={{ opacity: 1, x: 0 }}
            transition={{ delay: 0.08 + i * 0.06, ease: EASE }}
          >
            <span className="grid size-6 shrink-0 place-items-center rounded-md bg-muted text-xs font-medium tabular">{i + 1}</span>
            <div className="min-w-0 text-sm">
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="font-medium capitalize">{item.competency.replaceAll("_", " ")}</span>
                <Badge variant={item.source === "resume_template" ? "violet" : "secondary"}>
                  {item.source === "resume_template" ? (
                    <>
                      <FileText className="size-3" /> Resume probe
                    </>
                  ) : (
                    "Bank"
                  )}
                </Badge>
                <span className="text-xs text-muted-foreground tabular">~{item.minutes} min</span>
              </div>
              <p className="mt-1 text-xs leading-5 text-muted-foreground">{item.reason}</p>
            </div>
          </motion.li>
        ))}
      </ol>
      {session.blueprint.notes.length > 0 && (
        <ul className="space-y-1.5">
          {session.blueprint.notes.map((n) => (
            <li key={n} className="rounded-md bg-warning/10 px-3 py-2 text-xs text-warning">
              {n}
            </li>
          ))}
        </ul>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2 border-t pt-4">
        <Button variant="ghost" size="sm" onClick={onAnother}>
          <Plus /> Another interview
        </Button>
        <div className="flex gap-2">
          <Button variant="outline" size="sm" asChild>
            <a href={url} target="_blank" rel="noreferrer">
              Text interview <ArrowUpRight />
            </a>
          </Button>
          <Button variant="outline" size="sm" asChild>
            <a href={voiceUrl(session.session_id)} target="_blank" rel="noreferrer">
              <Mic /> Voice interview <ArrowUpRight />
            </a>
          </Button>
          <Button size="sm" asChild>
            <Link to={`/review/${session.session_id}`}>Watch live</Link>
          </Button>
        </div>
      </div>
    </motion.div>
  );
}

const SET_STATUS: Record<string, { label: string; variant: "info" | "warning" | "success" | "destructive" | "secondary" }> = {
  generating: { label: "Suggesting…", variant: "info" },
  review: { label: "Needs review", variant: "warning" },
  preparing: { label: "Writing signals…", variant: "info" },
  ready: { label: "Ready", variant: "success" },
  failed: { label: "Failed", variant: "destructive" },
};

function QuestionSetsCard() {
  const [items, setItems] = useState<QuestionSetSummary[] | null>(null);
  useEffect(() => {
    sets.list().then(setItems).catch(() => setItems([]));
  }, []);
  return (
    <Card className="mb-6">
      <CardHeader className="flex-row flex-wrap items-center justify-between gap-3 space-y-0 pb-4">
        <div className="space-y-1.5">
          <CardTitle className="flex items-center gap-2 text-base">
            <WandSparkles className="size-4 text-violet-500" /> Question sets from a JD
          </CardTitle>
          <CardDescription>Upload a JD, get ~50 suggested questions, keep at least 20, then match them to each resume.</CardDescription>
        </div>
        <Button asChild>
          <Link to="/sets/new">
            <Plus /> New from JD
          </Link>
        </Button>
      </CardHeader>
      {items && items.length > 0 && (
        <CardContent className="px-3 pb-3">
          <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {items.slice(0, 6).map((q) => {
              const status = q.stalled ? { label: "Stalled", variant: "destructive" as const } : SET_STATUS[q.status];
              return (
                <li key={q.id}>
                  <Link to={`/sets/${q.id}`} className="block rounded-lg border px-3 py-2.5 transition-colors hover:bg-muted/50">
                    <span className="flex items-center gap-2">
                      <span className="truncate text-sm font-medium">{q.title}</span>
                      <Badge variant={status.variant} className="ml-auto shrink-0">{status.label}</Badge>
                    </span>
                    <span className="mt-1 block text-xs text-muted-foreground">
                      {q.selected}/{q.suggestions} selected · {q.sections} sections · {relativeTime(q.created_at)}
                    </span>
                  </Link>
                </li>
              );
            })}
          </ul>
        </CardContent>
      )}
    </Card>
  );
}
