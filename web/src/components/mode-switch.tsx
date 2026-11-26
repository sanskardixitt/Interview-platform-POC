// "How do you want to answer?" switch shown on both candidate lobbies. The interview
// state lives on the server, so a candidate can switch between typing and speaking
// at any point without losing progress.

import { Link } from "react-router-dom";
import { motion } from "framer-motion";
import { AudioLines, Keyboard } from "lucide-react";
import { cn } from "@/lib/utils";

const MODES = [
  { key: "voice", to: "voice", icon: AudioLines, title: "Speak", hint: "The interviewer reads each question aloud; you answer out loud" },
  { key: "text", to: "exam", icon: Keyboard, title: "Type", hint: "Read the questions and type your answers" },
] as const;

export function AnswerModeSwitch({ sessionId, current }: { sessionId: string; current: "voice" | "text" }) {
  return (
    <div className="space-y-2">
      <p className="text-sm font-medium">How would you like to answer?</p>
      <div role="radiogroup" aria-label="Answer mode" className="grid grid-cols-2 gap-2 rounded-xl border bg-muted/40 p-1.5">
        {MODES.map((m) => {
          const active = m.key === current;
          return (
            <Link
              key={m.key}
              to={`/${m.to}/${sessionId}`}
              replace
              role="radio"
              aria-checked={active}
              className={cn(
                "relative flex items-start gap-2.5 rounded-lg p-3 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                active ? "text-foreground" : "text-muted-foreground hover:text-foreground",
              )}
            >
              {active && (
                <motion.span
                  layoutId="answer-mode"
                  className="absolute inset-0 rounded-lg border bg-background shadow-sm"
                  transition={{ type: "spring", stiffness: 500, damping: 38 }}
                />
              )}
              <span
                className={cn(
                  "relative grid size-8 shrink-0 place-items-center rounded-lg",
                  active ? "bg-brand-gradient text-white" : "bg-muted",
                )}
              >
                <m.icon className="size-4" />
              </span>
              <span className="relative min-w-0">
                <span className="block text-sm font-semibold">{m.title}</span>
                <span className="block text-xs leading-4 text-muted-foreground">{m.hint}</span>
              </span>
            </Link>
          );
        })}
      </div>
    </div>
  );
}
