import { motion, useReducedMotion } from "framer-motion";
import { cn } from "@/lib/utils";

/**
 * Aceternity-style "text generate effect": words fade in from a soft blur, so a
 * new interviewer question reads like it is being spoken. Used only for the
 * question prompt, runs once per prompt (keyed by the caller), finishes in well
 * under a second, and is skipped entirely when the user prefers reduced motion.
 * The full sentence is always in the DOM for screen readers.
 */
export function TextGenerate({ text, className }: { text: string; className?: string }) {
  const reduce = useReducedMotion();
  const words = text.split(" ");
  const step = Math.min(0.035, 0.6 / Math.max(words.length, 1));

  if (reduce) return <p className={className}>{text}</p>;

  return (
    <p className={cn(className)}>
      <span className="sr-only">{text}</span>
      {words.map((word, i) => (
        <motion.span
          key={`${i}-${word}`}
          aria-hidden
          className="inline-block whitespace-pre"
          initial={{ opacity: 0, filter: "blur(6px)", y: 2 }}
          animate={{ opacity: 1, filter: "blur(0px)", y: 0 }}
          transition={{ duration: 0.35, delay: i * step, ease: [0.2, 0.65, 0.3, 0.9] }}
        >
          {word}
          {i < words.length - 1 ? " " : ""}
        </motion.span>
      ))}
    </p>
  );
}
