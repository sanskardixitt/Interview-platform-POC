import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import { toast } from "sonner";
import { ArrowUpRight, Check, FileText, Loader2, Mic, Plus, ShieldCheck, Sparkles, Users, WandSparkles } from "lucide-react";
import { api, ApiError, type Job, type SessionView } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label, Skeleton, Textarea } from "@/components/ui/form-controls";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/radix";
import { CopyButton, examUrl, voiceUrl } from "@/components/copy";
import { InfoButton } from "@/components/inspector";
import { PageHeader, stagger } from "@/components/shell";
import { useDocumentTitle } from "@/components/chrome";

const EASE = [0.22, 1, 0.36, 1] as const;

export default function NewInterviewPage() {
  useDocumentTitle("New interview");
  const [jobs, setJobs] = useState<Job[]>([]);
  const [jobId, setJobId] = useState("");
  const [candidateId, setCandidateId] = useState("");
  const [resume, setResume] = useState("");
  const [sample, setSample] = useState<{ candidate: string; resume: string } | null>(null);
  const [creating, setCreating] = useState(false);
  const [created, setCreated] = useState<SessionView | null>(null);

  useEffect(() => {
    Promise.all([api.bank(), api.samples()])
      .then(([bank, samples]) => {
        setJobs(bank.jobs);
        setJobId(samples.job_id || bank.jobs[0]?.job_id || "");
        setSample({ candidate: samples.candidate_id, resume: samples.resume_text });
      })
      .catch((e) => toast.error("Couldn't load role profiles", { description: (e as Error).message }));
  }, []);

  const job = jobs.find((j) => j.job_id === jobId);

  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!candidateId.trim() || creating) return;
    setCreating(true);
    try {
      setCreated(await api.start({ job_id: jobId, candidate_id: candidateId.trim(), resume_text: resume.trim() || null }));
    } catch (err) {
      toast.error("Couldn't create the interview", { description: err instanceof ApiError ? err.message : undefined });
    } finally {
      setCreating(false);
    }
  };

  return (
    <>
      <PageHeader
        crumbs={[{ label: "Dashboard", to: "/" }, { label: "Interviews", to: "/interviews" }, { label: "New" }]}
        title="New interview"
        description="Pick a role profile. The planner chooses one reviewed question per competency, and personalises one from the resume if you add it."
        actions={
          <Button variant="outline" asChild>
            <Link to="/sets/new">
              <WandSparkles /> Use a JD instead
            </Link>
          </Button>
        }
      />

      <AnimatePresence mode="wait" initial={false}>
        {created ? (
          <Created key="done" session={created} onAnother={() => setCreated(null)} />
        ) : (
          <motion.div
            key="form"
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -8 }}
            transition={{ duration: 0.25, ease: EASE }}
            className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]"
          >
            <Card>
              <CardContent className="p-6">
                <form onSubmit={create} className="space-y-5">
                  <div className="space-y-2">
                    <Label htmlFor="job">Role profile</Label>
                    {jobs.length ? (
                      <Select value={jobId} onValueChange={(v) => v && setJobId(v)}>
                        <SelectTrigger id="job" className="h-10">
                          <SelectValue placeholder="Select a role" />
                        </SelectTrigger>
                        <SelectContent>
                          {jobs.map((j) => (
                            <SelectItem key={j.job_id} value={j.job_id}>
                              {j.title} <span className="text-muted-foreground">· {j.level}</span>
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    ) : (
                      <Skeleton className="h-10 w-full" />
                    )}
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="candidate">Candidate ID</Label>
                    <Input id="candidate" className="h-10" value={candidateId} onChange={(e) => setCandidateId(e.target.value)} placeholder="e.g. cand-0142" maxLength={128} autoComplete="off" required />
                    <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
                      <ShieldCheck className="size-3.5 text-success" /> Use an ID, not a name. Questions this candidate has already seen are skipped.
                    </p>
                  </div>
                  <div className="space-y-2">
                    <div className="flex items-center justify-between">
                      <Label htmlFor="resume">
                        Resume <span className="font-normal text-muted-foreground">(optional)</span>
                      </Label>
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        className="-mr-2 h-7"
                        disabled={!sample}
                        onClick={() => {
                          if (!sample) return;
                          setCandidateId(`${sample.candidate}-${Date.now().toString(36).slice(-4)}`);
                          setResume(sample.resume);
                        }}
                      >
                        <Sparkles /> Use sample
                      </Button>
                    </div>
                    <Textarea id="resume" value={resume} onChange={(e) => setResume(e.target.value)} placeholder="Paste resume text to personalise one question from a claim in it." className="min-h-[180px] resize-y text-[13px] leading-6" maxLength={20000} />
                  </div>
                  <div className="flex items-center justify-between gap-3 border-t pt-4">
                    <p className="text-xs text-muted-foreground">Synthetic data only in this POC.</p>
                    <div className="flex items-center gap-1">
                      <InfoButton tag="start" />
                      <Button type="submit" size="lg" disabled={creating || !candidateId.trim() || !jobId}>
                        {creating ? <Loader2 className="animate-spin" /> : <Plus />}
                        {creating ? "Planning…" : "Create interview"}
                      </Button>
                    </div>
                  </div>
                </form>
              </CardContent>
            </Card>

            <Card className="self-start">
              <CardHeader className="pb-3">
                <CardTitle className="text-base">{job?.title ?? "Role profile"}</CardTitle>
                <CardDescription>
                  {job ? `${job.level} · up to ${job.max_followups_per_question ?? 3} follow-ups per question` : "Loading…"}
                </CardDescription>
              </CardHeader>
              <CardContent>
                {job?.competencies ? (
                  <motion.ul key={job.job_id} variants={stagger.container} initial="hidden" animate="show" className="space-y-3">
                    {job.competencies.map((c) => (
                      <motion.li key={c.competency} variants={stagger.item} className="space-y-1">
                        <div className="flex items-center gap-2 text-sm">
                          <span className="font-medium capitalize">{c.competency.replaceAll("_", " ")}</span>
                          <Badge variant={c.tested_through === "resume_template" ? "violet" : c.tested_through === "observed" ? "outline" : "secondary"}>
                            {c.tested_through === "resume_template" ? "resume probe" : c.tested_through === "observed" ? "observed" : "bank"}
                          </Badge>
                          <span className="ml-auto tabular text-xs text-muted-foreground">{c.weight}%</span>
                        </div>
                        <div className="h-1.5 overflow-hidden rounded-full bg-muted">
                          <motion.div className="h-full rounded-full bg-brand-gradient" initial={{ width: 0 }} animate={{ width: `${c.weight}%` }} transition={{ duration: 0.6, ease: EASE }} />
                        </div>
                      </motion.li>
                    ))}
                  </motion.ul>
                ) : (
                  <Skeleton className="h-40 w-full" />
                )}
              </CardContent>
            </Card>
          </motion.div>
        )}
      </AnimatePresence>
    </>
  );
}

function Created({ session, onAnother }: { session: SessionView; onAnother: () => void }) {
  const url = examUrl(session.session_id);
  return (
    <motion.div initial={{ opacity: 0, scale: 0.98 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.3, ease: EASE }}>
      <Card className="overflow-hidden">
        <div className="relative border-b bg-success/[0.06] p-6">
          <motion.div
            initial={{ scale: 0 }}
            animate={{ scale: 1 }}
            transition={{ type: "spring", stiffness: 400, damping: 18, delay: 0.1 }}
            className="mb-3 grid size-10 place-items-center rounded-full bg-success text-white"
          >
            <Check className="size-5" strokeWidth={3} />
          </motion.div>
          <h2 className="text-lg font-semibold">Interview ready for {session.candidate_id}</h2>
          <p className="text-sm text-muted-foreground">Send the candidate one of these private links.</p>
          <div className="mt-4 flex flex-col gap-2 sm:flex-row">
            <Input readOnly value={url} onFocus={(e) => e.currentTarget.select()} className="h-9 bg-background font-mono text-xs" aria-label="Candidate link" />
            <CopyButton value={url} label="Copy text link" />
            <CopyButton value={voiceUrl(session.session_id)} label="Copy voice link" />
          </div>
        </div>
        <CardContent className="space-y-3 p-6">
          <p className="text-sm font-medium">The plan</p>
          <motion.ol variants={stagger.container} initial="hidden" animate="show" className="space-y-2">
            {session.blueprint.items.map((item, i) => (
              <motion.li key={item.ref} variants={stagger.item} className="flex gap-3 rounded-xl border p-3">
                <span className="grid size-7 shrink-0 place-items-center rounded-lg bg-muted text-xs font-semibold tabular">{i + 1}</span>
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
                    <span className="text-xs tabular text-muted-foreground">~{item.minutes} min</span>
                  </div>
                  <p className="mt-1 text-xs leading-5 text-muted-foreground">{item.reason}</p>
                </div>
              </motion.li>
            ))}
          </motion.ol>
          {session.blueprint.notes.map((n) => (
            <p key={n} className="rounded-lg bg-warning/10 px-3 py-2 text-xs text-warning">
              {n}
            </p>
          ))}
          <div className="flex flex-wrap items-center justify-between gap-2 border-t pt-4">
            <Button variant="ghost" onClick={onAnother}>
              <Plus /> Another interview
            </Button>
            <div className="flex flex-wrap gap-2">
              <Button variant="outline" asChild>
                <a href={url} target="_blank" rel="noreferrer">
                  <Users /> Open text interview <ArrowUpRight />
                </a>
              </Button>
              <Button variant="outline" asChild>
                <a href={voiceUrl(session.session_id)} target="_blank" rel="noreferrer">
                  <Mic /> Open voice interview <ArrowUpRight />
                </a>
              </Button>
              <Button asChild>
                <Link to={`/review/${session.session_id}`}>Watch live</Link>
              </Button>
            </div>
          </div>
        </CardContent>
      </Card>
    </motion.div>
  );
}
