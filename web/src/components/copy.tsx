import { useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { Check, Copy } from "lucide-react";
import { toast } from "sonner";
import { Button, type ButtonProps } from "@/components/ui/button";

export function examUrl(sessionId: string) {
  return `${window.location.origin}/app/exam/${sessionId}`;
}

export function voiceUrl(sessionId: string) {
  return `${window.location.origin}/app/voice/${sessionId}`;
}

async function writeClipboard(text: string) {
  if (navigator.clipboard && window.isSecureContext) {
    await navigator.clipboard.writeText(text);
    return;
  }
  // Fallback for non-secure contexts (e.g. LAN IP over http).
  const area = document.createElement("textarea");
  area.value = text;
  area.style.position = "fixed";
  area.style.opacity = "0";
  document.body.appendChild(area);
  area.select();
  document.execCommand("copy");
  area.remove();
}

export function CopyButton({
  value,
  label = "Copy link",
  copiedLabel = "Copied",
  ...props
}: { value: string; label?: string; copiedLabel?: string } & ButtonProps) {
  const [copied, setCopied] = useState(false);
  return (
    <Button
      type="button"
      variant="outline"
      size="sm"
      onClick={async () => {
        try {
          await writeClipboard(value);
          setCopied(true);
          window.setTimeout(() => setCopied(false), 1600);
        } catch {
          toast.error("Couldn't copy. Select the link and copy it manually.");
        }
      }}
      aria-live="polite"
      {...props}
    >
      <AnimatePresence mode="wait" initial={false}>
        <motion.span
          key={copied ? "y" : "n"}
          className="flex items-center gap-1.5"
          initial={{ opacity: 0, scale: 0.9 }}
          animate={{ opacity: 1, scale: 1 }}
          exit={{ opacity: 0, scale: 0.9 }}
          transition={{ duration: 0.12 }}
        >
          {copied ? <Check className="text-success" /> : <Copy />}
          {copied ? copiedLabel : label}
        </motion.span>
      </AnimatePresence>
    </Button>
  );
}
