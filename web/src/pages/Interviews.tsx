import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import { toast } from "sonner";
import { ArrowUpRight, Mic, Plus, RefreshCw, Search, Users, WandSparkles } from "lucide-react";
import { api, type SessionSummary } from "@/lib/api";
import { cn, relativeTime } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Input, Skeleton } from "@/components/ui/form-controls";
import { Tabs, TabsList, TabsTrigger, Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/radix";
import { InitialsAvatar } from "@/components/ui/primitives";
import { CopyButton, examUrl, voiceUrl } from "@/components/copy";
import { EmptyState, PageHeader } from "@/components/shell";
import { SessionStatus } from "@/components/pills";
import { useDocumentTitle } from "@/components/chrome";

type Filter = "all" | "active" | "completed";

export default function InterviewsPage() {
  useDocumentTitle("Interviews");
  const navigate = useNavigate();
  const [rows, setRows] = useState<SessionSummary[] | null>(null);
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<Filter>("all");
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    setRefreshing(true);
    try {
      setRows(await api.sessions(100));
    } catch (e) {
      toast.error("Couldn't load interviews", { description: (e as Error).message });
      setRows((r) => r ?? []);
    } finally {
      setRefreshing(false);
    }
  }, []);
  useEffect(() => {
    void load();
  }, [load]);

  const counts = useMemo(
    () => ({
      all: rows?.length ?? 0,
      active: rows?.filter((r) => r.status === "active").length ?? 0,
      completed: rows?.filter((r) => r.status === "completed").length ?? 0,
    }),
    [rows],
  );
  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (rows ?? []).filter(
      (r) =>
        (filter === "all" || r.status === filter) &&
        (!q || r.candidate_id.toLowerCase().includes(q) || r.job_title.toLowerCase().includes(q)),
    );
  }, [rows, query, filter]);

  return (
    <>
      <PageHeader
        crumbs={[{ label: "Dashboard", to: "/" }, { label: "Interviews" }]}
        title="Interviews"
        description="Every interview, live or finished. Open one to watch the transcript and the signals behind each follow-up."
        actions={
          <>
            <Button variant="outline" asChild>
              <Link to="/sets">
                <WandSparkles /> From a question set
              </Link>
            </Button>
            <Button asChild>
              <Link to="/interviews/new">
                <Plus /> New interview
              </Link>
            </Button>
          </>
        }
      />

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div className="relative w-full max-w-xs">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search candidate or role" className="pl-9" aria-label="Search interviews" />
        </div>
        <Tabs value={filter} onValueChange={(v) => setFilter(v as Filter)}>
          <TabsList>
            {(["all", "active", "completed"] as const).map((f) => (
              <TabsTrigger key={f} value={f} className="gap-1.5 text-xs">
                {f === "all" ? "All" : f === "active" ? "In progress" : "Completed"}
                <span className="tabular rounded-full bg-muted px-1.5 text-[10px] text-muted-foreground">{counts[f]}</span>
              </TabsTrigger>
            ))}
          </TabsList>
        </Tabs>
        <Button variant="ghost" size="icon" className="ml-auto" onClick={() => void load()} aria-label="Refresh">
          <RefreshCw className={cn(refreshing && "animate-spin")} />
        </Button>
      </div>

      <Card className="overflow-hidden">
        <div className="hidden grid-cols-[minmax(0,2.2fr)_minmax(0,2fr)_9rem_8rem_6rem_7.5rem] gap-4 border-b bg-muted/40 px-4 py-2.5 text-[11px] font-medium uppercase tracking-wide text-muted-foreground md:grid">
          <span>Candidate</span>
          <span>Role</span>
          <span>Progress</span>
          <span>Status</span>
          <span>Started</span>
          <span className="text-right">Links</span>
        </div>
        {rows === null ? (
          <div className="space-y-2 p-4">
            {[0, 1, 2, 3, 4].map((i) => (
              <Skeleton key={i} className="h-11 w-full" />
            ))}
          </div>
        ) : visible.length === 0 ? (
          <div className="p-6">
            <EmptyState
              icon={Users}
              title={rows.length ? "No interviews match" : "No interviews yet"}
              action={!rows.length && <Button asChild><Link to="/interviews/new"><Plus /> New interview</Link></Button>}
            >
              {rows.length ? "Try a different search or filter." : "Create one from a role profile or a JD question set."}
            </EmptyState>
          </div>
        ) : (
          <ul className="divide-y">
            <AnimatePresence initial={false}>
              {visible.map((s, i) => (
                <motion.li
                  key={s.session_id}
                  layout
                  initial={{ opacity: 0, y: 6 }}
                  animate={{ opacity: 1, y: 0, transition: { delay: Math.min(i, 12) * 0.025 } }}
                  exit={{ opacity: 0 }}
                  onClick={() => navigate(`/review/${s.session_id}`)}
                  className="group grid cursor-pointer grid-cols-[minmax(0,1fr)_auto] items-center gap-4 px-4 py-3 transition-colors hover:bg-muted/40 md:grid-cols-[minmax(0,2.2fr)_minmax(0,2fr)_9rem_8rem_6rem_7.5rem]"
                >
                  <div className="flex min-w-0 items-center gap-3">
                    <InitialsAvatar name={s.candidate_id} className="size-9" />
                    <div className="min-w-0">
                      <Link to={`/review/${s.session_id}`} onClick={(e) => e.stopPropagation()} className="block truncate text-sm font-medium hover:underline">
                        {s.candidate_id}
                      </Link>
                      <span className="block truncate text-xs text-muted-foreground md:hidden">{s.job_title}</span>
                    </div>
                  </div>
                  <div className="hidden min-w-0 items-center gap-2 md:flex">
                    <span className="truncate text-sm">{s.job_title}</span>
                    {s.source === "question_set" && <Badge variant="violet" className="shrink-0">JD set</Badge>}
                  </div>
                  <div className="hidden md:block">
                    <div className="h-1.5 overflow-hidden rounded-full bg-muted">
                      <div className="h-full rounded-full bg-primary transition-[width] duration-700" style={{ width: `${s.total_questions ? (s.completed_questions / s.total_questions) * 100 : 0}%` }} />
                    </div>
                    <span className="mt-1 block text-[11px] tabular text-muted-foreground">
                      {s.completed_questions} of {s.total_questions}
                    </span>
                  </div>
                  <div className="hidden md:block">
                    <SessionStatus status={s.status} />
                  </div>
                  <time className="hidden text-xs text-muted-foreground md:block" dateTime={s.created_at} title={new Date(s.created_at).toLocaleString()}>
                    {relativeTime(s.created_at)}
                  </time>
                  <div className="flex items-center justify-end gap-1" onClick={(e) => e.stopPropagation()}>
                    {s.status === "active" ? (
                      <>
                        <CopyButton value={examUrl(s.session_id)} label="Text" copiedLabel="Copied" className="h-7 px-2" />
                        <Tooltip>
                          <TooltipTrigger asChild>
                            <Button variant="ghost" size="icon" className="size-7" asChild>
                              <a href={voiceUrl(s.session_id)} target="_blank" rel="noreferrer" aria-label="Open voice interview">
                                <Mic />
                              </a>
                            </Button>
                          </TooltipTrigger>
                          <TooltipContent>Open voice interview</TooltipContent>
                        </Tooltip>
                      </>
                    ) : (
                      <span className="flex items-center gap-1 text-xs text-muted-foreground opacity-0 transition-opacity group-hover:opacity-100">
                        Review <ArrowUpRight className="size-3.5" />
                      </span>
                    )}
                  </div>
                </motion.li>
              ))}
            </AnimatePresence>
          </ul>
        )}
      </Card>
    </>
  );
}
