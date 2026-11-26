// Voice interview: the agent speaks each question (TTS), the candidate answers
// out loud (mic → STT), checks the transcript, and sends it. Follow-ups come
// from the same signal-driven engine as the text exam.
//
//   lobby → speaking → ready → recording → transcribing → review → submitting → speaking …
//
// The server is the source of truth for where the interview is; this page only
// holds the in-flight recording/transcript, so a refresh never loses progress.

import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import { AnimatePresence, motion, useMotionValue, useSpring, useTransform, type MotionValue } from "framer-motion";
import { toast } from "sonner";
import {
  AudioLines,
  Check,
  CircleDollarSign,
  Gauge,
  GitBranch,
  Headphones,
  Keyboard,
  Loader2,
  Mic,
  MicOff,
  Pause,
  RotateCcw,
  Send,
  Settings2,
  ShieldCheck,
  Square,
  Volume2,
  X,
} from "lucide-react";
import {
  api,
  ApiError,
  type ExamState,
  type SessionCosts,
  type CompareRow,
  type TranscribeResult,
  type VoiceConfig,
  type VoiceProvider,
} from "@/lib/api";
import { startRecording, wavDuration, type Recorder } from "@/lib/audio";
import { cn, formatClock, isMac } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Kbd, Label, Skeleton, Textarea } from "@/components/ui/form-controls";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/overlay";
import { Progress, Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/radix";
import { Mark, TopBar, useDocumentTitle } from "@/components/chrome";
import { TextGenerate } from "@/components/text-generate";
import { InfoButton, InspectorButton, useInspectorEnabled } from "@/components/inspector";
import { Checkbox, Switch } from "@/components/ui/primitives";
import { AnswerModeSwitch } from "@/components/mode-switch";
import { SttCompare } from "@/components/stt-compare";

type Phase =
  | "loading"
  | "lobby"
  | "speaking"
  | "ready"
  | "recording"
  | "transcribing"
  | "review"
  | "submitting"
  | "done"
  | "error";

type Settings = {
  stt: string;
  tts: string;
  voice: "female" | "male";
  language: "en-IN" | "hinglish";
  autoplay: boolean;
  /** Conversation mode: mic opens after each question, a pause ends the answer, answer sends itself. */
  handsFree: boolean;
  /** Silence (ms) after speech that ends an answer in hands-free mode. */
  pauseMs: number;
  /** Seconds the transcript stays editable before it sends itself: 0 = at once, -1 = wait for me. */
  autoSend: number;
};

const SETTINGS_KEY = "voice-interview-settings";
const EASE = [0.22, 1, 0.36, 1] as const;
const PAUSE_OPTIONS = [2000, 3000, 4000, 6000, 10000];
const AUTOSEND_OPTIONS = [0, 3, 5, -1];
const usd = (n: number) => (n < 0.01 ? `$${n.toFixed(4)}` : `$${n.toFixed(3)}`);

function loadSettings(config: VoiceConfig): Settings {
  let stored: Partial<Settings> = {};
  try {
    stored = JSON.parse(localStorage.getItem(SETTINGS_KEY) || "{}");
  } catch {
    /* ignore */
  }
  const usable = (list: VoiceProvider[], id?: string | null) => (id && list.some((p) => p.id === id && p.enabled) ? id : null);
  return {
    stt: usable(config.stt, stored.stt) ?? config.defaults.stt ?? "",
    tts: usable(config.tts, stored.tts) ?? config.defaults.tts ?? "",
    voice: stored.voice === "male" ? "male" : config.defaults.voice,
    language: stored.language === "hinglish" ? "hinglish" : config.defaults.language,
    autoplay: stored.autoplay ?? true,
    handsFree: stored.handsFree ?? true,
    pauseMs: PAUSE_OPTIONS.includes(stored.pauseMs as number) ? (stored.pauseMs as number) : 4000,
    autoSend: AUTOSEND_OPTIONS.includes(stored.autoSend as number) ? (stored.autoSend as number) : 3,
  };
}

type Listen = { heard: boolean; wrapping: boolean };

/* ================================================================== page */

export default function VoicePage() {
  const { sessionId = "" } = useParams();
  const inspector = useInspectorEnabled();
  const [phase, setPhase] = useState<Phase>("loading");
  const [exam, setExam] = useState<ExamState | null>(null);
  const [config, setConfig] = useState<VoiceConfig | null>(null);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [fatal, setFatal] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [transcript, setTranscript] = useState<TranscribeResult | null>(null);
  const [recordStart, setRecordStart] = useState(0);
  const [costs, setCosts] = useState<SessionCosts | null>(null);
  const [micError, setMicError] = useState<string | null>(null);
  const [listen, setListen] = useState<Listen>({ heard: false, wrapping: false });
  const [paused, setPaused] = useState(false);
  const [autoSendAt, setAutoSendAt] = useState<number | null>(null);

  const level = useMotionValue(0);
  const silence = useMotionValue(0);
  const recorder = useRef<Recorder | null>(null);
  const audio = useRef<{ el: HTMLAudioElement; analyser: AnalyserNode | null; ctx: AudioContext | null } | null>(null);
  const speakToken = useRef(0);
  const stopSpeaking = useRef<() => void>(() => {});
  const phaseRef = useRef(phase);
  phaseRef.current = phase;
  // Latest values for callbacks that outlive a render (audio callbacks, timers).
  const settingsRef = useRef(settings);
  settingsRef.current = settings;
  const draftRef = useRef(draft);
  draftRef.current = draft;
  const transcriptRef = useRef(transcript);
  transcriptRef.current = transcript;
  const pausedRef = useRef(false);
  const misses = useRef(0);
  const listenTimer = useRef<number | undefined>(undefined);
  const stopRecRef = useRef<() => Promise<void>>(async () => {});

  useDocumentTitle(exam ? `Voice interview · ${exam.job_title}` : "Voice interview");

  /* ---------------------------------------------------------------- load */

  useEffect(() => {
    let alive = true;
    Promise.all([api.exam(sessionId), api.voiceConfig()])
      .then(([state, cfg]) => {
        if (!alive) return;
        setExam(state);
        setConfig(cfg);
        setSettings(loadSettings(cfg));
        setPhase(state.status === "completed" ? "done" : "lobby");
      })
      .catch((e) => {
        if (!alive) return;
        setFatal(e instanceof ApiError ? e.message : "Couldn't load this interview.");
        setPhase("error");
      });
    return () => {
      alive = false;
    };
  }, [sessionId]);

  useEffect(() => {
    if (!settings) return;
    try {
      localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings));
    } catch {
      /* ignore */
    }
  }, [settings]);

  const refreshCosts = useCallback(() => {
    if (!inspector) return;
    api.costs(sessionId).then(setCosts).catch(() => {});
  }, [inspector, sessionId]);
  useEffect(refreshCosts, [refreshCosts]);

  // Release the mic and audio if the page goes away mid-answer.
  useEffect(
    () => () => {
      window.clearTimeout(listenTimer.current);
      recorder.current?.cancel();
      audio.current?.el.pause();
      void audio.current?.ctx?.close();
    },
    [],
  );

  /* ---------------------------------------------------------------- hands-free helpers */

  const setPausedBoth = (value: boolean) => {
    pausedRef.current = value;
    setPaused(value);
  };
  const handsFreeOn = () => Boolean(settingsRef.current?.handsFree) && !pausedRef.current;

  /** Open the mic by itself shortly after the interviewer stops (hands-free only). */
  const autoListen = (delay = 350) => {
    if (!handsFreeOn()) return;
    window.clearTimeout(listenTimer.current);
    listenTimer.current = window.setTimeout(() => {
      if (handsFreeOn() && phaseRef.current === "ready") void startRec(true);
    }, delay);
  };

  /* ---------------------------------------------------------------- audio out */

  /** Must first run inside a click: browsers only allow audio after a user gesture. */
  const ensureAudio = useCallback(() => {
    if (!audio.current) {
      const el = new Audio();
      el.preload = "auto";
      let ctx: AudioContext | null = null;
      let analyser: AnalyserNode | null = null;
      try {
        ctx = new AudioContext();
        analyser = ctx.createAnalyser();
        analyser.fftSize = 512;
        ctx.createMediaElementSource(el).connect(analyser);
        analyser.connect(ctx.destination);
      } catch {
        ctx = null;
        analyser = null;
      }
      audio.current = { el, analyser, ctx };
    }
    void audio.current.ctx?.resume();
    return audio.current;
  }, []);

  /** Speak server-chosen text. Resolves true when it finished (or failed) on its own,
   *  false when something interrupted it (the candidate started answering). */
  const speak = useCallback(
    async (what: "current" | "intro" | "outro"): Promise<boolean> => {
      if (!settings?.tts) return true;
      const token = ++speakToken.current;
      setPhase("speaking");
      try {
        const result = await api.speech(sessionId, { what, provider: settings.tts, voice: settings.voice });
        refreshCosts();
        if (token !== speakToken.current) return false;
        const { el, analyser } = ensureAudio();
        el.src = result.audio_url;
        await new Promise<void>((resolve) => {
          let raf = 0;
          const done = () => {
            cancelAnimationFrame(raf);
            level.set(0);
            el.onended = el.onerror = null;
            resolve();
          };
          stopSpeaking.current = () => {
            el.pause();
            done();
          };
          el.onended = done;
          el.onerror = done;
          if (analyser) {
            const buf = new Float32Array(analyser.fftSize);
            const tick = () => {
              analyser.getFloatTimeDomainData(buf);
              let sum = 0;
              for (const v of buf) sum += v * v;
              level.set(Math.min(1, Math.sqrt(sum / buf.length) * 5));
              raf = requestAnimationFrame(tick);
            };
            raf = requestAnimationFrame(tick);
          }
          el.play().catch(done);
        });
      } catch (e) {
        if (token === speakToken.current) {
          toast.error(e instanceof ApiError ? e.message : "Couldn't play the question. It's shown on screen.");
        }
      } finally {
        if (token === speakToken.current) setPhase((p) => (p === "speaking" ? "ready" : p));
      }
      return token === speakToken.current;
    },
    [ensureAudio, level, refreshCosts, sessionId, settings],
  );

  const interruptSpeech = () => {
    speakToken.current++;
    stopSpeaking.current();
  };

  /* ---------------------------------------------------------------- flow */

  const speaksQuestions = () => Boolean(settingsRef.current?.tts) && Boolean(settingsRef.current?.autoplay || settingsRef.current?.handsFree);

  const begin = async () => {
    ensureAudio();
    if (settingsRef.current?.handsFree) {
      // Ask for the mic now, so the permission prompt doesn't interrupt the first answer.
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        stream.getTracks().forEach((t) => t.stop());
      } catch {
        setMicError("Microphone access is blocked, so hands-free is paused. Allow the mic in the address bar, or type your answers.");
        setPausedBoth(true);
      }
    }
    if (!speaksQuestions()) {
      setPhase("ready");
      autoListen();
      return;
    }
    const fresh = exam?.current?.position === 1 && exam.current.thread.length === 0;
    if (fresh && !(await speak("intro"))) return;
    if (await speak("current")) autoListen();
  };

  /** auto = opened by hands-free; a manual start (mic click, Space) also resumes hands-free. */
  const startRec = async (auto = false) => {
    if (!config) return;
    if (!auto) setPausedBoth(false);
    window.clearTimeout(listenTimer.current);
    setAutoSendAt(null);
    interruptSpeech();
    setMicError(null);
    // Voice activity detection on the mic level: an answer ends after `pauseMs` of quiet,
    // but only once real speech has been heard, so thinking time before answering is safe.
    const vad = { heard: false, voiced: 0, silent: 0, noise: 0.008, last: performance.now(), fired: false, wrapping: false };
    silence.set(0);
    setListen({ heard: false, wrapping: false });
    try {
      recorder.current = await startRecording((rms) => {
        level.set(Math.min(1, rms * 7));
        const s = settingsRef.current;
        if (!s?.handsFree || pausedRef.current) return;
        const now = performance.now();
        const dt = Math.min(100, now - vad.last);
        vad.last = now;
        const threshold = Math.max(0.012, vad.noise * 3);
        if (rms > threshold) {
          vad.voiced += dt;
          vad.silent = 0;
          if (!vad.heard && vad.voiced > 300) {
            vad.heard = true;
            setListen({ heard: true, wrapping: false });
          }
        } else if (!vad.heard) {
          vad.noise = vad.noise * 0.98 + rms * 0.02; // learn the room's background level
          vad.voiced = Math.max(0, vad.voiced - dt / 2);
        } else {
          vad.silent += dt;
        }
        if (!vad.heard) return;
        const progress = Math.min(1, vad.silent / s.pauseMs);
        silence.set(progress);
        const wrapping = progress > 0.3;
        if (wrapping !== vad.wrapping) {
          vad.wrapping = wrapping;
          setListen({ heard: true, wrapping });
        }
        if (progress >= 1 && !vad.fired) {
          vad.fired = true;
          void stopRecRef.current();
        }
      });
      setRecordStart(Date.now());
      setPhase("recording");
    } catch (e) {
      const blocked = e instanceof DOMException && (e.name === "NotAllowedError" || e.name === "SecurityError");
      setMicError(
        blocked
          ? "Microphone access is blocked. Allow it in the browser's address bar, or type your answer."
          : "No microphone found. You can type your answer instead.",
      );
      setPausedBoth(true);
      setPhase("ready");
    }
  };

  /** Stop listening without sending. In hands-free mode this pauses the conversation. */
  const cancelRec = () => {
    recorder.current?.cancel();
    recorder.current = null;
    level.set(0);
    silence.set(0);
    if (settingsRef.current?.handsFree) setPausedBoth(true);
    setPhase("ready");
  };

  const stopRec = async () => {
    const rec = recorder.current;
    if (!rec || !config || !settings) return;
    recorder.current = null;
    level.set(0);
    silence.set(0);
    setListen({ heard: false, wrapping: false });
    const wav = await rec.stop();
    const seconds = wavDuration(wav);

    // Nothing usable: listen again (hands-free), but give up after a few tries so we never loop.
    const retry = (message: string) => {
      misses.current += 1;
      setPhase("ready");
      if (handsFreeOn() && misses.current < 3) {
        toast.message(`${message} Listening again…`);
        autoListen(900);
      } else {
        if (settingsRef.current?.handsFree) setPausedBoth(true);
        toast.message(`${message} Tap the mic when you're ready, or type.`);
      }
    };

    if (seconds < config.limits.min_answer_seconds) {
      retry("That was very short.");
      return;
    }
    setPhase("transcribing");
    try {
      const result = await api.transcribe(sessionId, wav, seconds, settings.stt, settings.language);
      refreshCosts();
      if (!result.text.trim()) {
        retry("We didn't catch any words.");
        return;
      }
      misses.current = 0;
      setTranscript(result);
      setDraft(result.text);
      transcriptRef.current = result;
      draftRef.current = result.text;
      setPhase("review");
      const s = settingsRef.current;
      if (s?.handsFree && !pausedRef.current) {
        if (s.autoSend === 0) void submit();
        else if (s.autoSend > 0) setAutoSendAt(Date.now() + s.autoSend * 1000);
      }
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "Transcription failed. Try again or type your answer.");
      if (settingsRef.current?.handsFree) setPausedBoth(true);
      setPhase("ready");
    }
  };
  stopRecRef.current = stopRec;

  const typeInstead = () => {
    interruptSpeech();
    window.clearTimeout(listenTimer.current);
    if (settingsRef.current?.handsFree) setPausedBoth(true);
    setTranscript(null);
    setDraft("");
    setPhase("review");
  };

  const submit = async () => {
    const text = draftRef.current.trim();
    if (!text || phaseRef.current === "submitting") return;
    setAutoSendAt(null);
    phaseRef.current = "submitting";
    setPhase("submitting");
    try {
      const next = await api.answer(sessionId, text, transcriptRef.current?.transcript_id);
      refreshCosts();
      setExam(next);
      setTranscript(null);
      setDraft("");
      if (next.status === "completed") {
        if (speaksQuestions()) await speak("outro");
        setPhase("done");
      } else if (speaksQuestions()) {
        if (await speak("current")) autoListen();
      } else {
        setPhase("ready");
        autoListen();
      }
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        const state = await api.exam(sessionId).catch(() => null);
        if (state) setExam(state);
        setTranscript(null);
        setDraft("");
        setPhase(state?.status === "completed" ? "done" : "ready");
        toast.message("That answer was already recorded. Here's where you are now.");
        return;
      }
      toast.error(e instanceof ApiError ? e.message : "Couldn't send your answer. It's still here; try again.");
      if (settingsRef.current?.handsFree) setPausedBoth(true);
      setPhase("review");
    }
  };

  // Hands-free: the transcript sends itself after a short review window, unless touched.
  useEffect(() => {
    if (autoSendAt === null) return;
    if (phase !== "review") {
      setAutoSendAt(null);
      return;
    }
    const handle = window.setTimeout(() => {
      setAutoSendAt(null);
      void submit();
    }, Math.max(0, autoSendAt - Date.now()));
    return () => window.clearTimeout(handle);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autoSendAt, phase]);

  // Auto-stop at the time limit.
  useEffect(() => {
    if (phase !== "recording" || !config) return;
    const handle = window.setTimeout(() => void stopRecRef.current(), config.limits.max_answer_seconds * 1000);
    return () => window.clearTimeout(handle);
  }, [phase, config]);

  // Keyboard: Space = start/stop recording, Esc = pause.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement | null;
      if (el?.closest("textarea, input, button, select, [role=combobox], [role=dialog]")) return;
      if (e.code === "Space" && !e.repeat) {
        if (phaseRef.current === "ready" || phaseRef.current === "speaking") {
          e.preventDefault();
          void startRec();
        } else if (phaseRef.current === "recording") {
          e.preventDefault();
          void stopRec();
        }
      } else if (e.key === "Escape" && phaseRef.current === "recording") {
        cancelRec();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const toggleHandsFree = (on: boolean) => {
    if (!settings) return;
    setSettings({ ...settings, handsFree: on });
    settingsRef.current = { ...settings, handsFree: on };
    setPausedBoth(false);
    if (on && phaseRef.current === "ready") autoListen(200);
    if (!on) {
      window.clearTimeout(listenTimer.current);
      setAutoSendAt(null);
    }
  };

  /* ---------------------------------------------------------------- render */

  if (phase === "error") {
    return (
      <Shell exam={null} right={null}>
        <Card className="mx-auto mt-16 max-w-md p-8 text-center">
          <MicOff className="mx-auto size-8 text-muted-foreground" />
          <h1 className="mt-3 text-lg font-semibold">Interview not available</h1>
          <p className="mt-1 text-sm text-muted-foreground">{fatal}</p>
        </Card>
      </Shell>
    );
  }

  if (phase === "loading" || !exam || !config || !settings) {
    return (
      <Shell exam={null} right={null}>
        <div className="mx-auto mt-16 flex max-w-xl flex-col items-center gap-6">
          <Skeleton className="size-40 rounded-full" />
          <Skeleton className="h-24 w-full rounded-xl" />
        </div>
      </Shell>
    );
  }

  const sttLabel = config.stt.find((p) => p.id === settings.stt)?.label ?? "a speech-to-text service";
  const right = (
    <>
      {inspector && <CostChip costs={costs} />}
      {inspector && <SettingsPopover config={config} settings={settings} onChange={setSettings} />}
      <InspectorButton />
    </>
  );

  return (
    <Shell exam={exam} right={right}>
      <AnimatePresence mode="wait">
        {phase === "lobby" ? (
          <Lobby key="lobby" exam={exam} config={config} sttLabel={sttLabel} settings={settings} onHandsFree={toggleHandsFree} onStart={begin} />
        ) : phase === "done" ? (
          <Done key="done" sessionId={sessionId} costs={costs} inspector={inspector} />
        ) : (
          <motion.div
            key="live"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            className="flex w-full flex-col items-center gap-6"
          >
            <Orb phase={phase} level={level} />
            <div className="flex flex-col items-center gap-2">
              <StatusLine
                phase={phase}
                recordStart={recordStart}
                config={config}
                settings={settings}
                listen={listen}
                paused={paused}
                autoSending={autoSendAt !== null}
              />
              <label className="flex cursor-pointer items-center gap-2 rounded-full border bg-card px-3 py-1 text-xs text-muted-foreground">
                <Switch checked={settings.handsFree} onCheckedChange={toggleHandsFree} className="scale-90" />
                Hands-free
                {settings.handsFree && <span className="hidden sm:inline">· ends after {settings.pauseMs / 1000}s pause</span>}
              </label>
            </div>
            {exam.current && (
              <PromptCard
                exam={exam}
                speaking={phase === "speaking"}
                canReplay={Boolean(settings.tts) && !["recording", "transcribing", "submitting"].includes(phase)}
                onReplay={async () => {
                  if (await speak("current")) autoListen();
                }}
              />
            )}
            {micError && (
              <p role="alert" className="w-full rounded-lg border border-warning/40 bg-warning/10 px-3 py-2 text-sm text-warning">
                {micError}
              </p>
            )}
            {phase === "review" || phase === "submitting" ? (
              <AnswerEditor
                draft={draft}
                onDraft={(v) => {
                  setAutoSendAt(null);
                  setDraft(v);
                }}
                transcript={transcript}
                config={config}
                submitting={phase === "submitting"}
                autoSendAt={autoSendAt}
                autoSendTotal={Math.max(1, settings.autoSend) * 1000}
                onHold={() => setAutoSendAt(null)}
                onSubmit={submit}
                onRerecord={() => void startRec()}
                compare={inspector}
                onUseTranscript={(row) => {
                  setAutoSendAt(null);
                  if (!transcript) return;
                  const picked = { ...transcript, transcript_id: row.event_id, provider: row.provider, text: row.text, latency_ms: row.latency_ms };
                  setTranscript(picked);
                  transcriptRef.current = picked;
                  setDraft(row.text);
                  toast.success(`Using the ${row.label} transcript`);
                }}
              />
            ) : (
              <MicControls
                phase={phase}
                recordStart={recordStart}
                maxSeconds={config.limits.max_answer_seconds}
                handsFree={settings.handsFree && !paused}
                heard={listen.heard}
                silence={silence}
                onStart={() => void startRec()}
                onStop={() => void stopRec()}
                onCancel={cancelRec}
                onType={typeInstead}
              />
            )}
            {exam.current && exam.current.thread.length > 0 && <Thread exam={exam} />}
          </motion.div>
        )}
      </AnimatePresence>
    </Shell>
  );
}

/* ================================================================== layout */

function Shell({ exam, right, children }: { exam: ExamState | null; right: ReactNode; children: ReactNode }) {
  const done = exam ? exam.completed_questions : 0;
  const total = exam?.total_questions ?? 0;
  return (
    <div className="flex min-h-dvh flex-col bg-gradient-to-b from-background to-muted/30">
      <TopBar
        left={
          <>
            <Mark />
            <div className="min-w-0 leading-tight">
              <p className="truncate text-sm font-semibold">{exam?.job_title ?? "Voice interview"}</p>
              <p className="hidden items-center gap-1 whitespace-nowrap text-[11px] text-muted-foreground sm:flex">
                <AudioLines className="size-3" /> Voice interview
              </p>
            </div>
          </>
        }
        center={
          exam && total > 0 ? (
            <div className="flex w-56 items-center gap-2 text-xs text-muted-foreground">
              <span className="tabular whitespace-nowrap">
                {Math.min(done + 1, total)} / {total}
              </span>
              <Progress value={(done / total) * 100} className="h-1.5" />
            </div>
          ) : null
        }
        right={right}
      />
      <main className="mx-auto flex w-full max-w-2xl flex-1 flex-col items-center px-4 py-8 sm:py-12">{children}</main>
    </div>
  );
}

/* ================================================================== lobby */

function Lobby({
  exam,
  config,
  sttLabel,
  settings,
  onHandsFree,
  onStart,
}: {
  exam: ExamState;
  config: VoiceConfig;
  sttLabel: string;
  settings: Settings;
  onHandsFree: (on: boolean) => void;
  onStart: () => void;
}) {
  const resumed = Boolean(exam.current && (exam.current.position > 1 || exam.current.thread.length > 0));
  const [consent, setConsent] = useState(false);
  const [meter, setMeter] = useState<number | null>(null);
  const test = useRef<Recorder | null>(null);

  const testMic = async () => {
    if (test.current) {
      test.current.cancel();
      test.current = null;
      setMeter(null);
      return;
    }
    try {
      test.current = await startRecording((rms) => setMeter(Math.min(1, rms * 7)));
      setMeter(0);
    } catch {
      toast.error("Couldn't open the microphone. Check the browser permission.");
    }
  };
  useEffect(() => () => test.current?.cancel(), []);

  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -8 }}
      transition={{ duration: 0.3, ease: EASE }}
      className="w-full"
    >
      <Card className="overflow-hidden">
        <div className="space-y-2 border-b bg-muted/30 p-6">
          <Badge variant="outline" className="gap-1">
            <AudioLines className="size-3" /> Voice interview
          </Badge>
          <h1 className="text-xl font-semibold tracking-tight">{resumed ? "Welcome back" : exam.job_title}</h1>
          <p className="text-sm text-muted-foreground">
            {exam.total_questions} questions · about {exam.suggested_total_minutes} min ·{" "}
            {resumed ? `continuing from question ${exam.current?.position}` : "the interviewer speaks, you answer out loud"}
          </p>
        </div>
        <div className="space-y-5 p-6">
          <AnswerModeSwitch sessionId={exam.session_id} current="voice" />
          <ul className="space-y-2.5 text-sm">
            <Tip icon={Headphones}>Use headphones in a quiet room, so the interviewer's voice isn't picked up again.</Tip>
            {settings.handsFree ? (
              <Tip icon={Mic}>
                Hands-free: after each question the mic opens by itself. Take your time to think; when you stop talking for{" "}
                {settings.pauseMs / 1000} seconds, your answer is sent. Up to {Math.round(config.limits.max_answer_seconds / 60)} min per answer.
              </Tip>
            ) : (
              <Tip icon={Mic}>
                Tap the mic (or press <Kbd>Space</Kbd>) to answer, and again to stop. Up to{" "}
                {Math.round(config.limits.max_answer_seconds / 60)} min per answer.
              </Tip>
            )}
            <Tip icon={Keyboard}>You can read and correct the transcript before sending, or type instead at any time.</Tip>
          </ul>

          <label className="flex cursor-pointer items-center justify-between gap-3 rounded-lg border p-3 text-sm">
            <span>
              <span className="block font-medium">Hands-free conversation</span>
              <span className="block text-xs text-muted-foreground">No clicking: speak when the interviewer finishes, pause when you're done.</span>
            </span>
            <Switch checked={settings.handsFree} onCheckedChange={onHandsFree} />
          </label>

          <div className="flex items-center gap-3 rounded-lg border p-3">
            <Button variant="outline" size="sm" onClick={testMic}>
              {meter === null ? <Mic /> : <Square />}
              {meter === null ? "Test microphone" : "Stop test"}
            </Button>
            <div className="h-2 flex-1 overflow-hidden rounded-full bg-muted" aria-hidden>
              <motion.div className="h-full rounded-full bg-success" animate={{ width: `${(meter ?? 0) * 100}%` }} transition={{ duration: 0.08 }} />
            </div>
            <span className="w-20 text-right text-xs text-muted-foreground">
              {meter === null ? "" : meter > 0.05 ? "We hear you" : "Say something…"}
            </span>
          </div>

          <label className="flex cursor-pointer items-start gap-2.5 rounded-lg border bg-muted/20 p-3 text-sm">
            <Checkbox className="mt-0.5" checked={consent} onCheckedChange={(v) => setConsent(v === true)} />
            <span>
              <span className="flex items-center gap-1.5 font-medium">
                <ShieldCheck className="size-4 text-success" /> I agree to be recorded
              </span>
              <span className="text-muted-foreground">
                Your spoken answers are transcribed by {sttLabel}
                {config.stores_answer_audio ? " and the recording is kept for the hiring team." : "; the recording is not kept."}
              </span>
            </span>
          </label>

          <div className="flex items-center justify-between gap-3">
            <InfoButton tag="exam" label="Interview state" />
            <Button
              size="lg"
              disabled={!consent}
              onClick={() => {
                test.current?.cancel();
                test.current = null;
                onStart();
              }}
            >
              <Volume2 /> {resumed ? "Continue interview" : "Start interview"}
            </Button>
          </div>
        </div>
      </Card>
    </motion.div>
  );
}

function Tip({ icon: Icon, children }: { icon: typeof Mic; children: ReactNode }) {
  return (
    <li className="flex gap-2.5">
      <Icon className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
      <span>{children}</span>
    </li>
  );
}

/* ================================================================== live pieces */

const ORB_COLORS: Record<string, string> = {
  speaking: "from-sky-400 to-indigo-500",
  recording: "from-rose-400 to-red-500",
  transcribing: "from-violet-400 to-fuchsia-500",
  submitting: "from-amber-300 to-orange-500",
  ready: "from-zinc-300 to-zinc-400 dark:from-zinc-600 dark:to-zinc-700",
  review: "from-zinc-300 to-zinc-400 dark:from-zinc-600 dark:to-zinc-700",
};

function Orb({ phase, level }: { phase: Phase; level: MotionValue<number> }) {
  const smooth = useSpring(level, { stiffness: 300, damping: 25 });
  const scale = useTransform(smooth, [0, 1], [1, 1.28]);
  const ring = useTransform(smooth, [0, 1], [1.05, 1.6]);
  const busy = phase === "transcribing" || phase === "submitting";
  return (
    <div className="relative grid size-40 place-items-center" aria-hidden>
      <motion.div style={{ scale: ring }} className={cn("absolute inset-6 rounded-full bg-gradient-to-br opacity-25 blur-xl", ORB_COLORS[phase])} />
      <motion.div
        style={{ scale }}
        className={cn("relative grid size-28 place-items-center rounded-full bg-gradient-to-br shadow-xl transition-colors duration-500", ORB_COLORS[phase])}
      >
        {busy && (
          <motion.span
            className="absolute inset-0 rounded-full border-2 border-white/60 border-t-transparent"
            animate={{ rotate: 360 }}
            transition={{ repeat: Infinity, duration: 1.1, ease: "linear" }}
          />
        )}
        {phase === "recording" ? <Mic className="size-9 text-white" /> : <AudioLines className="size-9 text-white/90" />}
      </motion.div>
    </div>
  );
}

function StatusLine({
  phase,
  recordStart,
  config,
  settings,
  listen,
  paused,
  autoSending,
}: {
  phase: Phase;
  recordStart: number;
  config: VoiceConfig;
  settings: Settings;
  listen: Listen;
  paused: boolean;
  autoSending: boolean;
}) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (phase !== "recording") return;
    const h = window.setInterval(() => setNow(Date.now()), 250);
    return () => window.clearInterval(h);
  }, [phase]);
  const stt = config.stt.find((p) => p.id === settings.stt)?.label;
  const handsFree = settings.handsFree && !paused;
  const clock = (
    <span className="tabular">
      {formatClock((now - recordStart) / 1000)} / {formatClock(config.limits.max_answer_seconds)}
    </span>
  );
  const text: Record<string, ReactNode> = {
    speaking: "Interviewer is speaking…",
    ready: paused
      ? "Paused. Tap the mic when you're ready."
      : handsFree
        ? "Opening the mic…"
        : "Your turn. Tap the mic when you're ready.",
    recording: !handsFree ? (
      <>Listening · {clock}</>
    ) : !listen.heard ? (
      <>Listening… take a moment to think, then answer</>
    ) : listen.wrapping ? (
      <span className="text-amber-600 dark:text-amber-400">Finishing your answer… keep talking to continue</span>
    ) : (
      <>Listening · {clock}</>
    ),
    transcribing: `Transcribing with ${stt}…`,
    review: autoSending ? "Sending your answer in a moment…" : "Check your answer, then send it.",
    submitting: "Reading your answer and choosing the next question…",
  };
  return (
    <div className="flex min-h-6 items-center gap-1.5 text-sm text-muted-foreground" aria-live="polite">
      {text[phase]}
      {phase === "transcribing" && <InfoButton tag="transcribe" />}
      {phase === "submitting" && <InfoButton tag="answer" />}
    </div>
  );
}

function PromptCard({
  exam,
  speaking,
  canReplay,
  onReplay,
}: {
  exam: ExamState;
  speaking: boolean;
  canReplay: boolean;
  onReplay: () => void;
}) {
  const c = exam.current!;
  return (
    <Card className="w-full p-5 sm:p-6">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        {c.kind === "question" ? (
          <Badge variant="secondary">
            Question {c.position} of {exam.total_questions}
          </Badge>
        ) : (
          <Badge variant="info">Follow-up</Badge>
        )}
        <span className="text-xs text-muted-foreground">{c.topic}</span>
        {c.suggested_minutes && c.kind === "question" && (
          <span className="text-xs text-muted-foreground">· ~{c.suggested_minutes} min</span>
        )}
        <div className="ml-auto flex items-center gap-0.5">
          {c.kind === "follow_up" && <InfoButton tag="answer" label="Why this follow-up" icon={GitBranch} />}
          <InfoButton tag="speech" label="Text-to-speech call" />
          <Button variant="ghost" size="sm" disabled={!canReplay || speaking} onClick={onReplay} aria-label="Play the question again">
            <Volume2 className={cn(speaking && "animate-pulse text-sky-500")} />
            <span className="hidden sm:inline">Replay</span>
          </Button>
        </div>
      </div>
      <TextGenerate key={`${c.position}-${c.turn_index}`} text={c.prompt} className="text-lg font-medium leading-relaxed tracking-tight sm:text-xl" />
    </Card>
  );
}

function MicControls({
  phase,
  recordStart,
  maxSeconds,
  handsFree,
  heard,
  silence,
  onStart,
  onStop,
  onCancel,
  onType,
}: {
  phase: Phase;
  recordStart: number;
  maxSeconds: number;
  handsFree: boolean;
  heard: boolean;
  silence: MotionValue<number>;
  onStart: () => void;
  onStop: () => void;
  onCancel: () => void;
  onType: () => void;
}) {
  const recording = phase === "recording";
  const busy = phase === "transcribing" || phase === "submitting";
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (!recording) return;
    const h = window.setInterval(() => setNow(Date.now()), 200);
    return () => window.clearInterval(h);
  }, [recording]);
  const pct = recording ? Math.min(1, (now - recordStart) / 1000 / maxSeconds) : 0;
  const silenceRing = useSpring(silence, { stiffness: 260, damping: 30 });

  return (
    <div className="flex flex-col items-center gap-3">
      <div className="relative">
        <svg className="absolute -inset-2 size-[calc(100%+1rem)] -rotate-90" viewBox="0 0 100 100" aria-hidden>
          <circle cx="50" cy="50" r="47" fill="none" strokeWidth="3" className="stroke-muted" />
          <circle
            cx="50"
            cy="50"
            r="47"
            fill="none"
            strokeWidth="3"
            strokeLinecap="round"
            className="stroke-red-500 transition-[stroke-dashoffset] duration-200"
            strokeDasharray={295.3}
            strokeDashoffset={295.3 * (1 - pct)}
          />
          {/* Hands-free: fills while you're quiet; when full, the answer ends. */}
          {recording && handsFree && heard && (
            <motion.circle cx="50" cy="50" r="43" fill="none" strokeWidth="4" strokeLinecap="round" className="stroke-amber-500" style={{ pathLength: silenceRing }} />
          )}
        </svg>
        {recording && handsFree && !heard && (
          <motion.span
            aria-hidden
            className="absolute inset-0 rounded-full border-2 border-red-400"
            animate={{ scale: [1, 1.35], opacity: [0.6, 0] }}
            transition={{ duration: 1.6, repeat: Infinity, ease: "easeOut" }}
          />
        )}
        <Button
          size="icon"
          disabled={busy}
          onClick={recording ? onStop : onStart}
          aria-label={recording ? "Done answering" : "Start answering"}
          className={cn("size-20 rounded-full shadow-lg [&_svg]:size-8", recording ? "bg-red-500 text-white hover:bg-red-500/90" : "")}
        >
          {busy ? <Loader2 className="animate-spin" /> : recording ? <Square className="fill-current" /> : <Mic />}
        </Button>
      </div>
      <div className="flex items-center gap-2 text-xs text-muted-foreground">
        {recording ? (
          <>
            <Button variant="outline" size="sm" className="h-7" onClick={onStop}>
              <Check /> Done answering
            </Button>
            <Button variant="ghost" size="sm" className="h-7" onClick={onCancel}>
              {handsFree ? (
                <>
                  <Pause /> Pause
                </>
              ) : (
                <>
                  <X /> Discard
                </>
              )}
            </Button>
          </>
        ) : (
          <>
            <span className="hidden sm:inline">
              <Kbd>Space</Kbd> to answer
            </span>
            <span aria-hidden className="hidden sm:inline">·</span>
            <Button variant="link" size="sm" className="h-auto px-0 text-xs" disabled={busy} onClick={onType}>
              <Keyboard className="size-3.5" /> Type instead
            </Button>
          </>
        )}
      </div>
    </div>
  );
}

function AnswerEditor({
  draft,
  onDraft,
  transcript,
  config,
  submitting,
  autoSendAt,
  autoSendTotal,
  onHold,
  onSubmit,
  onRerecord,
  compare,
  onUseTranscript,
}: {
  draft: string;
  onDraft: (v: string) => void;
  transcript: TranscribeResult | null;
  config: VoiceConfig;
  submitting: boolean;
  autoSendAt: number | null;
  autoSendTotal: number;
  onHold: () => void;
  onSubmit: () => void;
  onRerecord: () => void;
  compare: boolean;
  onUseTranscript: (row: CompareRow) => void;
}) {
  const [comparing, setComparing] = useState(false);
  // The comparison always starts from the candidate's own recording, even after picking another vendor.
  const [sourceId, setSourceId] = useState<string | null>(null);
  if (transcript && sourceId === null) setSourceId(transcript.transcript_id);
  const edited = transcript && draft.trim() !== transcript.text.trim();
  const provider = transcript ? config.stt.find((p) => p.id === transcript.provider)?.label ?? transcript.provider : null;
  const [left, setLeft] = useState(0);
  useEffect(() => {
    if (autoSendAt === null) return;
    const tick = () => setLeft(Math.max(0, Math.ceil((autoSendAt - Date.now()) / 1000)));
    tick();
    const h = window.setInterval(tick, 200);
    return () => window.clearInterval(h);
  }, [autoSendAt]);

  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25, ease: EASE }} className="w-full">
      <Card className="w-full overflow-hidden">
        <AnimatePresence initial={false}>
          {autoSendAt !== null && !submitting && (
            <motion.div
              key={autoSendAt}
              initial={{ height: 0, opacity: 0 }}
              animate={{ height: "auto", opacity: 1 }}
              exit={{ height: 0, opacity: 0 }}
              className="overflow-hidden border-b bg-primary/5"
            >
              <div className="flex items-center gap-3 px-4 py-2 text-xs">
                <Send className="size-3.5 text-primary" />
                <span className="flex-1">
                  Sending in <b className="tabular">{left}s</b>. Click the text to edit, or hold it.
                </span>
                <Button variant="ghost" size="sm" className="h-6 px-2 text-xs" onClick={onHold}>
                  <Pause className="size-3" /> Hold
                </Button>
              </div>
              <motion.div
                className="h-0.5 origin-left bg-primary"
                initial={{ scaleX: 1 }}
                animate={{ scaleX: 0 }}
                transition={{ duration: Math.max(0, autoSendAt - Date.now()) / 1000 || autoSendTotal / 1000, ease: "linear" }}
              />
            </motion.div>
          )}
        </AnimatePresence>
        <div className="flex flex-wrap items-center gap-2 border-b px-4 py-2.5 text-xs text-muted-foreground">
          <span className="font-medium text-foreground">Your answer</span>
          {transcript ? (
            <>
              <Badge variant="violet" className="gap-1">
                <AudioLines className="size-3" /> {provider}
              </Badge>
              <span className="tabular">
                {transcript.duration_s.toFixed(1)} s audio · {(transcript.latency_ms / 1000).toFixed(1)} s to transcribe
              </span>
              {edited && <Badge variant="warning">Edited</Badge>}
            </>
          ) : (
            <Badge variant="outline" className="gap-1">
              <Keyboard className="size-3" /> Typed
            </Badge>
          )}
          <span className="ml-auto">
            <InfoButton tag="transcribe" label="Speech-to-text call" />
          </span>
        </div>
        <Textarea
          value={draft}
          onChange={(e) => onDraft(e.target.value)}
          onFocus={onHold}
          disabled={submitting}
          autoFocus={!transcript}
          maxLength={5000}
          placeholder="Type your answer…"
          aria-label="Your answer"
          className="min-h-36 resize-y rounded-none border-0 px-4 py-3 text-[15px] leading-7 shadow-none focus-visible:ring-0"
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
              e.preventDefault();
              onSubmit();
            }
          }}
        />
        <div className="flex flex-wrap items-center gap-2 border-t bg-muted/20 px-4 py-2.5">
          <p className="mr-auto text-[11px] text-muted-foreground">
            {transcript ? "Fix any words the transcript got wrong. Edits are shown to the reviewer." : "Your typed answer is sent as-is."}
          </p>
          {compare && transcript && (
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                onHold();
                setComparing((v) => !v);
              }}
              disabled={submitting}
            >
              <Gauge /> {comparing ? "Hide comparison" : "Compare vendors"}
            </Button>
          )}
          <Button variant="ghost" size="sm" onClick={onRerecord} disabled={submitting || transcript?.attempts_left === 0}>
            <RotateCcw />
            {transcript ? `Re-record${transcript.attempts_left <= 2 ? ` (${transcript.attempts_left} left)` : ""}` : "Speak instead"}
          </Button>
          <Button size="sm" onClick={onSubmit} disabled={submitting || !draft.trim()}>
            {submitting ? <Loader2 className="animate-spin" /> : <Send />}
            {autoSendAt !== null ? "Send now" : "Send"}
            <Kbd className="ml-1 hidden border-primary-foreground/30 bg-primary-foreground/10 text-primary-foreground sm:inline-flex">
              {isMac ? "⌘" : "Ctrl"}↵
            </Kbd>
          </Button>
        </div>
      </Card>
      {comparing && sourceId && (
        <motion.div initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} className="mt-3">
          <SttCompare sourceEventId={sourceId} onUse={onUseTranscript} />
        </motion.div>
      )}
    </motion.div>
  );
}

function Thread({ exam }: { exam: ExamState }) {
  return (
    <details className="group w-full rounded-xl border bg-card/60 text-sm">
      <summary className="cursor-pointer list-none px-4 py-2.5 text-xs font-medium text-muted-foreground">
        Earlier in this question ({exam.current!.thread.length})
      </summary>
      <ol className="space-y-3 border-t px-4 py-3">
        {exam.current!.thread.map((t, i) => (
          <li key={i} className="space-y-1">
            <p className="font-medium">{t.prompt}</p>
            <p className="whitespace-pre-wrap text-muted-foreground">{t.answer}</p>
          </li>
        ))}
      </ol>
    </details>
  );
}

/* ================================================================== done */

function Done({ sessionId, costs, inspector }: { sessionId: string; costs: SessionCosts | null; inspector: boolean }) {
  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="w-full">
      <Card className="p-8 text-center">
        <div className="mx-auto grid size-12 place-items-center rounded-full bg-success/10 text-success">
          <Check className="size-6" />
        </div>
        <h1 className="mt-4 text-xl font-semibold">Interview complete</h1>
        <p className="mt-1 text-sm text-muted-foreground">Thank you. The hiring team will review your answers.</p>
        {inspector && (
          <div className="mt-6 space-y-4 text-left">
            {costs && <CostTable costs={costs} />}
            <Button asChild variant="outline" className="w-full">
              <Link to={`/review/${sessionId}`}>Open recruiter review</Link>
            </Button>
          </div>
        )}
      </Card>
    </motion.div>
  );
}

/* ================================================================== POC controls */

function CostChip({ costs }: { costs: SessionCosts | null }) {
  return (
    <Popover>
      <PopoverTrigger asChild>
        <Button variant="outline" size="sm" className="tabular max-sm:px-2" aria-label="Interview cost so far">
          <CircleDollarSign className="text-success" />
          {costs ? usd(costs.total_usd) : "—"}
        </Button>
      </PopoverTrigger>
      <PopoverContent className="w-96">{costs ? <CostTable costs={costs} /> : <p className="text-sm">No spend yet.</p>}</PopoverContent>
    </Popover>
  );
}

function CostTable({ costs }: { costs: SessionCosts }) {
  const rows = [
    {
      label: "Speech-to-text",
      detail: `${costs.stt.units.toFixed(1)} s audio · ${costs.stt.calls} call${costs.stt.calls === 1 ? "" : "s"}`,
      usd: costs.stt.usd,
      providers: costs.stt.by_provider,
    },
    {
      label: "Text-to-speech",
      detail: `${Math.round(costs.tts.units).toLocaleString()} chars · ${costs.tts.calls} calls (${costs.tts.by_provider.reduce((n, p) => n + p.cached, 0)} cached)`,
      usd: costs.tts.usd,
      providers: costs.tts.by_provider,
    },
    {
      label: "LLM",
      detail: `${costs.llm.calls} calls · ${costs.llm.prompt_tokens.toLocaleString()} → ${costs.llm.completion_tokens.toLocaleString()} tokens`,
      usd: costs.llm.usd,
      providers: [],
    },
  ];
  const used = costs.budget_usd ? Math.min(100, (costs.total_usd / costs.budget_usd) * 100) : 0;
  return (
    <div className="space-y-3 text-sm">
      <div className="flex items-baseline justify-between">
        <span className="font-semibold">Interview cost</span>
        <span className="flex items-center gap-1">
          <span className="tabular text-lg font-semibold">{usd(costs.total_usd)}</span>
          <span className="tabular text-xs text-muted-foreground">≈ ₹{(costs.total_usd * costs.inr_per_usd).toFixed(2)}</span>
          <InfoButton tag="costs" label="Cost endpoint" />
        </span>
      </div>
      <ul className="space-y-2">
        {rows.map((r) => (
          <li key={r.label} className="rounded-lg border p-2.5">
            <div className="flex justify-between gap-2">
              <span className="font-medium">{r.label}</span>
              <span className="tabular">{usd(r.usd)}</span>
            </div>
            <p className="text-xs text-muted-foreground">{r.detail}</p>
            {r.providers.length > 0 && (
              <p className="mt-1 text-[11px] text-muted-foreground">
                {r.providers.map((p) => `${p.provider}: ${usd(p.usd)}${p.errors ? ` (${p.errors} failed)` : ""}`).join(" · ")}
              </p>
            )}
          </li>
        ))}
      </ul>
      <div className="space-y-1">
        <div className="flex justify-between text-xs text-muted-foreground">
          <span>Budget used</span>
          <span className="tabular">
            {usd(costs.total_usd)} / ${costs.budget_usd.toFixed(2)}
          </span>
        </div>
        <Progress value={used} className="h-1.5" />
      </div>
      <p className="text-[11px] text-muted-foreground">{costs.note}</p>
    </div>
  );
}

function SettingsPopover({
  config,
  settings,
  onChange,
}: {
  config: VoiceConfig;
  settings: Settings;
  onChange: (s: Settings) => void;
}) {
  const set = <K extends keyof Settings>(key: K, value: Settings[K]) => onChange({ ...settings, [key]: value });
  return (
    <Popover>
      <PopoverTrigger asChild>
        <Button variant="outline" size="sm" aria-label="Voice vendor settings">
          <Settings2 />
          <span className="hidden lg:inline">Vendors</span>
        </Button>
      </PopoverTrigger>
      <PopoverContent className="w-[22rem] space-y-4">
        <div>
          <p className="text-sm font-semibold">Voice vendors</p>
          <p className="text-xs text-muted-foreground">POC control: switch any time; the next call uses the new vendor.</p>
        </div>
        <VendorSelect label="Speech-to-text (your answers)" value={settings.stt} providers={config.stt} onChange={(v) => set("stt", v)} />
        <VendorSelect label="Text-to-speech (interviewer voice)" value={settings.tts} providers={config.tts} onChange={(v) => set("tts", v)} />
        <div className="grid grid-cols-2 gap-3">
          <div className="space-y-1.5">
            <Label className="text-xs">Voice</Label>
            <Select value={settings.voice} onValueChange={(v) => set("voice", v as Settings["voice"])}>
              <SelectTrigger className="h-8 text-xs">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="female">Female</SelectItem>
                <SelectItem value="male">Male</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-1.5">
            <Label className="text-xs">Answer language</Label>
            <Select value={settings.language} onValueChange={(v) => set("language", v as Settings["language"])}>
              <SelectTrigger className="h-8 text-xs">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="en-IN">English (India)</SelectItem>
                <SelectItem value="hinglish">Hinglish</SelectItem>
              </SelectContent>
            </Select>
          </div>
        </div>
        <div className="space-y-3 rounded-lg border p-3">
          <label className="flex cursor-pointer items-center justify-between gap-2 text-xs font-medium">
            Hands-free conversation
            <Switch checked={settings.handsFree} onCheckedChange={(v) => set("handsFree", v)} />
          </label>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <Label className="text-xs">Answer ends after</Label>
              <Select value={String(settings.pauseMs)} onValueChange={(v) => set("pauseMs", Number(v))} disabled={!settings.handsFree}>
                <SelectTrigger className="h-8 text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {PAUSE_OPTIONS.map((ms) => (
                    <SelectItem key={ms} value={String(ms)}>
                      {ms / 1000}s of silence
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-1.5">
              <Label className="text-xs">Transcript review</Label>
              <Select value={String(settings.autoSend)} onValueChange={(v) => set("autoSend", Number(v))} disabled={!settings.handsFree}>
                <SelectTrigger className="h-8 text-xs">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="0">Send immediately</SelectItem>
                  <SelectItem value="3">3s to edit</SelectItem>
                  <SelectItem value="5">5s to edit</SelectItem>
                  <SelectItem value="-1">Wait for me</SelectItem>
                </SelectContent>
              </Select>
            </div>
          </div>
          <label className="flex cursor-pointer items-center justify-between gap-2 text-xs">
            Speak each question automatically
            <Switch checked={settings.autoplay || settings.handsFree} disabled={settings.handsFree} onCheckedChange={(v) => set("autoplay", v)} />
          </label>
        </div>
        <p className="text-[11px] text-muted-foreground">
          Locked vendors have no API key in <code>.env</code>. Spend cap: ${config.limits.session_budget_usd.toFixed(2)} per interview.
        </p>
      </PopoverContent>
    </Popover>
  );
}

function VendorSelect({
  label,
  value,
  providers,
  onChange,
}: {
  label: string;
  value: string;
  providers: VoiceProvider[];
  onChange: (v: string) => void;
}) {
  const current = providers.find((p) => p.id === value);
  return (
    <div className="space-y-1.5">
      <Label className="text-xs">{label}</Label>
      <Select value={value || undefined} onValueChange={onChange}>
        <SelectTrigger className="h-8 text-xs">
          <SelectValue placeholder="No vendor configured" />
        </SelectTrigger>
        <SelectContent>
          {providers.map((p) => (
            <SelectItem key={p.id} value={p.id} disabled={!p.enabled} className="text-xs">
              <span className="flex w-full items-center gap-2">
                {p.label}
                <span className="text-muted-foreground">
                  {p.enabled ? `$${p.price_usd < 0.01 ? p.price_usd.toFixed(4) : p.price_usd.toFixed(3)} ${p.price_unit}` : "no key"}
                </span>
              </span>
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      {current?.note && <p className="text-[11px] leading-4 text-muted-foreground">{current.note}</p>}
    </div>
  );
}
