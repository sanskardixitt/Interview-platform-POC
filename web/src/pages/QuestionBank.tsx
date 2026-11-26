import { useEffect, useMemo, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { Archive, Briefcase, ChevronDown, Clock, Library, Search } from "lucide-react";
import { api, type BankSummary, type BankFamily } from "@/lib/api";
import { cn, humanize } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { Input, Skeleton } from "@/components/ui/form-controls";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue, Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/radix";
import { PageHeader, stagger } from "@/components/shell";
import { KindBadge } from "@/components/status";
import { useDocumentTitle } from "@/components/chrome";

export default function QuestionBankPage() {
  useDocumentTitle("Question bank");
  const [bank, setBank] = useState<BankSummary | null>(null);
  const [query, setQuery] = useState("");
  const [competency, setCompetency] = useState("all");
  const [level, setLevel] = useState("all");

  useEffect(() => {
    api.bank().then(setBank).catch(() => setBank(null));
  }, []);

  const labels = useMemo(() => Object.fromEntries((bank?.competencies ?? []).map((c) => [c.id, c.label])), [bank]);
  const families = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (bank?.questions ?? []).filter(
      (f) =>
        (competency === "all" || f.competency === competency) &&
        (level === "all" || f.level === level) &&
        (!q || f.family_id.includes(q) || f.tags.some((t) => t.includes(q)) || f.prompts.some((p) => p.prompt.toLowerCase().includes(q))),
    );
  }, [bank, query, competency, level]);

  return (
    <>
      <PageHeader
        crumbs={[{ label: "Dashboard", to: "/" }, { label: "Question bank" }]}
        title="Question bank"
        description="Reviewed questions with fixed scoring signals. Role-profile interviews draw from here; every file is validated in CI before it can reach a candidate."
        actions={bank && <Badge variant="outline">library {bank.library_version}</Badge>}
      />
      {!bank ? (
        <Skeleton className="h-96 w-full rounded-xl" />
      ) : (
        <Tabs defaultValue="questions">
          <TabsList className="mb-4">
            <TabsTrigger value="questions">
              <Library className="size-4" /> Questions <span className="tabular text-xs text-muted-foreground">{bank.questions.length}</span>
            </TabsTrigger>
            <TabsTrigger value="roles">
              <Briefcase className="size-4" /> Role profiles <span className="tabular text-xs text-muted-foreground">{bank.jobs.length}</span>
            </TabsTrigger>
          </TabsList>

          <TabsContent value="questions" className="space-y-4">
            <div className="flex flex-wrap items-center gap-3">
              <div className="relative w-full max-w-xs">
                <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
                <Input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search text or tags" className="pl-9" />
              </div>
              <Select value={competency} onValueChange={setCompetency}>
                <SelectTrigger className="w-56">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">All competencies</SelectItem>
                  {bank.competencies.map((c) => (
                    <SelectItem key={c.id} value={c.id}>
                      {c.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Tabs value={level} onValueChange={setLevel}>
                <TabsList>
                  {["all", "mid", "senior"].map((l) => (
                    <TabsTrigger key={l} value={l} className="text-xs capitalize">
                      {l}
                    </TabsTrigger>
                  ))}
                </TabsList>
              </Tabs>
              <span className="ml-auto text-xs text-muted-foreground">{families.length} shown</span>
            </div>
            <motion.ul key={`${competency}-${level}`} variants={stagger.container} initial="hidden" animate="show" className="space-y-2">
              {families.map((f) => (
                <motion.li key={f.family_id} variants={stagger.item}>
                  <FamilyCard f={f} label={labels[f.competency] ?? humanize(f.competency)} />
                </motion.li>
              ))}
            </motion.ul>
          </TabsContent>

          <TabsContent value="roles">
            <motion.ul variants={stagger.container} initial="hidden" animate="show" className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
              {bank.jobs.map((j) => (
                <motion.li key={j.job_id} variants={stagger.item}>
                  <Card className="h-full">
                    <CardContent className="space-y-4 p-5">
                      <div>
                        <p className="font-semibold">{j.title}</p>
                        <p className="text-xs capitalize text-muted-foreground">
                          {j.level} · {j.competencies?.length} competencies · up to {j.max_followups_per_question} follow-ups
                        </p>
                      </div>
                      <ul className="space-y-2.5">
                        {j.competencies?.map((c) => (
                          <li key={c.competency} className="space-y-1">
                            <div className="flex items-center gap-2 text-xs">
                              <span className="font-medium">{labels[c.competency] ?? humanize(c.competency)}</span>
                              {c.must_have && <Badge variant="outline" className="px-1.5 py-0 text-[10px]">must</Badge>}
                              <span className="ml-auto tabular text-muted-foreground">{c.weight}%</span>
                            </div>
                            <div className="h-1 overflow-hidden rounded-full bg-muted">
                              <div className="h-full rounded-full bg-brand-gradient" style={{ width: `${c.weight}%` }} />
                            </div>
                          </li>
                        ))}
                      </ul>
                    </CardContent>
                  </Card>
                </motion.li>
              ))}
            </motion.ul>
          </TabsContent>
        </Tabs>
      )}
    </>
  );
}

function FamilyCard({ f, label }: { f: BankFamily; label: string }) {
  const [open, setOpen] = useState(false);
  const retired = f.status !== "approved";
  return (
    <Card className={cn("overflow-hidden transition-shadow hover:shadow-md", retired && "opacity-70")}>
      <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open} className="w-full p-4 text-left">
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <Badge variant="secondary">{label}</Badge>
          <Badge variant="outline" className="capitalize">{f.level}</Badge>
          <span className="inline-flex gap-0.5" aria-label={`Difficulty ${f.difficulty} of 5`}>
            {[1, 2, 3, 4, 5].map((i) => (
              <span key={i} className={cn("size-1.5 rounded-full", i <= f.difficulty ? "bg-foreground/70" : "bg-muted-foreground/25")} />
            ))}
          </span>
          <span className="flex items-center gap-1 text-muted-foreground">
            <Clock className="size-3" /> {f.minutes} min
          </span>
          {retired && (
            <Badge variant="destructive" className="gap-1">
              <Archive className="size-3" /> {f.status}
              {f.retired_reason ? `: ${f.retired_reason}` : ""}
            </Badge>
          )}
          <code className="ml-auto text-[11px] text-muted-foreground">{f.ref}</code>
          <ChevronDown className={cn("size-4 text-muted-foreground transition-transform", open && "rotate-180")} />
        </div>
        <p className="mt-2 text-[15px] leading-6">{f.prompts[0]?.prompt}</p>
      </button>
      <AnimatePresence initial={false}>
        {open && (
          <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} className="overflow-hidden">
            <div className="grid gap-4 border-t bg-muted/30 p-4 text-sm md:grid-cols-2">
              <div className="space-y-2">
                <p className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">Scoring signals</p>
                {f.signals.map((s) => (
                  <div key={s.id} className="space-y-0.5">
                    <span className="flex items-center gap-2">
                      <KindBadge kind={s.kind} /> <span className="font-medium">{humanize(s.id)}</span>
                    </span>
                    <p className="text-xs text-muted-foreground">{s.description}</p>
                  </div>
                ))}
              </div>
              <div className="space-y-2">
                <p className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">Variants</p>
                {f.prompts.map((p) => (
                  <p key={p.variant_id} className="text-xs">
                    <b>{p.label}:</b> <span className="text-muted-foreground">{p.prompt}</span>
                  </p>
                ))}
                <p className="pt-1 text-[11px] font-medium uppercase tracking-wide text-muted-foreground">Extension</p>
                <p className="text-xs text-muted-foreground">{f.extend}</p>
                <p className="text-xs text-muted-foreground">Tags: {f.tags.join(", ")}</p>
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </Card>
  );
}
