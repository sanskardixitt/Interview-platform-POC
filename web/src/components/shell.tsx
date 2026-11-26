// Recruiter app shell: collapsible sidebar, top bar with ⌘K search, command palette,
// and a soft page transition on every route change.

import { Suspense, useCallback, useEffect, useState, type ReactNode } from "react";
import { Link, NavLink, useLocation, useNavigate, useOutlet } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import {
  Activity,
  BookOpenText,
  ChevronsLeft,
  ExternalLink,
  FileText,
  HeartPulse,
  LayoutDashboard,
  Library,
  Menu,
  Moon,
  Plus,
  Search,
  Sun,
  Users,
  WandSparkles,
} from "lucide-react";
import { api, sets, type QuestionSetSummary, type SessionSummary } from "@/lib/api";
import { cn, isMac } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/overlay";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/radix";
import {
  Avatar,
  AvatarFallback,
  CommandDialog,
  CommandGroup,
  CommandItem,
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
  InitialsAvatar,
} from "@/components/ui/primitives";
import { useTheme } from "@/components/theme";
import { InspectorButton, openInspector, useInspectorEnabled } from "@/components/inspector";

const NAV = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/interviews", label: "Interviews", icon: Users },
  { to: "/sets", label: "Question sets", icon: WandSparkles },
  { to: "/bank", label: "Question bank", icon: Library },
];

const COLLAPSE_KEY = "shell-collapsed";

export function BrandMark({ className }: { className?: string }) {
  return (
    <span aria-hidden className={cn("grid size-8 shrink-0 place-items-center rounded-xl bg-brand-gradient text-white shadow-sm shadow-brand/30", className)}>
      <svg viewBox="0 0 16 16" className="size-4" fill="none">
        <path d="M3 5h10M3 8h6.5M3 11h8" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
      </svg>
    </span>
  );
}

/* ================================================================== shell */

export function AppShell() {
  const outlet = useOutlet();
  const location = useLocation();
  const [collapsed, setCollapsed] = useState(() => {
    try {
      return localStorage.getItem(COLLAPSE_KEY) === "1";
    } catch {
      return false;
    }
  });
  const [mobileOpen, setMobileOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);

  useEffect(() => {
    try {
      localStorage.setItem(COLLAPSE_KEY, collapsed ? "1" : "0");
    } catch {
      /* ignore */
    }
  }, [collapsed]);

  useEffect(() => setMobileOpen(false), [location.pathname]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((o) => !o);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return (
    <div
      className="flex min-h-dvh bg-background"
      style={{ ["--sidebar-w" as string]: collapsed ? "68px" : "248px" }}
    >
      {/* Desktop sidebar */}
      <motion.aside
        initial={false}
        animate={{ width: collapsed ? 68 : 248 }}
        transition={{ type: "spring", stiffness: 400, damping: 40 }}
        className="sticky top-0 hidden h-dvh shrink-0 flex-col border-r bg-sidebar md:flex"
      >
        <SidebarContent collapsed={collapsed} onToggle={() => setCollapsed((c) => !c)} />
      </motion.aside>

      {/* Mobile sidebar */}
      <Sheet open={mobileOpen} onOpenChange={setMobileOpen}>
        <SheetContent className="left-0 right-auto w-72 border-l-0 border-r sm:max-w-xs data-[state=closed]:slide-out-to-left data-[state=open]:slide-in-from-left">
          <SheetTitle className="sr-only">Navigation</SheetTitle>
          <SidebarContent collapsed={false} />
        </SheetContent>
      </Sheet>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-2 border-b bg-background/80 px-3 backdrop-blur supports-[backdrop-filter]:bg-background/65 sm:px-5">
          <Button variant="ghost" size="icon" className="md:hidden" onClick={() => setMobileOpen(true)} aria-label="Open navigation">
            <Menu />
          </Button>
          <button
            type="button"
            onClick={() => setPaletteOpen(true)}
            className="flex h-9 w-full max-w-sm items-center gap-2 rounded-lg border bg-muted/40 px-3 text-sm text-muted-foreground transition-colors hover:bg-muted/70"
          >
            <Search className="size-4" />
            <span className="flex-1 text-left">Search or jump to…</span>
            <kbd className="hidden rounded border bg-background px-1.5 py-0.5 font-sans text-[10px] font-medium sm:inline">
              {isMac ? "⌘" : "Ctrl"} K
            </kbd>
          </button>
          <div className="ml-auto flex items-center gap-1.5">
            <InspectorButton />
            <ThemeButton />
          </div>
        </header>
        <main className="flex-1">
          <motion.div
            key={location.pathname}
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.28, ease: [0.22, 1, 0.36, 1] }}
            className="mx-auto w-full max-w-6xl px-4 py-6 sm:px-6 sm:py-8"
          >
            <Suspense fallback={<PageSkeleton />}>{outlet}</Suspense>
          </motion.div>
        </main>
      </div>

      <CommandPalette open={paletteOpen} onOpenChange={setPaletteOpen} />
    </div>
  );
}

function ThemeButton() {
  const { theme, toggle } = useTheme();
  return (
    <Button variant="ghost" size="icon" onClick={toggle} aria-label="Toggle theme" className="text-muted-foreground">
      <AnimatePresence mode="wait" initial={false}>
        <motion.span
          key={theme}
          initial={{ rotate: -90, opacity: 0, scale: 0.6 }}
          animate={{ rotate: 0, opacity: 1, scale: 1 }}
          exit={{ rotate: 90, opacity: 0, scale: 0.6 }}
          transition={{ duration: 0.18 }}
        >
          {theme === "dark" ? <Sun className="size-4" /> : <Moon className="size-4" />}
        </motion.span>
      </AnimatePresence>
    </Button>
  );
}

/* ================================================================== sidebar */

function SidebarContent({ collapsed, onToggle }: { collapsed: boolean; onToggle?: () => void }) {
  const navigate = useNavigate();
  return (
    <div className="flex h-full flex-col">
      <div className={cn("flex h-14 items-center gap-2.5 border-b px-4", collapsed && "justify-center px-0")}>
        <Link to="/" className="flex items-center gap-2.5 rounded-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
          <BrandMark />
          {!collapsed && (
            <span className="leading-tight">
              <span className="block text-sm font-semibold tracking-tight">Interviews</span>
              <span className="block text-[11px] text-muted-foreground">Follow-up interview POC</span>
            </span>
          )}
        </Link>
      </div>

      <div className={cn("p-3", collapsed && "px-2")}>
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button className={cn("w-full shadow-sm shadow-primary/20", collapsed && "px-0")} aria-label="Create">
              <Plus />
              {!collapsed && "Create"}
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start" className="w-64">
            <DropdownMenuItem onSelect={() => navigate("/interviews/new")}>
              <Users />
              <span>
                <span className="block font-medium">Interview from a role profile</span>
                <span className="block text-xs text-muted-foreground">Planner picks reviewed bank questions</span>
              </span>
            </DropdownMenuItem>
            <DropdownMenuItem onSelect={() => navigate("/sets/new")}>
              <WandSparkles />
              <span>
                <span className="block font-medium">Question set from a JD</span>
                <span className="block text-xs text-muted-foreground">~50 suggestions, you keep 20+</span>
              </span>
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>

      <nav className={cn("flex-1 space-y-0.5 px-3", collapsed && "px-2")} aria-label="Main">
        {NAV.map((item) => (
          <NavItem key={item.to} {...item} collapsed={collapsed} />
        ))}
      </nav>

      <div className={cn("space-y-1 border-t p-3", collapsed && "px-2")}>
        {onToggle && (
          <Button variant="ghost" size="sm" className={cn("w-full justify-start text-muted-foreground", collapsed && "justify-center px-0")} onClick={onToggle}>
            <motion.span animate={{ rotate: collapsed ? 180 : 0 }} className="grid">
              <ChevronsLeft className="size-4" />
            </motion.span>
            {!collapsed && "Collapse"}
          </Button>
        )}
        <UserMenu collapsed={collapsed} />
      </div>
    </div>
  );
}

function NavItem({ to, label, icon: Icon, end, collapsed }: { to: string; label: string; icon: typeof Users; end?: boolean; collapsed: boolean }) {
  const link = (
    <NavLink
      to={to}
      end={end}
      className={({ isActive }) =>
        cn(
          "relative flex h-9 items-center gap-3 rounded-lg px-3 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
          isActive ? "text-foreground" : "text-muted-foreground hover:bg-muted/60 hover:text-foreground",
          collapsed && "justify-center px-0",
        )
      }
    >
      {({ isActive }) => (
        <>
          {isActive && (
            <motion.span
              layoutId="nav-active"
              className="absolute inset-0 rounded-lg border bg-background shadow-sm"
              transition={{ type: "spring", stiffness: 500, damping: 38 }}
            />
          )}
          <Icon className={cn("relative size-4 shrink-0", isActive && "text-primary")} />
          {!collapsed && <span className="relative truncate">{label}</span>}
        </>
      )}
    </NavLink>
  );
  if (!collapsed) return link;
  return (
    <Tooltip>
      <TooltipTrigger asChild>{link}</TooltipTrigger>
      <TooltipContent side="right">{label}</TooltipContent>
    </Tooltip>
  );
}

function UserMenu({ collapsed }: { collapsed: boolean }) {
  const { theme, toggle } = useTheme();
  const inspector = useInspectorEnabled();
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button
          type="button"
          className={cn("flex w-full items-center gap-2.5 rounded-lg p-1.5 text-left transition-colors hover:bg-muted/60", collapsed && "justify-center")}
        >
          <Avatar className="size-8">
            <AvatarFallback className="bg-brand-gradient text-white">RC</AvatarFallback>
          </Avatar>
          {!collapsed && (
            <span className="min-w-0 leading-tight">
              <span className="block truncate text-sm font-medium">Recruiter</span>
              <span className="block truncate text-[11px] text-muted-foreground">POC workspace</span>
            </span>
          )}
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent side="top" align="start" className="w-56">
        <DropdownMenuLabel>POC workspace</DropdownMenuLabel>
        <DropdownMenuItem onSelect={toggle}>
          {theme === "dark" ? <Sun /> : <Moon />} {theme === "dark" ? "Light theme" : "Dark theme"}
        </DropdownMenuItem>
        {inspector && (
          <DropdownMenuItem onSelect={() => openInspector()}>
            <Activity /> API inspector
          </DropdownMenuItem>
        )}
        <DropdownMenuSeparator />
        <DropdownMenuItem onSelect={() => window.open("/docs", "_blank", "noopener")}>
          <BookOpenText /> API docs <ExternalLink className="ml-auto !size-3" />
        </DropdownMenuItem>
        <DropdownMenuItem onSelect={() => window.open("/api/health", "_blank", "noopener")}>
          <HeartPulse /> Health check <ExternalLink className="ml-auto !size-3" />
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

/* ================================================================== command palette */

function CommandPalette({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const navigate = useNavigate();
  const { toggle } = useTheme();
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [setList, setSetList] = useState<QuestionSetSummary[]>([]);

  useEffect(() => {
    if (!open) return;
    api.sessions().then(setSessions).catch(() => {});
    sets.list().then(setSetList).catch(() => {});
  }, [open]);

  const go = useCallback(
    (to: string) => {
      onOpenChange(false);
      navigate(to);
    },
    [navigate, onOpenChange],
  );

  return (
    <CommandDialog open={open} onOpenChange={onOpenChange} placeholder="Search pages, candidates, question sets…">
      <CommandGroup heading="Go to">
        {NAV.map((n) => (
          <CommandItem key={n.to} onSelect={() => go(n.to)}>
            <n.icon /> {n.label}
          </CommandItem>
        ))}
      </CommandGroup>
      <CommandGroup heading="Create">
        <CommandItem onSelect={() => go("/interviews/new")}>
          <Plus /> New interview from a role profile
        </CommandItem>
        <CommandItem onSelect={() => go("/sets/new")}>
          <WandSparkles /> New question set from a JD
        </CommandItem>
      </CommandGroup>
      {sessions.length > 0 && (
        <CommandGroup heading="Candidates">
          {sessions.slice(0, 8).map((s) => (
            <CommandItem key={s.session_id} value={`candidate ${s.candidate_id} ${s.job_title ?? ""}`} onSelect={() => go(`/review/${s.session_id}`)}>
              <InitialsAvatar name={s.candidate_id} className="size-5 text-[9px]" />
              <span className="truncate">{s.candidate_id}</span>
              <span className="ml-auto truncate text-xs text-muted-foreground">{s.job_title}</span>
            </CommandItem>
          ))}
        </CommandGroup>
      )}
      {setList.length > 0 && (
        <CommandGroup heading="Question sets">
          {setList.slice(0, 6).map((q) => (
            <CommandItem key={q.id} value={`set ${q.title} ${q.id}`} onSelect={() => go(`/sets/${q.id}`)}>
              <FileText /> <span className="truncate">{q.title}</span>
              <span className="ml-auto text-xs text-muted-foreground">{q.status}</span>
            </CommandItem>
          ))}
        </CommandGroup>
      )}
      <CommandGroup heading="Actions">
        <CommandItem onSelect={() => (toggle(), onOpenChange(false))}>
          <Moon /> Toggle theme
        </CommandItem>
        <CommandItem onSelect={() => (onOpenChange(false), openInspector())}>
          <Activity /> Open API inspector
        </CommandItem>
      </CommandGroup>
    </CommandDialog>
  );
}

/* ================================================================== page building blocks */

export function Crumbs({ items, className }: { items: { label: string; to?: string }[]; className?: string }) {
  return (
    <nav aria-label="Breadcrumb" className={cn("flex min-w-0 flex-wrap items-center gap-1.5 text-xs text-muted-foreground", className)}>
      {items.map((c, i) => (
        <span key={i} className="flex min-w-0 items-center gap-1.5">
          {i > 0 && <span aria-hidden>/</span>}
          {c.to ? (
            <Link to={c.to} className="transition-colors hover:text-foreground">
              {c.label}
            </Link>
          ) : (
            <span className="truncate text-foreground">{c.label}</span>
          )}
        </span>
      ))}
    </nav>
  );
}

export function PageHeader({
  crumbs,
  title,
  description,
  actions,
  icon,
}: {
  crumbs?: { label: string; to?: string }[];
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  icon?: ReactNode;
}) {
  return (
    <div className="mb-6 space-y-3">
      {crumbs && crumbs.length > 0 && (
        <nav aria-label="Breadcrumb" className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
          {crumbs.map((c, i) => (
            <span key={i} className="flex items-center gap-1.5">
              {i > 0 && <span aria-hidden>/</span>}
              {c.to ? (
                <Link to={c.to} className="transition-colors hover:text-foreground">
                  {c.label}
                </Link>
              ) : (
                <span className="text-foreground">{c.label}</span>
              )}
            </span>
          ))}
        </nav>
      )}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex min-w-0 items-start gap-3">
          {icon}
          <div className="min-w-0">
            <h1 className="text-balance text-2xl font-semibold tracking-tight">{title}</h1>
            {description && <div className="mt-1 max-w-2xl text-sm text-muted-foreground">{description}</div>}
          </div>
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
    </div>
  );
}

export function EmptyState({ icon: Icon, title, children, action }: { icon: typeof Users; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="grid place-items-center rounded-2xl border border-dashed px-6 py-14 text-center">
      <div className="grid size-12 place-items-center rounded-2xl bg-muted">
        <Icon className="size-5 text-muted-foreground" />
      </div>
      <p className="mt-4 text-sm font-semibold">{title}</p>
      {children && <div className="mt-1 max-w-sm text-sm text-muted-foreground">{children}</div>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

/** Stagger children in on mount (lists, card grids). */
export const stagger = {
  container: { hidden: {}, show: { transition: { staggerChildren: 0.04 } } },
  item: { hidden: { opacity: 0, y: 8 }, show: { opacity: 1, y: 0, transition: { duration: 0.3, ease: [0.22, 1, 0.36, 1] } } },
};

function PageSkeleton() {
  return (
    <div className="space-y-4" aria-busy="true">
      <div className="h-7 w-56 animate-pulse rounded-lg bg-muted" />
      <div className="h-4 w-96 max-w-full animate-pulse rounded bg-muted/70" />
      <div className="grid grid-cols-2 gap-3 pt-2 lg:grid-cols-4">
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className="h-28 animate-pulse rounded-xl bg-muted/60" />
        ))}
      </div>
      <div className="h-72 animate-pulse rounded-xl bg-muted/50" />
    </div>
  );
}
