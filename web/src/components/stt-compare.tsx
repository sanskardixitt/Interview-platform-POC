// Same recording, every speech-to-text vendor, side by side: transcript, word differences,
// accuracy (WER against what was actually said, or agreement between vendors), latency, cost.

import { useMemo, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { toast } from "sonner";
import { Check, ChevronDown, Crown, Gauge, Loader2, PlayCircle, Timer, Wallet } from "lucide-react";
import { api, ApiError, type CompareRow } from "@/lib/api";
import { agreement, diffAgainst, wer } from "@/lib/wer";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Textarea } from "@/components/ui/form-controls";
import { InfoButton } from "@/components/inspector";

const usd = (n: number) => (n === 0 ? "$0" : n < 0.01 ? `$${n.toFixed(5)}` : `$${n.toFixed(4)}`);
const pct = (n: number) => `${Math.round(n * 100)}%`;

export function SttCompare({
  sourceEventId,
  initial,
  audioUrl,
  onUse,
  className,
}: {
  sourceEventId: string;
  /** Results already stored (e.g. on the Review page), so nothing has to be re-run. */
  initial?: CompareRow[];
  audioUrl?: string | null;
  /** When set, each row gets "Use this transcript". */
  onUse?: (row: CompareRow) => void;
  className?: string;
}) {
  const [rows, setRows] = useState<CompareRow[] | null>(initial && initial.length > 1 ? initial : null);
  const [running, setRunning] = useState(false);
  const [reference, setReference] = useState("");
  const [showRef, setShowRef] = useState(false);
  const [newCost, setNewCost] = useState<number | null>(null);

  const run = async () => {
    setRunning(true);
    try {
      const out = await api.compareStt(sourceEventId, { reference: reference.trim() || null });
      setRows(out.results);
      setNewCost(out.new_cost_usd);
    } catch (e) {
      toast.error("Couldn't compare vendors", { description: e instanceof ApiError ? e.message : undefined });
    } finally {
      setRunning(false);
    }
  };

  const scored = useMemo(() => {
    if (!rows) return [];
    const ok = rows.filter((r) => r.status === "ok");
    const agree = agreement(ok.map((r) => r.text));
    const ref = reference.trim();
    return rows
      .map((r) => {
        const k = ok.indexOf(r);
        return { ...r, agreement: k >= 0 ? agree[k] : null, wer: ref && r.status === "ok" ? wer(ref, r.text) : null };
      })
      .sort((a, b) =>
        a.status !== b.status ? (a.status === "ok" ? -1 : 1) : ref ? (a.wer ?? 9) - (b.wer ?? 9) : (b.agreement ?? -1) - (a.agreement ?? -1),
      );
  }, [rows, reference]);

  const ok = scored.filter((r) => r.status === "ok");
  const best = ok[0]?.event_id;
  const fastest = ok.length ? ok.reduce((a, b) => (b.latency_ms < a.latency_ms ? b : a)).event_id : null;
  const cheapest = ok.length ? ok.reduce((a, b) => (b.cost_usd < a.cost_usd ? b : a)).event_id : null;
  const base = reference.trim() || rows?.find((r) => r.is_original)?.text || "";

  return (
    <div className={cn("space-y-3 rounded-xl border bg-card p-4", className)}>
      <div className="flex flex-wrap items-center gap-2">
        <Gauge className="size-4 text-violet-500" />
        <p className="text-sm font-semibold">Compare speech-to-text vendors</p>
        <span className="text-xs text-muted-foreground">same recording, every enabled vendor, in parallel</span>
        <span className="ml-auto flex items-center gap-1">
          <InfoButton tag="stt-compare" />
          {audioUrl && (
            <Button variant="ghost" size="sm" className="h-7" onClick={() => void new Audio(audioUrl).play()}>
              <PlayCircle /> Play recording
            </Button>
          )}
        </span>
      </div>

      <div>
        <button type="button" onClick={() => setShowRef((v) => !v)} className="flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground">
          <ChevronDown className={cn("size-3.5 transition-transform", showRef && "rotate-180")} />
          {reference.trim() ? "Reference added: ranking by word error rate" : "Add what was actually said, for an exact error rate (optional)"}
        </button>
        <AnimatePresence initial={false}>
          {showRef && (
            <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} className="overflow-hidden">
              <Textarea
                value={reference}
                onChange={(e) => setReference(e.target.value)}
                placeholder="Type exactly what was said. Scores update instantly; no extra vendor calls."
                className="mt-2 min-h-20 text-sm"
              />
            </motion.div>
          )}
        </AnimatePresence>
      </div>

      {!rows ? (
        <Button onClick={run} disabled={running} className="w-full">
          {running ? <Loader2 className="animate-spin" /> : <Gauge />}
          {running ? "Transcribing with every vendor…" : "Run comparison"}
        </Button>
      ) : (
        <>
          <p className="text-[11px] text-muted-foreground">
            {reference.trim()
              ? "Ranked by word error rate against your reference (lower is better). Highlighted words differ from it."
              : "No reference: ranked by agreement with the other vendors (the odd one out usually misheard). Highlighted words differ from the original transcript."}
          </p>
          <ul className="space-y-2">
            {scored.map((r, i) => (
              <motion.li
                key={r.event_id}
                initial={{ opacity: 0, y: 6 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ delay: i * 0.05 }}
                className={cn("rounded-lg border p-3", r.event_id === best && "border-success/50 bg-success/[0.04]", r.status !== "ok" && "opacity-70")}
              >
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <span className="text-sm font-medium">{r.label}</span>
                  <span className="text-muted-foreground">{r.model}</span>
                  {r.is_original && <Badge variant="outline">Original</Badge>}
                  {r.event_id === best && (
                    <Badge variant="success" className="gap-1">
                      <Crown className="size-3" /> {reference.trim() ? "Most accurate" : "Most agreed"}
                    </Badge>
                  )}
                  {r.event_id === fastest && <Badge variant="info">Fastest</Badge>}
                  {r.event_id === cheapest && <Badge variant="violet">Cheapest</Badge>}
                  <span className="ml-auto flex items-center gap-3 tabular text-muted-foreground">
                    {r.status === "ok" &&
                      (r.wer !== null ? (
                        <span title="Word error rate vs your reference">
                          WER <b className={cn(r.wer <= 0.1 ? "text-success" : r.wer <= 0.25 ? "text-warning" : "text-destructive")}>{pct(r.wer)}</b>
                        </span>
                      ) : r.agreement !== null ? (
                        <span title="Similarity to the other vendors' transcripts">
                          Agreement <b className="text-foreground">{pct(r.agreement)}</b>
                        </span>
                      ) : null)}
                    <span className="flex items-center gap-1">
                      <Timer className="size-3" /> {(r.latency_ms / 1000).toFixed(1)} s
                    </span>
                    <span className="flex items-center gap-1">
                      <Wallet className="size-3" /> {usd(r.cost_usd)}
                      {r.is_original && <span className="text-[10px]">(already paid)</span>}
                    </span>
                  </span>
                </div>
                {r.status === "ok" ? (
                  <p className="mt-2 text-sm leading-6">
                    {(r.is_original && !reference.trim() ? diffAgainst(r.text, r.text) : diffAgainst(base, r.text)).map((t, k) =>
                      t.changed ? (
                        <mark key={k} className="rounded bg-amber-500/20 px-0.5 text-foreground">
                          {t.word}
                        </mark>
                      ) : (
                        <span key={k}>{t.word}</span>
                      ),
                    )}
                  </p>
                ) : (
                  <p className="mt-2 text-xs text-destructive">{r.error}</p>
                )}
                {onUse && r.status === "ok" && (
                  <div className="mt-2 flex justify-end">
                    <Button size="sm" variant="outline" className="h-7" onClick={() => onUse(r)}>
                      <Check /> Use this transcript
                    </Button>
                  </div>
                )}
              </motion.li>
            ))}
          </ul>
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>
              {newCost !== null ? `This comparison cost ${usd(newCost)} (list prices). ` : ""}
              Keyword boosts were the same for every vendor.
            </span>
            <Button variant="ghost" size="sm" className="h-7" onClick={run} disabled={running}>
              {running ? <Loader2 className="animate-spin" /> : <Gauge />} Run again
            </Button>
          </div>
        </>
      )}
    </div>
  );
}
