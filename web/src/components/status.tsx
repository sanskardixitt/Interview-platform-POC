import { Badge } from "@/components/ui/badge";
import type { SignalKind, SignalStatus } from "@/lib/api";
import { cn } from "@/lib/utils";

export function StatusBadge({ status }: { status: "active" | "completed" }) {
  return status === "active" ? (
    <Badge variant="info">
      <span className="relative flex size-1.5">
        <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-current opacity-60" />
        <span className="relative inline-flex size-1.5 rounded-full bg-current" />
      </span>
      In progress
    </Badge>
  ) : (
    <Badge variant="success">Completed</Badge>
  );
}

export function KindBadge({ kind }: { kind: SignalKind }) {
  const map = {
    core: { label: "Core", variant: "info" as const },
    supporting: { label: "Supporting", variant: "violet" as const },
    red_flag: { label: "Red flag", variant: "destructive" as const },
  };
  const { label, variant } = map[kind];
  return <Badge variant={variant}>{label}</Badge>;
}

/** Signal status. For red flags, "present" is bad news, so colours flip. */
export function SignalStatusBadge({ status, kind }: { status: SignalStatus; kind: SignalKind }) {
  const bad = kind === "red_flag";
  const variant =
    status === "present" ? (bad ? "destructive" : "success") : status === "partial" ? "warning" : "outline";
  const label = bad ? (status === "absent" ? "Not seen" : "Observed") : status[0].toUpperCase() + status.slice(1);
  return (
    <Badge variant={variant} className={cn(status === "absent" && "border-dashed")}>
      {label}
    </Badge>
  );
}

export function TurnKindBadge({ kind }: { kind: "main" | "probe" | "challenge" | "extend" }) {
  const map = {
    main: { label: "Main question", variant: "secondary" as const },
    probe: { label: "Probe", variant: "info" as const },
    challenge: { label: "Challenge", variant: "warning" as const },
    extend: { label: "Extend", variant: "violet" as const },
  };
  const { label, variant } = map[kind];
  return <Badge variant={variant}>{label}</Badge>;
}
