// Step 1 of a question set: give the JD (upload or paste), start generation.

import { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { FileUp, Loader2, Sparkles, WandSparkles } from "lucide-react";
import { api, ApiError, sets } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label, Textarea } from "@/components/ui/form-controls";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/radix";
import { useDocumentTitle } from "@/components/chrome";
import { Crumbs } from "@/components/shell";
import { InfoButton } from "@/components/inspector";

const MIN_CHARS = 200;

export default function NewQuestionSetPage() {
  useDocumentTitle("New question set");
  const navigate = useNavigate();
  const [title, setTitle] = useState("");
  const [level, setLevel] = useState("auto");
  const [jd, setJd] = useState("");
  const [busy, setBusy] = useState<"reading" | "creating" | null>(null);
  const [dragging, setDragging] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  const readFile = async (file: File) => {
    setBusy("reading");
    try {
      const out = await sets.extractText(file);
      setJd(out.text);
      toast.success(`Read ${file.name}`, {
        description: `${out.chars.toLocaleString()} characters${out.pages ? ` from ${out.pages} pages` : ""}${out.truncated ? " (trimmed to 20,000)" : ""}. Check it below.`,
      });
    } catch (e) {
      toast.error("Couldn't read that file", { description: e instanceof ApiError ? e.message : undefined });
    } finally {
      setBusy(null);
    }
  };

  const useSample = async () => {
    try {
      const s = await api.samples();
      setJd(s.jd_text);
    } catch {
      toast.error("Couldn't load the sample JD");
    }
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (jd.trim().length < MIN_CHARS || busy) return;
    setBusy("creating");
    try {
      const qs = await sets.create({
        jd_text: jd.trim(),
        title: title.trim() || null,
        level: level === "auto" ? null : level,
      });
      navigate(`/sets/${qs.id}`);
    } catch (err) {
      toast.error("Couldn't start", { description: err instanceof ApiError ? err.message : undefined });
      setBusy(null);
    }
  };

  const chars = jd.trim().length;

  return (
    <div className="mx-auto max-w-3xl">
      <Crumbs className="mb-4" items={[{ label: "Dashboard", to: "/" }, { label: "Question sets", to: "/sets" }, { label: "New from JD" }]} />
      <div>
        <Card className="overflow-hidden">
          <div aria-hidden className="h-1 bg-brand-gradient" />
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-lg">
              <WandSparkles className="size-5 text-violet-500" /> New question set from a job description
            </CardTitle>
            <CardDescription>
              The model splits the role into interview sections and suggests about 50 questions. You review them, pick at
              least 20 across sections, and then match them to each candidate's resume.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={submit} className="space-y-5">
              <div className="grid gap-4 sm:grid-cols-[1fr_11rem]">
                <div className="space-y-2">
                  <Label htmlFor="title">
                    Role title <span className="font-normal text-muted-foreground">(optional: read from the JD)</span>
                  </Label>
                  <Input id="title" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} placeholder="e.g. Senior Backend Engineer, Payments" />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="level">Level</Label>
                  <Select value={level} onValueChange={setLevel}>
                    <SelectTrigger id="level">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="auto">From the JD</SelectItem>
                      <SelectItem value="junior">Junior</SelectItem>
                      <SelectItem value="mid">Mid (SDE-2)</SelectItem>
                      <SelectItem value="senior">Senior</SelectItem>
                      <SelectItem value="staff">Staff</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
              </div>

              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <Label htmlFor="jd">Job description</Label>
                  <Button type="button" variant="ghost" size="sm" className="-mr-2 h-7" onClick={useSample}>
                    <Sparkles /> Use sample JD
                  </Button>
                </div>
                <div
                  onDragOver={(e) => {
                    e.preventDefault();
                    setDragging(true);
                  }}
                  onDragLeave={() => setDragging(false)}
                  onDrop={(e) => {
                    e.preventDefault();
                    setDragging(false);
                    const file = e.dataTransfer.files[0];
                    if (file) void readFile(file);
                  }}
                  className={cn(
                    "flex items-center gap-3 rounded-lg border border-dashed px-4 py-3 text-sm transition-colors",
                    dragging ? "border-violet-500 bg-violet-500/5" : "bg-muted/30",
                  )}
                >
                  <FileUp className="size-5 shrink-0 text-muted-foreground" />
                  <span className="flex-1 text-muted-foreground">Drop a .pdf, .md or .txt here, or paste the text below.</span>
                  <Button type="button" variant="outline" size="sm" disabled={busy !== null} onClick={() => fileInput.current?.click()}>
                    {busy === "reading" ? <Loader2 className="animate-spin" /> : <FileUp />} Upload
                  </Button>
                  <InfoButton tag="doc-text" />
                  <input
                    ref={fileInput}
                    type="file"
                    accept=".pdf,.md,.markdown,.txt,text/plain,application/pdf"
                    className="hidden"
                    onChange={(e) => {
                      const file = e.target.files?.[0];
                      if (file) void readFile(file);
                      e.target.value = "";
                    }}
                  />
                </div>
                <Textarea
                  id="jd"
                  value={jd}
                  onChange={(e) => setJd(e.target.value)}
                  placeholder="Paste the full job description: responsibilities, requirements, stack, team."
                  className="min-h-[300px] resize-y text-[13px] leading-6"
                  maxLength={20000}
                />
                <p className={cn("text-xs", chars && chars < MIN_CHARS ? "text-warning" : "text-muted-foreground")}>
                  {chars.toLocaleString()} characters{chars < MIN_CHARS ? ` · need at least ${MIN_CHARS}` : ""}
                </p>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 border-t pt-4">
                <p className="max-w-sm text-xs text-muted-foreground">
                  Takes 1-2 minutes: one model call to plan the sections, then one per section. You can watch it fill in.
                </p>
                <div className="flex items-center gap-1">
                  <InfoButton tag="qs-create" />
                  <Button type="submit" disabled={chars < MIN_CHARS || busy !== null}>
                    {busy === "creating" ? <Loader2 className="animate-spin" /> : <WandSparkles />}
                    Suggest 50 questions
                  </Button>
                </div>
              </div>
            </form>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
