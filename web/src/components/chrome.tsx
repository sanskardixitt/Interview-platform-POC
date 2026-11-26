import { useEffect, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { cn } from "@/lib/utils";
import { ThemeToggle } from "@/components/theme";

export function Mark({ className }: { className?: string }) {
  return (
    <span
      aria-hidden
      className={cn(
        "grid size-7 place-items-center rounded-lg bg-brand-gradient text-white shadow-sm",
        className,
      )}
    >
      <svg viewBox="0 0 16 16" className="size-3.5" fill="none">
        <path d="M3 5h10M3 8h6.5M3 11h8" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
      </svg>
    </span>
  );
}

export function useDocumentTitle(title: string) {
  useEffect(() => {
    document.title = title;
  }, [title]);
}

/** Sticky, translucent top bar shared by every screen. */
export function TopBar({
  left,
  center,
  right,
  mobileBelow,
  className,
}: {
  left?: ReactNode;
  center?: ReactNode;
  right?: ReactNode;
  /** Shown under the bar on small screens, where `center` is hidden. */
  mobileBelow?: ReactNode;
  className?: string;
}) {
  return (
    <header
      className={cn(
        "sticky top-0 z-40 border-b bg-background/80 backdrop-blur supports-[backdrop-filter]:bg-background/65",
        className,
      )}
    >
      <div className="mx-auto flex h-14 max-w-6xl items-center gap-3 px-4 sm:px-6">
        <div className="flex min-w-0 flex-1 items-center gap-2.5">{left}</div>
        {center && <div className="hidden min-w-0 flex-[2] justify-center md:flex">{center}</div>}
        <div className="flex flex-1 items-center justify-end gap-1.5">
          {right}
          <ThemeToggle />
        </div>
      </div>
      {mobileBelow && <div className="px-4 pb-2.5 md:hidden">{mobileBelow}</div>}
    </header>
  );
}

export function ConsoleBrand() {
  return (
    <Link
      to="/"
      className="flex items-center gap-2.5 rounded-md text-sm font-semibold tracking-tight focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
    >
      <Mark />
      <span>Interviews</span>
      <span className="hidden rounded-md border px-1.5 py-0.5 text-[10px] font-medium text-muted-foreground sm:inline">
        Recruiter
      </span>
    </Link>
  );
}
