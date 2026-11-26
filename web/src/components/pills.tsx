// Status pills used across the recruiter app.
import { cn } from "@/lib/utils";
import type { SetStatus } from "@/lib/api";

const BASE = "inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-0.5 text-[11px] font-medium";

export function SessionStatus({ status }: { status: "active" | "completed" }) {
  return status === "active" ? (
    <span className={cn(BASE, "bg-sky-500/10 text-sky-700 dark:text-sky-300")}>
      <span className="relative flex size-1.5">
        <span className="absolute inline-flex size-full animate-ping rounded-full bg-sky-500 opacity-60" />
        <span className="relative inline-flex size-1.5 rounded-full bg-sky-500" />
      </span>
      In progress
    </span>
  ) : (
    <span className={cn(BASE, "bg-success/10 text-success")}>
      <span className="size-1.5 rounded-full bg-success" /> Completed
    </span>
  );
}

const SET: Record<SetStatus, { label: string; cls: string; pulse?: boolean }> = {
  generating: { label: "Suggesting", cls: "bg-sky-500/10 text-sky-700 dark:text-sky-300", pulse: true },
  review: { label: "Needs review", cls: "bg-warning/10 text-warning" },
  preparing: { label: "Writing signals", cls: "bg-sky-500/10 text-sky-700 dark:text-sky-300", pulse: true },
  ready: { label: "Ready", cls: "bg-success/10 text-success" },
  failed: { label: "Failed", cls: "bg-destructive/10 text-destructive" },
};

export function SetStatusPill({ status, stalled }: { status: SetStatus; stalled?: boolean }) {
  const s = stalled ? { label: "Stalled", cls: "bg-destructive/10 text-destructive" } : SET[status];
  return (
    <span className={cn(BASE, s.cls)}>
      <span className={cn("size-1.5 rounded-full bg-current", "pulse" in s && s.pulse && "animate-pulse")} />
      {s.label}
    </span>
  );
}
