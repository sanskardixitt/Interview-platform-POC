import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { motion } from "framer-motion";
import NumberFlow from "@number-flow/react";
import {
  ArrowRight,
  ArrowUpRight,
  CheckCircle2,
  CircleDot,
  FileUp,
  ListChecks,
  Send,
  Target,
  Users,
  WandSparkles,
} from "lucide-react";
import { api, sets, type QuestionSetSummary, type SessionSummary } from "@/lib/api";
import { cn, relativeTime } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/form-controls";
import { InitialsAvatar } from "@/components/ui/primitives";
import { EmptyState, PageHeader, stagger } from "@/components/shell";
import { useDocumentTitle } from "@/components/chrome";
import { SessionStatus, SetStatusPill } from "@/components/pills";

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

export default function DashboardPage() {
  useDocumentTitle("Dashboard · Interviews");
  const [sessions, setSessions] = useState<SessionSummary[] | null>(null);
  const [setList, setSetList] = useState<QuestionSetSummary[] | null>(null);

  useEffect(() => {
    api.sessions(100).then(setSessions).catch(() => setSessions([]));
    sets.list().then(setSetList).catch(() => setSetList([]));
  }, []);

  const stats = useMemo(() => {
    const all = sessions ?? [];
    const completed = all.filter((s) => s.status === "completed").length;
    const answered = all.reduce((n, s) => n + s.completed_questions, 0);
    return {
      total: all.length,
      active: all.filter((s) => s.status === "active").length,
      completed,
      rate: all.length ? Math.round((completed / all.length) * 100) : 0,
      answered,
      setsReady: (setList ?? []).filter((q) => q.status === "ready").length,
      setsTotal: (setList ?? []).length,
    };
  }, [sessions, setList]);

  const loading = sessions === null || setList === null;

  return (
    <>
      <PageHeader
        title={
          <>
            {greeting()}, <span className="text-brand-gradient">Recruiter</span>
          </>
        }
        description="Plan interviews from a role profile or a job description, send candidates a text or voice link, and review the evidence behind every follow-up."
        actions={
          <>
            <Button variant="outline" asChild>
              <Link to="/sets/new">
                <WandSparkles /> Question set from JD
              </Link>
            </Button>
            <Button asChild>
              <Link to="/interviews/new">
                <Users /> New interview
              </Link>
            </Button>
          </>
        }
      />

      <motion.div variants={stagger.container} initial="hidden" animate="show" className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Interviews" value={stats.total} icon={Users} tone="brand" loading={loading} hint="most recent 100" />
        <Stat label="In progress" value={stats.active} icon={CircleDot} tone="sky" loading={loading} hint="waiting on candidates" />
        <Stat label="Completed" value={stats.completed} icon={CheckCircle2} tone="green" loading={loading} hint={`${stats.rate}% completion rate`} />
        <Stat
          label="Question sets ready"
          value={stats.setsReady}
          icon={ListChecks}
          tone="violet"
          loading={loading}
          hint={`${stats.setsTotal} built from JDs`}
        />
      </motion.div>

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <Card className="overflow-hidden">
          <CardHeader className="flex-row items-center justify-between space-y-0 pb-3">
            <div className="space-y-1">
              <CardTitle className="text-base">Recent interviews</CardTitle>
              <CardDescription>Open one to watch it live or review the evidence.</CardDescription>
            </div>
            <Button variant="ghost" size="sm" asChild>
              <Link to="/interviews">
                View all <ArrowRight />
              </Link>
            </Button>
          </CardHeader>
          <CardContent className="px-2 pb-2">
            {sessions === null ? (
              <div className="space-y-2 p-2">
                {[0, 1, 2, 3].map((i) => (
                  <Skeleton key={i} className="h-12 w-full" />
                ))}
              </div>
            ) : sessions.length === 0 ? (
              <EmptyState icon={Users} title="No interviews yet" action={<Button asChild><Link to="/interviews/new">Create the first one</Link></Button>}>
                Create an interview to get a candidate link.
              </EmptyState>
            ) : (
              <motion.ul variants={stagger.container} initial="hidden" animate="show">
                {sessions.slice(0, 7).map((s) => (
                  <motion.li key={s.session_id} variants={stagger.item}>
                    <Link
                      to={`/review/${s.session_id}`}
                      className="group flex items-center gap-3 rounded-xl px-3 py-2.5 transition-colors hover:bg-muted/60"
                    >
                      <InitialsAvatar name={s.candidate_id} className="size-9" />
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-sm font-medium">{s.candidate_id}</p>
                        <p className="truncate text-xs text-muted-foreground">{s.job_title}</p>
                      </div>
                      <div className="hidden w-24 sm:block">
                        <div className="h-1.5 overflow-hidden rounded-full bg-muted">
                          <motion.div
                            className="h-full rounded-full bg-primary"
                            initial={{ width: 0 }}
                            animate={{ width: `${s.total_questions ? (s.completed_questions / s.total_questions) * 100 : 0}%` }}
                            transition={{ duration: 0.6, ease: [0.22, 1, 0.36, 1] }}
                          />
                        </div>
                        <p className="mt-1 text-[11px] tabular text-muted-foreground">
                          {s.completed_questions}/{s.total_questions} questions
                        </p>
                      </div>
                      <SessionStatus status={s.status} />
                      <span className="hidden w-16 text-right text-xs text-muted-foreground md:block">{relativeTime(s.created_at)}</span>
                      <ArrowUpRight className="size-4 text-muted-foreground opacity-0 transition-opacity group-hover:opacity-100" />
                    </Link>
                  </motion.li>
                ))}
              </motion.ul>
            )}
          </CardContent>
        </Card>

        <div className="space-y-6">
          <HowItWorks />
          <Card>
            <CardHeader className="flex-row items-center justify-between space-y-0 pb-3">
              <CardTitle className="text-base">Question sets</CardTitle>
              <Button variant="ghost" size="sm" asChild>
                <Link to="/sets">
                  View all <ArrowRight />
                </Link>
              </Button>
            </CardHeader>
            <CardContent className="space-y-1 px-2 pb-2">
              {setList === null ? (
                <Skeleton className="mx-2 mb-2 h-12" />
              ) : setList.length === 0 ? (
                <p className="px-3 pb-3 text-sm text-muted-foreground">None yet. Upload a JD to get ~50 suggested questions.</p>
              ) : (
                setList.slice(0, 4).map((q) => (
                  <Link key={q.id} to={`/sets/${q.id}`} className="flex items-center gap-3 rounded-xl px-3 py-2.5 transition-colors hover:bg-muted/60">
                    <span className="grid size-9 place-items-center rounded-xl bg-violet-500/10 text-violet-600 dark:text-violet-300">
                      <WandSparkles className="size-4" />
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-medium">{q.title}</span>
                      <span className="block text-xs text-muted-foreground">
                        {q.selected}/{q.suggestions} selected · {relativeTime(q.created_at)}
                      </span>
                    </span>
                    <SetStatusPill status={q.status} stalled={q.stalled} />
                  </Link>
                ))
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </>
  );
}

const TONES = {
  brand: "bg-primary/10 text-primary",
  sky: "bg-sky-500/10 text-sky-600 dark:text-sky-300",
  green: "bg-success/10 text-success",
  violet: "bg-violet-500/10 text-violet-600 dark:text-violet-300",
};

function Stat({
  label,
  value,
  icon: Icon,
  tone,
  hint,
  loading,
}: {
  label: string;
  value: number;
  icon: typeof Users;
  tone: keyof typeof TONES;
  hint: string;
  loading: boolean;
}) {
  return (
    <motion.div variants={stagger.item}>
      <Card className="group relative overflow-hidden transition-shadow hover:shadow-md">
        <div aria-hidden className="pointer-events-none absolute -right-8 -top-8 size-24 rounded-full bg-brand-gradient opacity-[0.06] blur-xl transition-opacity group-hover:opacity-[0.12]" />
        <CardContent className="p-4">
          <div className="flex items-center justify-between">
            <p className="text-xs font-medium text-muted-foreground">{label}</p>
            <span className={cn("grid size-8 place-items-center rounded-lg", TONES[tone])}>
              <Icon className="size-4" />
            </span>
          </div>
          <div className="mt-2 text-3xl font-semibold tracking-tight">
            {loading ? <Skeleton className="h-9 w-14" /> : <NumberFlow value={value} />}
          </div>
          <p className="mt-0.5 text-xs text-muted-foreground">{hint}</p>
        </CardContent>
      </Card>
    </motion.div>
  );
}

const FLOW = [
  { icon: FileUp, title: "Upload a JD", text: "~50 questions in 5-7 sections, each tied to a JD line." },
  { icon: ListChecks, title: "Review & select", text: "Keep 20+ across every section; edit wording." },
  { icon: Target, title: "Match the resume", text: "Rank by fit; strong fits need a verified resume quote." },
  { icon: Send, title: "Send a link", text: "Text or voice. Follow-ups target what the answer missed." },
];

function HowItWorks() {
  return (
    <Card className="relative overflow-hidden">
      <div aria-hidden className="pointer-events-none absolute inset-x-0 top-0 h-1 bg-brand-gradient" />
      <CardHeader className="pb-3">
        <div className="flex items-center gap-2">
          <CardTitle className="text-base">From JD to interview</CardTitle>
          <Badge variant="violet">4 steps</Badge>
        </div>
      </CardHeader>
      <CardContent>
        <ol className="relative space-y-4 before:absolute before:bottom-3 before:left-[15px] before:top-3 before:w-px before:bg-border">
          {FLOW.map((step, i) => (
            <motion.li
              key={step.title}
              initial={{ opacity: 0, x: -6 }}
              animate={{ opacity: 1, x: 0 }}
              transition={{ delay: 0.1 + i * 0.07 }}
              className="relative flex gap-3"
            >
              <span className="relative z-10 grid size-8 shrink-0 place-items-center rounded-full border bg-background">
                <step.icon className="size-4 text-primary" />
              </span>
              <span>
                <span className="block text-sm font-medium">{step.title}</span>
                <span className="block text-xs text-muted-foreground">{step.text}</span>
              </span>
            </motion.li>
          ))}
        </ol>
        <Button className="mt-5 w-full" variant="outline" asChild>
          <Link to="/sets/new">
            Start with a JD <ArrowRight />
          </Link>
        </Button>
      </CardContent>
    </Card>
  );
}
