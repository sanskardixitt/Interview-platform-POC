import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { motion } from "framer-motion";
import { ArrowRight, Layers, Plus, WandSparkles } from "lucide-react";
import { sets, type QuestionSetSummary } from "@/lib/api";
import { relativeTime } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/form-controls";
import { EmptyState, PageHeader, stagger } from "@/components/shell";
import { SetStatusPill } from "@/components/pills";
import { useDocumentTitle } from "@/components/chrome";

const NEXT: Record<string, string> = {
  generating: "Suggestions are being written",
  review: "Pick 20+ questions to approve",
  preparing: "Scoring signals are being written",
  ready: "Match a resume and create interviews",
  failed: "Open to retry",
};

export default function QuestionSetsPage() {
  useDocumentTitle("Question sets");
  const [items, setItems] = useState<QuestionSetSummary[] | null>(null);
  useEffect(() => {
    sets.list().then(setItems).catch(() => setItems([]));
  }, []);

  return (
    <>
      <PageHeader
        crumbs={[{ label: "Dashboard", to: "/" }, { label: "Question sets" }]}
        title="Question sets"
        description="Built from job descriptions: the model suggests ~50 questions across sections, you keep the best 20+, and each candidate gets the ones that fit their resume."
        actions={
          <Button asChild>
            <Link to="/sets/new">
              <Plus /> New from JD
            </Link>
          </Button>
        }
      />
      {items === null ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-44 rounded-xl" />
          ))}
        </div>
      ) : items.length === 0 ? (
        <EmptyState
          icon={WandSparkles}
          title="No question sets yet"
          action={
            <Button asChild>
              <Link to="/sets/new">
                <Plus /> Upload a JD
              </Link>
            </Button>
          }
        >
          Upload a job description (PDF or text). You'll review the suggestions before any candidate sees them.
        </EmptyState>
      ) : (
        <motion.ul variants={stagger.container} initial="hidden" animate="show" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {items.map((q) => {
            const pct = q.suggestions ? Math.min(100, (q.selected / Math.max(20, q.selected)) * 100) : 0;
            return (
              <motion.li key={q.id} variants={stagger.item}>
                <Link to={`/sets/${q.id}`} className="group block h-full">
                  <Card className="flex h-full flex-col p-5 transition-all duration-200 group-hover:-translate-y-0.5 group-hover:shadow-lg">
                    <div className="flex items-start justify-between gap-3">
                      <span className="grid size-10 place-items-center rounded-xl bg-violet-500/10 text-violet-600 dark:text-violet-300">
                        <WandSparkles className="size-5" />
                      </span>
                      <SetStatusPill status={q.status} stalled={q.stalled} />
                    </div>
                    <h3 className="mt-4 line-clamp-2 font-semibold leading-snug">{q.title}</h3>
                    <p className="mt-1 flex items-center gap-1.5 text-xs text-muted-foreground">
                      <Layers className="size-3.5" /> <span className="capitalize">{q.level}</span> · {q.sections} sections · {relativeTime(q.created_at)}
                    </p>
                    <div className="mt-auto pt-5">
                      <div className="flex justify-between text-xs">
                        <span className="text-muted-foreground">Selected</span>
                        <span className="tabular font-medium">
                          {q.selected} / {q.suggestions}
                        </span>
                      </div>
                      <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-muted">
                        <motion.div className="h-full rounded-full bg-brand-gradient" initial={{ width: 0 }} animate={{ width: `${pct}%` }} transition={{ duration: 0.7 }} />
                      </div>
                      <p className="mt-3 flex items-center justify-between text-xs text-muted-foreground">
                        {q.stalled ? "Open to retry" : NEXT[q.status]}
                        <ArrowRight className="size-3.5 transition-transform group-hover:translate-x-0.5" />
                      </p>
                    </div>
                  </Card>
                </Link>
              </motion.li>
            );
          })}
        </motion.ul>
      )}
    </>
  );
}
