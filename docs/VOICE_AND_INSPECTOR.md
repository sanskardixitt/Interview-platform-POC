# Voice interview + API inspector

This merges the **voice-compare POC** (STT/TTS vendor adapters) into the follow-up interview engine. The interviewer speaks each question, the candidate answers out loud, checks the transcript and sends it. Follow-ups come from the same signal-driven engine as the text exam. The rule is unchanged: code decides, the model only words it.

Open it from the console (**Voice interview** button), or go to `/app/voice/{session_id}`.

## The flow

```
Browser                     API (FastAPI)                              Vendors
───────                     ─────────────                              ───────
Start  ───────────────────▶ POST /exam/{id}/speech {what: intro}  ───▶ TTS (Sarvam, Smallest, ElevenLabs…)
       ◀─ audio_url ──────  cache by sha256(provider|voice|text)
Speak  ── 16 kHz WAV ─────▶ POST /exam/{id}/transcribe            ───▶ STT (Deepgram, Sarvam, AssemblyAI…)
       ◀─ transcript ─────  validate → silence check → budget → STT → ledger row
Edit + Send ──────────────▶ POST /exam/{id}/answers {transcript_id} ─▶ LLM: detect signals → policy (code) → LLM: phrase
       ◀─ next prompt ────  edit ratio saved for the reviewer
Speak follow-up ──────────▶ POST /exam/{id}/speech {what: current}
```

## What the inspector shows

Set `INSPECTOR_ENABLED=true` in `.env`. Then:

- **ⓘ next to each step** (question audio, transcript, answer) opens that exact API call.
- **Inspector button** (top bar) opens the timeline of every call on the page.

Each call shows three tabs:

| Tab | Source | What you see |
| --- | --- | --- |
| Sent | browser | The exact JSON or form data sent. Audio shows as size and duration. |
| Received | browser | The exact JSON response, status, round-trip time and `Server-Timing`. |
| Server trace | `GET /api/v2/traces/{X-Request-ID}` | A waterfall of every step on the server. |

Step types in the server-trace waterfall:
- **Vendor HTTP**: request and response, with keys redacted.
- **STT / TTS**: the span wrapping one vendor call.
- **LLM**: the prompt, system prompt, raw output, parsed JSON, tokens, and notes from code.
- **Code**: audio validation, the STT boost words chosen, and the policy decision.

The browser generates the `X-Request-ID`. The server echoes it, logs it on the access-log line, and uses it as the trace key, so a call that failed in the browser can still be found in the server logs.

## Costs

`GET /api/v2/voice/sessions/{id}/costs` returns STT seconds, TTS characters and LLM tokens, each multiplied by list price, and compares the total with the session budget. The cost chip on the voice page and the strip on the Review page use this endpoint. Prices live in `app/voice/settings.py` (vendors) and `app/config.py` (LLM).

A live run on 25 Nov 2026 cost about **$0.008** for one question, its answer and one follow-up:

| Item | Cost |
| --- | --- |
| Sarvam TTS, 217 chars | $0.0069 |
| Deepgram STT, 9 s | $0.0008 |
| Groq, 2 calls | $0.0008 |

TTS dominates the cost, and the TTS cache makes replays free.

## Loopholes found and closed

| Risk | What could go wrong | Guard |
| --- | --- | --- |
| Open TTS proxy | Anyone with a link makes the server speak arbitrary text on our bill. | The speech endpoint takes no text. It speaks only the waiting prompt or the fixed intro and outro (`extra="forbid"`, tested). |
| Runaway spend | A loop or a stuck client keeps calling vendors. | Per-interview cap `VOICE_SESSION_BUDGET_USD` (402), at most 5 recordings per turn (429), and the TTS cache. |
| Paying for silence | Muted mic or empty recordings get sent to a vendor. | Peak-level check rejects silence before any vendor call (422). |
| Hostile uploads | Huge files or odd codecs fed to a decoder. | Only 16 kHz mono 16-bit WAV is accepted (415). Size is checked from `Content-Length` and the bytes read (413). No ffmpeg. |
| STT bias toward signals | Boosting "idempotency" makes the transcript "hear" evidence. | Boost words are generic vocabulary minus the current question's signal leak terms (tested). |
| Typed answer passed off as spoken | Candidate pastes a ChatGPT answer over the transcript. | The raw transcript is kept, `edit_ratio` is stored when the answer is sent, and the reviewer sees "N% edited", the raw text and the audio. |
| Transcript replay | Reusing an old transcript id on a later question. | The transcript must belong to this session and to the turn now waiting (422, tested). |
| Key leaks in traces | Vendor keys show up in the inspector. | Auth headers are masked by name. Every stored string is also scrubbed of all `*_KEY`, `*_SECRET`, `*_TOKEN` and `*_PASSWORD` env values, and of URL passwords (tested with the real Deepgram adapter). |
| Signals leak to candidates | The inspector shows detector prompts with signals. | `INSPECTOR_ENABLED` is **off by default** in code, and `/api/v2/traces` returns 404 when it is off. **Never enable it where real candidates can reach the app.** |
| Path traversal on audio | `GET /voice/audio/../../.env`. | File names must match `^[a-f0-9]{64}\.(mp3\|wav)$` or `^[a-f0-9]{32}\.wav$` (tested). |
| Echo | The interviewer's voice gets recorded into the answer. | Echo cancellation and noise suppression on the mic. Starting to answer stops playback. The lobby advises headphones. |
| Autoplay blocked | The browser refuses to play the first question. | Audio unlocks on the **Start** click (user gesture). The text is always on screen, and Replay is available. |
| Mic denied | The candidate can't answer. | A clear message, and **Type instead** is always one click away. |
| Vendor down or slow | The interview stalls. | A 45 s timeout per call. The error is reported in the UI and the trace. The candidate can retry, switch vendor or type. Nothing in the interview state changes. |
| Data protection | Candidate voice goes to third parties. | The candidate must agree to recording first (the lobby names the STT vendor). `VOICE_STORE_ANSWER_AUDIO=false` keeps transcripts only. |
| Event loop blocked | Sync DB calls inside async routes. | DB work runs in a thread pool. Vendors share one pooled `httpx.AsyncClient`, closed on shutdown. |

## Still open (production work)

- The session id is the only credential. Production needs candidate auth with expiring links, and recruiter auth for `/sessions`, `/voice/sessions/*` and `/traces`.
- Traces are in-memory: last 500 requests, lost on restart. Production would export them to OpenTelemetry and keep them out of candidate reach.
- The budget check is not atomic. Two parallel calls could both pass at the edge of the cap. Fine for a POC; production would reserve spend in a transaction.
- Recording is batch, not streaming. Each answer waits about 0.5–3 s for STT after the candidate stops. Streaming STT plus voice-activity detection would remove that wait and the button press.
- Rate limits are per turn, not per IP.
- AWS adapters need `pip install boto3 amazon-transcribe` and are not in the image.

## Config (`.env`)

```
INSPECTOR_ENABLED=true            # POC only
DEEPGRAM_API_KEY=… SARVAM_API_KEY=… SMALLEST_API_KEY=… ELEVENLABS_API_KEY=… ASSEMBLYAI_API_KEY=…
VOICE_DEFAULT_STT=deepgram-nova3
VOICE_DEFAULT_TTS=sarvam-bulbul-v3
VOICE_SESSION_BUDGET_USD=0.50
VOICE_MAX_ANSWER_SECONDS=240
VOICE_MAX_TRANSCRIBES_PER_TURN=5
VOICE_STORE_ANSWER_AUDIO=true
```

Live check against real vendors (costs a fraction of a cent):

```powershell
docker compose cp scripts/voice_smoke.py app:/app/scripts/voice_smoke.py
docker compose exec -e PYTHONPATH=/app app python scripts/voice_smoke.py deepgram-nova3 sarvam-bulbul-v3
```

## Code map

```
app/observability.py        X-Request-ID, Server-Timing, access log, trace store, redaction, httpx hooks
app/inspector_routes.py     GET /api/v2/inspector, /traces, /traces/{id}
app/voice/settings.py       limits, prices, voices, STT boost vocabulary
app/voice/providers.py      STT + TTS adapters (ported from voice-compare-poc), timeouts, spans
app/voice/audio.py          WAV validation, silence check, Sarvam chunking
app/voice/ledger.py         cost ledger, budget, edit ratio, intro/outro text
app/voice/routes.py         /exam/{id}/speech, /exam/{id}/transcribe, /voice/*
migrations/…_0004_voice_events.py
web/src/lib/net.ts          browser network log (what was sent and received)
web/src/components/inspector.tsx   ⓘ buttons, inspector sheet, trace waterfall
web/src/pages/Voice.tsx     the voice interview agent
tests/test_voice_api.py     18 tests: STT/TTS, guards, budget, redaction, traces
```

## Self-hosted open-source models

Two open-source models run as optional Docker services. Both speak OpenAI's audio API, so the app needs only one small adapter for each:

| Role | Model | Server | Provider id |
| --- | --- | --- | --- |
| Speech-to-text | Whisper (faster-whisper, CTranslate2) | [Speaches](https://github.com/speaches-ai/speaches) `ghcr.io/speaches-ai/speaches:latest-cpu` | `local-whisper` |
| Text-to-speech | Kokoro-82M | [Kokoro-FastAPI](https://github.com/remsky/Kokoro-FastAPI) `ghcr.io/remsky/kokoro-fastapi-cpu:latest` | `local-kokoro` |

```powershell
docker compose --profile local-voice up -d            # starts stt-local (:8001) and tts-local (:8880)
curl -X POST http://127.0.0.1:8001/v1/models/Systran/faster-whisper-small   # download the Whisper model once
```

Settings in `.env` (see `.env.example`): `LOCAL_STT_URL`, `LOCAL_STT_MODEL`, `LOCAL_TTS_URL`, `LOCAL_TTS_MODEL`, `LOCAL_TTS_VOICE_FEMALE` / `_MALE` and `LOCAL_VOICE_TIMEOUT_S`. A provider shows as enabled once its URL is set. Both then appear in the **Vendors** menu and in **Compare vendors** at $0 per use; you pay for the machine instead.

- **Bigger Whisper model:** set `LOCAL_STT_MODEL` to `Systran/faster-whisper-medium` or `deepdml/faster-whisper-large-v3-turbo-ct2`, download it with the same `curl`, and restart the app. Bigger models are more accurate but slower, especially on CPU.
- **GPU machine:** use the `latest-cuda` / `kokoro-fastapi-gpu` images.
- **Other servers:** any server that speaks the same OpenAI API (whisper.cpp server, vLLM, LocalAI) works by changing only the URL.
