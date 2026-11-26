// Typed client for the FastAPI v2 endpoints.
import { tracedRequest } from "@/lib/net";

export type ThreadTurn = { kind: "question" | "follow_up"; prompt: string; answer: string | null };

export type ExamState = {
  session_id: string;
  status: "active" | "completed";
  job_title: string;
  total_questions: number;
  completed_questions: number;
  suggested_total_minutes: number;
  max_answer_chars: number;
  current: null | {
    position: number;
    topic: string;
    kind: "question" | "follow_up";
    turn_index: number;
    prompt: string;
    question_started_at: string;
    suggested_minutes: number | null;
    thread: ThreadTurn[];
  };
  completed_at: string | null;
  server_time: string;
};

export type SignalKind = "core" | "supporting" | "red_flag";
export type SignalStatus = "absent" | "partial" | "present";

export type Observation = {
  signal_id: string;
  status: SignalStatus;
  model_status: string;
  quote: string | null;
  verified: boolean;
  match_type: string;
  rationale: string;
};

export type LLMPurpose = "detect_signals" | "phrase_followup" | "resume_probe" | "bank_draft" | string;

/** One model call, as listed on the review page (full record loads on demand). */
export type LLMCallSummary = {
  id: string;
  purpose: LLMPurpose;
  status: "ok" | "invalid" | "error";
  provider: string;
  model: string;
  latency_ms: number;
  rate_limit_wait_ms: number;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  attempts: number;
  step_saved: boolean;
  notes: string[];
  created_at: string | null;
};

export type LLMAttempt = {
  attempt: number;
  latency_ms?: number;
  raw?: string;
  error?: string;
  feedback?: string;
  finish_reason?: string | null;
  prompt_tokens?: number | null;
  completion_tokens?: number | null;
};

export type LLMCallDetail = LLMCallSummary & {
  session_id: string;
  item_id: string | null;
  turn_id: string | null;
  prompt_version: string | null;
  schema_name: string;
  finish_reason: string | null;
  request: { temperature?: number; max_tokens?: number; seed?: number; max_attempts?: number; system_prompt?: string };
  prompt: string;
  response_text: string | null;
  response_json: unknown;
  attempt_log: LLMAttempt[];
  error: string | null;
};

export type LLMUsage = {
  calls: number;
  failed: number;
  prompt_tokens: number;
  completion_tokens: number;
  latency_ms: number;
  rate_limit_wait_ms: number;
};

export type ReviewTurn = {
  turn_id: string;
  turn_index: number;
  kind: "main" | "probe" | "challenge" | "extend";
  target_signal_id: string | null;
  prompt: string;
  phrasing_source: "verbatim" | "llm" | "template";
  phrasing_rejected_reason: string | null;
  decision_reason: string | null;
  answer: string | null;
  template_text: string | null;
  observations: Observation[];
  llm_calls: LLMCallSummary[];
  created_at: string | null;
  answered_at: string | null;
};

export type ReviewItem = {
  item_id: string;
  position: number;
  competency: string;
  competency_label: string;
  source: "bank" | "resume_template" | "question_set";
  ref: string;
  claim_quote: string | null;
  status: "pending" | "active" | "done";
  question: string;
  signals: { id: string; kind: SignalKind; status: SignalStatus; quote: string | null; elicited: string | null }[];
  turns: ReviewTurn[];
  llm_calls: LLMCallSummary[];
};

export type Blueprint = {
  job_id: string;
  planner_version: string;
  items: {
    competency: string;
    source: string;
    ref: string;
    question: string;
    minutes: number;
    reason: string;
    claim_quote: string | null;
    signals: { id: string; kind: SignalKind }[];
  }[];
  excluded: { competency: string; ref: string; reason: string }[];
  observed_competencies: string[];
  notes: string[];
};

export type SessionView = {
  session_id: string;
  job_id: string;
  job_title: string;
  candidate_id: string;
  status: "active" | "completed";
  versions: Record<string, string>;
  blueprint: Blueprint;
  current: { item_id: string; position: number; kind: string; prompt: string } | null;
  items: ReviewItem[];
  llm_calls: LLMCallSummary[];
  llm_usage: LLMUsage;
  created_at: string;
  completed_at: string | null;
  server_time: string;
};

export type SessionSummary = {
  session_id: string;
  candidate_id: string;
  job_id: string;
  job_title: string;
  source: "role_profile" | "question_set";
  status: "active" | "completed";
  total_questions: number;
  completed_questions: number;
  created_at: string;
  completed_at: string | null;
};

export type Job = {
  job_id: string;
  title: string;
  level: string;
  max_followups_per_question?: number;
  competencies?: { competency: string; weight: number; must_have: boolean; tested_through: string; max_minutes: number; difficulty: [number, number] }[];
};

export type BankFamily = {
  ref: string;
  family_id: string;
  competency: string;
  status: "approved" | "draft" | "retired";
  retired_reason: string | null;
  level: string;
  difficulty: number;
  minutes: number;
  tags: string[];
  variants: string[];
  prompts: { variant_id: string; label: string; prompt: string }[];
  signals: { id: string; kind: SignalKind; description: string }[];
  extend: string;
};

export type BankSummary = {
  library_version: string;
  competencies: { id: string; label: string; description: string; levels: Record<string, string> }[];
  jobs: Job[];
  questions: BankFamily[];
  resume_templates: { template_id: string; competency: string; signals: { id: string; kind: SignalKind }[] }[];
};
export type Samples = { candidate_id: string; job_id: string; resume_text: string; jd_text: string };

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}

type Meta = { label: string; tag: string; describeBody?: unknown };

function errorMessage(body: unknown, status: number) {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (Array.isArray(detail)) return detail.map((d: { msg: string }) => d.msg.replace(/^Value error, /, "")).join(" ");
  if (typeof detail === "string") return detail;
  return `Something went wrong (HTTP ${status}).`;
}

async function request<T>(path: string, meta: Meta, init?: RequestInit): Promise<T> {
  const isForm = typeof FormData !== "undefined" && init?.body instanceof FormData;
  let result;
  try {
    result = await tracedRequest(
      path,
      { ...init, headers: { ...(isForm ? {} : { "Content-Type": "application/json" }), ...(init?.headers || {}) } },
      meta,
    );
  } catch {
    throw new ApiError("You appear to be offline. Check your connection and try again.", 0);
  }
  if (!result.ok) throw new ApiError(errorMessage(result.body, result.status), result.status);
  return result.body as T;
}

const enc = encodeURIComponent;

export const api = {
  exam: (id: string) => request<ExamState>(`/api/v2/exam/${enc(id)}`, { label: "Load interview state", tag: "exam" }),
  answer: (id: string, answer: string, transcriptId?: string | null) =>
    request<ExamState>(
      `/api/v2/exam/${enc(id)}/answers`,
      { label: "Submit answer → detect signals → decide follow-up", tag: "answer" },
      { method: "POST", body: JSON.stringify(transcriptId ? { answer, transcript_id: transcriptId } : { answer }) },
    ),
  session: (id: string) =>
    request<SessionView>(`/api/v2/sessions/${enc(id)}`, { label: "Load session (recruiter view)", tag: "session" }),
  llmCall: (id: string) =>
    request<LLMCallDetail>(`/api/v2/llm-calls/${enc(id)}`, { label: "Load model call", tag: "llm-call" }),
  sessions: (limit = 25) =>
    request<SessionSummary[]>(`/api/v2/sessions?limit=${limit}`, { label: "Recent interviews", tag: "sessions" }),
  bank: () => request<BankSummary>(`/api/v2/bank`, { label: "Question bank summary", tag: "bank" }),
  samples: () => request<Samples>(`/api/v2/samples`, { label: "Sample resume + JD", tag: "samples" }),
  start: (body: { job_id: string; candidate_id: string; resume_text: string | null }) =>
    request<SessionView>(
      `/api/v2/sessions`,
      { label: "Create interview (plan questions)", tag: "start" },
      { method: "POST", body: JSON.stringify(body) },
    ),

  // ---- voice
  voiceConfig: () => request<VoiceConfig>(`/api/v2/voice/config`, { label: "Voice vendors + limits", tag: "voice-config" }),
  speech: (id: string, body: { what: "current" | "intro" | "outro"; provider: string; voice: "female" | "male" }) =>
    request<SpeechResult>(
      `/api/v2/exam/${enc(id)}/speech`,
      { label: `Text-to-speech (${body.what})`, tag: "speech" },
      { method: "POST", body: JSON.stringify(body) },
    ),
  transcribe: (id: string, wav: Blob, seconds: number, provider: string, language: string) => {
    const form = new FormData();
    form.append("audio", wav, "answer.wav");
    form.append("provider", provider);
    form.append("language", language);
    return request<TranscribeResult>(
      `/api/v2/exam/${enc(id)}/transcribe`,
      {
        label: "Speech-to-text (your answer)",
        tag: "transcribe",
        describeBody: {
          "content-type": "multipart/form-data",
          audio: `answer.wav · WAV 16 kHz mono · ${seconds.toFixed(1)} s · ${(wav.size / 1024).toFixed(0)} KB`,
          provider,
          language,
        },
      },
      { method: "POST", body: form },
    );
  },
  costs: (id: string) =>
    request<SessionCosts>(`/api/v2/voice/sessions/${enc(id)}/costs`, { label: "Session cost so far", tag: "costs" }),
  voiceEvents: (id: string) =>
    request<VoiceEvent[]>(`/api/v2/voice/sessions/${enc(id)}/events`, { label: "Voice events", tag: "voice-events" }),
  compareStt: (eventId: string, body: { reference?: string | null; providers?: string[] } = {}) =>
    request<CompareResponse>(
      `/api/v2/voice/events/${enc(eventId)}/compare`,
      { label: "Re-transcribe with every STT vendor", tag: "stt-compare" },
      { method: "POST", body: JSON.stringify(body) },
    ),
  trace: (requestId: string) =>
    request<ServerTrace>(`/api/v2/traces/${enc(requestId)}`, { label: "Server trace", tag: "trace" }),
};

// ---------------------------------------------------------------- voice + inspector types

export type VoiceProvider = {
  id: string;
  vendor: string;
  label: string;
  model: string;
  note: string;
  enabled: boolean;
  price_usd: number;
  price_unit: string;
};

export type VoiceConfig = {
  inspector_enabled: boolean;
  stt: VoiceProvider[];
  tts: VoiceProvider[];
  defaults: { stt: string | null; tts: string | null; voice: "female" | "male"; language: "en-IN" | "hinglish" };
  limits: {
    min_answer_seconds: number;
    max_answer_seconds: number;
    max_transcribes_per_turn: number;
    session_budget_usd: number;
  };
  stores_answer_audio: boolean;
};

export type SpeechResult = {
  event_id: string;
  text: string;
  audio_url: string;
  provider: string;
  model: string;
  voice: string;
  chars: number;
  cached: boolean;
  cost_usd: number;
  ttfb_ms: number;
  total_ms: number;
};

export type TranscribeResult = {
  transcript_id: string;
  text: string;
  provider: string;
  model: string;
  language: string;
  duration_s: number;
  latency_ms: number;
  cost_usd: number;
  attempts_left: number;
  audio_stored: boolean;
};

type CostBucket = {
  calls: number;
  units: number;
  usd: number;
  unit: string;
  by_provider: { provider: string; calls: number; units: number; usd: number; cached: number; errors: number }[];
};

export type SessionCosts = {
  currency: "USD";
  inr_per_usd: number;
  stt: CostBucket;
  tts: CostBucket;
  llm: {
    calls: number;
    prompt_tokens: number;
    completion_tokens: number;
    usd: number;
    model: string;
    usd_per_m_input: number;
    usd_per_m_output: number;
  };
  total_usd: number;
  budget_usd: number;
  remaining_usd: number;
  note: string;
};

export type VoiceEvent = {
  id: string;
  turn_id: string | null;
  kind: "stt" | "tts";
  purpose: string;
  provider: string;
  model: string;
  language: string | null;
  voice: string | null;
  status: "ok" | "error";
  error: string | null;
  units: number;
  cost_usd: number;
  cached: boolean;
  latency_ms: number;
  ttfb_ms: number | null;
  text: string | null;
  audio_url: string | null;
  used_for_answer: boolean;
  edit_ratio: number | null;
  request_id: string | null;
  created_at: string;
};

export type TraceSpan = {
  id: string;
  parent_id: string | null;
  name: string;
  kind: "http" | "vendor" | "llm" | "logic";
  start_ms: number;
  duration_ms: number | null;
  status: "ok" | "error";
  request: unknown;
  response: unknown;
  meta: Record<string, unknown>;
  error: string | null;
};

export type ServerTrace = {
  request_id: string;
  method: string;
  path: string;
  query: string;
  status_code: number | null;
  duration_ms: number | null;
  started_at: string;
  session_id: string | null;
  span_count: number;
  errors: number;
  request: Record<string, unknown>;
  response: Record<string, unknown>;
  spans: TraceSpan[];
};

// ---------------------------------------------------------------- question sets (JD -> questions)

export type SetStatus = "generating" | "review" | "preparing" | "ready" | "failed";

export type SetSection = {
  id: string;
  label: string;
  competency: string;
  weight: number;
  target: number;
  focus: string;
  jd_quote: string;
  jd_quote_verified: boolean;
  total: number;
  selected: number;
};

export type SetSignal = { id: string; kind: SignalKind; description: string; probe: string; challenge: string };

export type SetSuggestion = {
  id: string;
  section_id: string;
  position: number;
  text: string;
  edited: boolean;
  original_text: string;
  kind: string;
  difficulty: number;
  minutes: number;
  jd_quote: string | null;
  jd_quote_verified: boolean;
  answer_points: string[];
  tags: string[];
  warnings: string[];
  selected: boolean;
  signal_status: "none" | "ok" | "failed";
  signal_error: string | null;
  signals: SetSignal[] | null;
  extend: string | null;
};

export type SetSelection = {
  selected: number;
  min_selected: number;
  problems: string[];
  ready_for_interview: number;
};

export type SetLLMEntry = {
  purpose: string;
  status: string;
  latency_ms: number;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  rate_limit_wait_ms: number;
  notes: string[];
  error: string | null;
  model: string;
  at: string | null;
};

export type SetUsage = {
  calls: number;
  failed: number;
  prompt_tokens: number;
  completion_tokens: number;
  latency_ms: number;
  usd: number;
};

export type QuestionSetView = {
  id: string;
  title: string;
  level: string;
  status: SetStatus;
  stalled: boolean;
  error: string | null;
  progress: { phase?: string; step?: string; message?: string; done?: number; total?: number };
  jd_text: string;
  sections: SetSection[];
  suggestions: SetSuggestion[];
  selection: SetSelection;
  llm_log: SetLLMEntry[];
  llm_usage: SetUsage;
  versions: Record<string, string>;
  created_at: string;
  updated_at: string;
  approved_at: string | null;
};

export type QuestionSetSummary = {
  id: string;
  title: string;
  level: string;
  status: SetStatus;
  stalled: boolean;
  suggestions: number;
  selected: number;
  sections: number;
  created_at: string;
};

export type MatchResult = {
  suggestion_id: string;
  section_id: string;
  section_label: string;
  text: string;
  minutes: number;
  difficulty: number;
  score: 0 | 1 | 2 | 3;
  label: string;
  resume_quote: string | null;
  quote_verified: boolean;
  reason: string;
  overlap: number;
};

export type MatchView = {
  match_id: string;
  method: "llm" | "lexical";
  results: MatchResult[];
  recommended: string[];
  llm_usage: SetUsage;
  matcher_version: string;
};

const json = (body: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(body) });

export const sets = {
  extractText: (file: File) => {
    const form = new FormData();
    form.append("file", file, file.name);
    return request<{ filename: string; text: string; chars: number; pages: number | null; truncated: boolean }>(
      `/api/v2/documents/text`,
      { label: "Read uploaded file", tag: "doc-text", describeBody: { file: `${file.name} · ${(file.size / 1024).toFixed(0)} KB` } },
      { method: "POST", body: form },
    );
  },
  create: (body: { jd_text: string; title?: string | null; level?: string | null }) =>
    request<QuestionSetView>(`/api/v2/question-sets`, { label: "Create question set from JD", tag: "qs-create" }, json(body)),
  list: () => request<QuestionSetSummary[]>(`/api/v2/question-sets?limit=25`, { label: "Recent question sets", tag: "qs-list" }),
  get: (id: string) => request<QuestionSetView>(`/api/v2/question-sets/${enc(id)}`, { label: "Load question set", tag: "qs-get" }),
  update: (id: string, sid: string, body: { selected?: boolean; text?: string }) =>
    request<{ suggestion: SetSuggestion; selection: SetSelection; sections: SetSection[] }>(
      `/api/v2/question-sets/${enc(id)}/suggestions/${enc(sid)}`,
      { label: body.text !== undefined ? "Edit question" : body.selected ? "Select question" : "Unselect question", tag: "qs-update" },
      { method: "PATCH", body: JSON.stringify(body) },
    ),
  approve: (id: string) =>
    request<QuestionSetView>(`/api/v2/question-sets/${enc(id)}/approve`, { label: "Approve selection → write signals", tag: "qs-approve" }, { method: "POST" }),
  reopen: (id: string) =>
    request<QuestionSetView>(`/api/v2/question-sets/${enc(id)}/reopen`, { label: "Reopen for review", tag: "qs-reopen" }, { method: "POST" }),
  retry: (id: string) =>
    request<QuestionSetView>(`/api/v2/question-sets/${enc(id)}/retry`, { label: "Retry job", tag: "qs-retry" }, { method: "POST" }),
  match: (id: string, body: { resume_text: string; question_count: number }) =>
    request<MatchView>(`/api/v2/question-sets/${enc(id)}/match`, { label: "Match questions to resume", tag: "qs-match" }, json(body)),
  interview: (id: string, body: { candidate_id: string; suggestion_ids: string[]; match_id: string | null }) =>
    request<SessionView>(`/api/v2/question-sets/${enc(id)}/interviews`, { label: "Create interview from set", tag: "qs-interview" }, json(body)),
};

export type CompareRow = {
  event_id: string;
  provider: string;
  label: string;
  vendor?: string;
  model: string;
  is_original: boolean;
  status: "ok" | "error";
  error: string | null;
  text: string;
  latency_ms: number;
  cost_usd: number;
};

export type CompareResponse = {
  source_event_id: string;
  turn_id: string | null;
  duration_s: number;
  language: string;
  keyterms: string[];
  reference: string | null;
  results: (CompareRow & { words: number; agreement: number | null; wer: number | null })[];
  new_cost_usd: number;
};
