"""STT and TTS vendor adapters (ported from the voice-compare POC).

Every adapter takes the shared ``httpx.AsyncClient`` (whose event hooks record
each HTTP call into the request trace) and returns plain text or audio bytes.
``transcribe`` / ``synthesize`` wrap an adapter with a timeout, a trace span,
latency measurement and error capture, so a vendor failure becomes a value the
API can report instead of an unhandled exception.

STT language modes: "en-IN" (Indian English) and "hinglish" (code-switched).
"""

from __future__ import annotations

import asyncio
import base64
import importlib.util
import json
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import httpx

from app import observability
from app.voice.audio import split_wav
from app.voice.settings import AWS_REGION, REQUEST_TIMEOUT_S, VOICES, env

_http: httpx.AsyncClient | None = None


def http_client() -> httpx.AsyncClient:
    """One pooled client for all vendor calls (created lazily, closed on shutdown)."""
    global _http
    if _http is None or _http.is_closed:
        _http = httpx.AsyncClient(
            timeout=httpx.Timeout(REQUEST_TIMEOUT_S, connect=10.0),
            limits=httpx.Limits(max_connections=50, max_keepalive_connections=10),
            event_hooks=observability.HTTPX_EVENT_HOOKS,
        )
    return _http


async def close_http_client() -> None:
    global _http
    if _http is not None and not _http.is_closed:
        await _http.aclose()
    _http = None


def _aws_ready(*modules: str) -> bool:
    keys = bool(env("AWS_ACCESS_KEY_ID") and env("AWS_SECRET_ACCESS_KEY"))
    return keys and all(importlib.util.find_spec(m) is not None for m in modules)


def _fit(terms: list[str], max_chars: int, max_words: int, max_terms: int) -> list[str]:
    """Keep only terms a vendor accepts, so one long term can't fail the whole request."""
    return [t for t in terms if len(t) <= max_chars and len(t.split()) <= max_words][:max_terms]


def _raise_for(r: httpx.Response) -> None:
    if r.status_code >= 400:
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:300]}")


# ================================================================ STT

TranscribeFn = Callable[[httpx.AsyncClient, bytes, str, list[str]], Awaitable[str]]


@dataclass(frozen=True)
class STTProvider:
    id: str
    vendor: str
    label: str
    model: str
    key_env: str
    fn: TranscribeFn
    note: str = ""
    timeout_s: float | None = None

    def enabled(self) -> bool:
        if self.key_env == "AWS":
            return _aws_ready("amazon_transcribe")
        return bool(env(self.key_env))


async def _deepgram(client: httpx.AsyncClient, wav: bytes, lang: str, keyterms: list[str]) -> str:
    params = [("model", "nova-3"), ("language", "multi" if lang == "hinglish" else "en-IN"),
              ("smart_format", "true"), ("punctuate", "true")]
    params += [("keyterm", k) for k in _fit(keyterms, 100, 10, 100)]
    r = await client.post(
        "https://api.deepgram.com/v1/listen",
        params=params,
        headers={"Authorization": f"Token {env('DEEPGRAM_API_KEY')}", "Content-Type": "audio/wav"},
        content=wav,
    )
    _raise_for(r)
    return r.json()["results"]["channels"][0]["alternatives"][0]["transcript"]


async def _assemblyai(client: httpx.AsyncClient, wav: bytes, lang: str, keyterms: list[str]) -> str:
    h = {"authorization": env("ASSEMBLYAI_API_KEY")}
    r = await client.post("https://api.assemblyai.com/v2/upload", headers=h, content=wav)
    _raise_for(r)
    body: dict = {"audio_url": r.json()["upload_url"], "speech_models": ["assemblyai-stt-3-7"]}
    if lang == "hinglish":
        body["language_codes"] = ["en", "hi"]
    else:
        body["language_code"] = "en"
    if terms := _fit(keyterms, 100, 6, 1000):
        body["keyterms_prompt"] = terms
    r = await client.post("https://api.assemblyai.com/v2/transcript", headers=h, json=body)
    _raise_for(r)
    tid = r.json()["id"]
    delay = 0.25
    while True:  # bounded by the caller's timeout
        await asyncio.sleep(delay)
        delay = min(delay * 1.5, 2.0)
        r = await client.get(f"https://api.assemblyai.com/v2/transcript/{tid}", headers=h)
        _raise_for(r)
        j = r.json()
        if j["status"] == "completed":
            return j.get("text") or ""
        if j["status"] == "error":
            raise RuntimeError(j.get("error", "transcription failed"))


def _sarvam_stt(model: str, mode: str | None) -> TranscribeFn:
    async def one(client: httpx.AsyncClient, wav: bytes, lang: str, terms: list[str]) -> str:
        data = {"model": model, "language_code": "unknown" if lang == "hinglish" else "en-IN"}
        if mode:
            data["mode"] = mode
        if terms and model == "saaras:v4":
            data["keyterms"] = json.dumps(terms, ensure_ascii=False)
        r = await client.post(
            "https://api.sarvam.ai/speech-to-text",
            headers={"api-subscription-key": env("SARVAM_API_KEY")},
            data=data,
            files={"file": ("audio.wav", wav, "audio/wav")},
        )
        _raise_for(r)
        return r.json().get("transcript", "")

    async def run(client: httpx.AsyncClient, wav: bytes, lang: str, keyterms: list[str]) -> str:
        terms = _fit(keyterms, 64, 64, 50)
        parts = await asyncio.gather(*(one(client, c, lang, terms) for c in split_wav(wav)))
        return " ".join(p.strip() for p in parts if p.strip())

    return run


async def _scribe(client: httpx.AsyncClient, wav: bytes, lang: str, keyterms: list[str]) -> str:
    data: dict = {"model_id": "scribe_v3", "tag_audio_events": "false"}
    if lang != "hinglish":
        data["language_code"] = "en"
    terms = [t for t in _fit(keyterms, 50, 5, 100) if not re.search(r"[<>{}\[\]\\]", t)]
    if terms:
        data["keyterms"] = terms
    r = await client.post(
        "https://api.elevenlabs.io/v1/speech-to-text",
        headers={"xi-api-key": env("ELEVENLABS_API_KEY")},
        data=data,
        files={"file": ("audio.wav", wav, "audio/wav")},
    )
    _raise_for(r)
    return r.json().get("text", "")


async def _aws_transcribe(client: httpx.AsyncClient, wav: bytes, lang: str, keyterms: list[str]) -> str:
    import io
    import wave

    from amazon_transcribe.client import TranscribeStreamingClient
    from amazon_transcribe.handlers import TranscriptResultStreamHandler

    with wave.open(io.BytesIO(wav)) as w:
        rate, pcm = w.getframerate(), w.readframes(w.getnframes())
    kwargs: dict = {"media_sample_rate_hz": rate, "media_encoding": "pcm"}
    if lang == "hinglish":
        kwargs.update(identify_language=True, language_options=["en-IN", "hi-IN"], preferred_language="en-IN")
    else:
        kwargs["language_code"] = "en-IN"
    finals: list[str] = []

    class Handler(TranscriptResultStreamHandler):
        async def handle_transcript_event(self, event) -> None:  # type: ignore[override]
            for res in event.transcript.results:
                if not res.is_partial and res.alternatives:
                    finals.append(res.alternatives[0].transcript)

    stream = await TranscribeStreamingClient(region=AWS_REGION).start_stream_transcription(**kwargs)

    async def send() -> None:
        for i in range(0, len(pcm), 3200):
            await stream.input_stream.send_audio_event(audio_chunk=pcm[i : i + 3200])
        await stream.input_stream.end_stream()

    await asyncio.gather(send(), Handler(stream.output_stream).handle_events())
    observability.record("AWS Transcribe stream (SDK, not httpx)", "http",
                         meta={"region": AWS_REGION, "chunks": len(pcm) // 3200 + 1})
    return " ".join(finals)


# --- Self-hosted open-source STT ------------------------------------------------
# Any server that speaks OpenAI's /v1/audio/transcriptions works: Speaches
# (faster-whisper), whisper.cpp server, vLLM, ... Audio never leaves our machines.
LOCAL_TIMEOUT_S = float(env("LOCAL_VOICE_TIMEOUT_S") or 180)


def _local_url(name: str) -> str:
    return env(name).rstrip("/")


async def _local_stt(client: httpx.AsyncClient, wav: bytes, lang: str, keyterms: list[str]) -> str:
    data = {
        "model": env("LOCAL_STT_MODEL") or "Systran/faster-whisper-small",
        "response_format": "json",
        "temperature": "0",
    }
    if lang != "hinglish":
        data["language"] = "en"
    if keyterms:
        # Whisper's equivalent of keyword boosting: a short context prompt (same terms as other vendors).
        data["prompt"] = "Technical interview. Terms: " + ", ".join(keyterms[:30]) + "."
    r = await client.post(
        f"{_local_url('LOCAL_STT_URL')}/audio/transcriptions",
        data=data,
        files={"file": ("answer.wav", wav, "audio/wav")},
        timeout=LOCAL_TIMEOUT_S,
    )
    _raise_for(r)
    return r.json().get("text", "")


STT_PROVIDERS: dict[str, STTProvider] = {p.id: p for p in [
    STTProvider("deepgram-nova3", "Deepgram", "Deepgram Nova-3", "nova-3", "DEEPGRAM_API_KEY", _deepgram,
                note="Fastest in the vendor comparison; code-switch via language=multi."),
    STTProvider("sarvam-saaras-v3-roman", "Sarvam", "Sarvam Saaras v3 (Roman)", "saaras:v3 translit",
                "SARVAM_API_KEY", _sarvam_stt("saaras:v3", "translit"),
                note="Indian-built; returns Hinglish in Latin script, which keeps quote matching reliable."),
    STTProvider("sarvam-saaras-v4", "Sarvam", "Sarvam Saaras v4", "saaras:v4", "SARVAM_API_KEY",
                _sarvam_stt("saaras:v4", None), note="May return Hinglish in Devanagari."),
    STTProvider("assemblyai-stt37", "AssemblyAI", "AssemblyAI STT-3.7", "assemblyai-stt-3-7",
                "ASSEMBLYAI_API_KEY", _assemblyai, note="Async upload → queue → poll: slower."),
    STTProvider("elevenlabs-scribe-v3", "ElevenLabs", "ElevenLabs Scribe v3", "scribe_v3",
                "ELEVENLABS_API_KEY", _scribe, note="Shares free credits with ElevenLabs TTS."),
    STTProvider("aws-transcribe", "AWS", "AWS Transcribe", "streaming en-IN", "AWS", _aws_transcribe,
                note="Needs AWS keys and `pip install amazon-transcribe`."),
    STTProvider("local-whisper", "Self-hosted", "Local Whisper (open source)",
                (env("LOCAL_STT_MODEL") or "Systran/faster-whisper-small").split("/")[-1], "LOCAL_STT_URL", _local_stt,
                note="faster-whisper in our own Docker container: no per-minute fee, audio never leaves the machine. "
                     "CPU is slower than the cloud vendors.",
                timeout_s=LOCAL_TIMEOUT_S),
]}


@dataclass
class STTResult:
    text: str
    latency_ms: int
    error: str | None


async def transcribe(p: STTProvider, wav: bytes, duration_s: float, lang: str, keyterms: list[str]) -> STTResult:
    start = time.perf_counter()
    with observability.span(
        f"Speech-to-text · {p.label}", "vendor",
        request={"provider": p.id, "model": p.model, "language": lang,
                 "audio": f"WAV 16 kHz mono, {duration_s:.1f} s, {len(wav) / 1024:.0f} KB",
                 "keyterms": keyterms},
    ) as sp:
        try:
            text = await asyncio.wait_for(p.fn(http_client(), wav, lang, keyterms), timeout=p.timeout_s or REQUEST_TIMEOUT_S)
            result = STTResult(text.strip(), round((time.perf_counter() - start) * 1000), None)
            sp.response = {"transcript": result.text}
        except Exception as exc:  # noqa: BLE001 - any vendor failure is reported, not raised
            msg = str(exc) or type(exc).__name__
            if isinstance(exc, TimeoutError):
                msg = f"Timed out after {REQUEST_TIMEOUT_S:.0f} s"
            result = STTResult("", round((time.perf_counter() - start) * 1000), observability.redact(msg)[:400])
            sp.status, sp.error = "error", result.error
    return result


# ================================================================ TTS


@dataclass
class Audio:
    data: bytes
    ext: str
    ttfb_ms: int


SynthFn = Callable[[httpx.AsyncClient, str, str], Awaitable[Audio]]


@dataclass(frozen=True)
class TTSProvider:
    id: str
    vendor: str
    label: str
    model: str
    key_env: str
    fn: SynthFn
    note: str = ""
    timeout_s: float | None = None

    def enabled(self) -> bool:
        if self.key_env == "AWS":
            return _aws_ready("boto3")
        return bool(env(self.key_env))


async def _stream_post(client: httpx.AsyncClient, url: str, ext: str, **kw) -> Audio:
    start = time.perf_counter()
    ttfb = None
    buf = bytearray()
    async with client.stream("POST", url, **kw) as r:
        if r.status_code >= 400:
            body = await r.aread()
            raise RuntimeError(f"HTTP {r.status_code}: {body[:300].decode(errors='replace')}")
        async for chunk in r.aiter_bytes():
            if ttfb is None and chunk:
                ttfb = round((time.perf_counter() - start) * 1000)
            buf.extend(chunk)
    return Audio(bytes(buf), ext, ttfb or 0)


def _elevenlabs(model: str) -> SynthFn:
    async def run(client: httpx.AsyncClient, text: str, gender: str) -> Audio:
        return await _stream_post(
            client,
            f"https://api.elevenlabs.io/v1/text-to-speech/{VOICES['elevenlabs'][gender]}/stream",
            "mp3",
            params={"output_format": "mp3_44100_128"},
            headers={"xi-api-key": env("ELEVENLABS_API_KEY")},
            json={"text": text, "model_id": model},
        )

    return run


def _sarvam_tts(model: str) -> SynthFn:
    async def run(client: httpx.AsyncClient, text: str, gender: str) -> Audio:
        speaker = VOICES["sarvam-v4-flash" if model == "bulbul:v4-flash" else "sarvam-v3"][gender]
        start = time.perf_counter()
        r = await client.post(
            "https://api.sarvam.ai/text-to-speech",
            headers={"api-subscription-key": env("SARVAM_API_KEY")},
            json={"text": text, "language_code": "en-IN", "model": model, "speaker": speaker,
                  "output_audio_codec": "wav", "speech_sample_rate": 24000},
        )
        ttfb = round((time.perf_counter() - start) * 1000)
        _raise_for(r)
        audios = r.json()["audios"]
        if len(audios) == 1:
            return Audio(base64.b64decode(audios[0]), "wav", ttfb)
        # Long text comes back as several WAVs: join their PCM frames.
        import io
        import wave

        out = io.BytesIO()
        with wave.open(out, "wb") as dst:
            for i, a in enumerate(audios):
                with wave.open(io.BytesIO(base64.b64decode(a))) as src:
                    if i == 0:
                        dst.setparams(src.getparams())
                    dst.writeframes(src.readframes(src.getnframes()))
        return Audio(out.getvalue(), "wav", ttfb)

    return run


async def _smallest(client: httpx.AsyncClient, text: str, gender: str) -> Audio:
    return await _stream_post(
        client, "https://api.smallest.ai/waves/v1/tts", "wav",
        headers={"Authorization": f"Bearer {env('SMALLEST_API_KEY')}", "Accept": "audio/wav"},
        json={"text": text, "voice_id": VOICES["smallest"][gender], "model": "lightning_v3.1_pro",
              "sample_rate": 24000, "language": "en", "output_format": "wav"},
    )


async def _cartesia(client: httpx.AsyncClient, text: str, gender: str) -> Audio:
    return await _stream_post(
        client, "https://api.cartesia.ai/tts/bytes", "wav",
        headers={"Authorization": f"Bearer {env('CARTESIA_API_KEY')}", "Cartesia-Version": "2026-08-14"},
        json={"model_id": "sonic-3.6", "transcript": text, "voice": {"id": VOICES["cartesia"][gender]},
              "output_format": {"container": "wav", "encoding": "pcm_s16le", "sample_rate": 24000},
              "language": "en"},
    )


def _polly(engine: str) -> SynthFn:
    async def run(client: httpx.AsyncClient, text: str, gender: str) -> Audio:
        import boto3

        voice = VOICES[f"polly-{engine}"][gender]

        def call() -> Audio:
            polly = boto3.client("polly", region_name=AWS_REGION)
            start = time.perf_counter()
            r = polly.synthesize_speech(Engine=engine, VoiceId=voice, LanguageCode="en-IN",
                                        OutputFormat="mp3", Text=text)
            stream = r["AudioStream"]
            first = stream.read(4096)
            ttfb = round((time.perf_counter() - start) * 1000)
            return Audio(first + stream.read(), "mp3", ttfb)

        audio = await asyncio.to_thread(call)
        observability.record("AWS Polly SynthesizeSpeech (SDK, not httpx)", "http",
                             meta={"engine": engine, "voice": voice, "region": AWS_REGION})
        return audio

    return run


# --- Self-hosted open-source TTS ------------------------------------------------
# Any server that speaks OpenAI's /v1/audio/speech works: Kokoro-FastAPI, Speaches, ...
async def _local_tts(client: httpx.AsyncClient, text: str, gender: str) -> Audio:
    voice = env("LOCAL_TTS_VOICE_MALE" if gender == "male" else "LOCAL_TTS_VOICE_FEMALE") or (
        "am_michael" if gender == "male" else "af_heart"
    )
    return await _stream_post(
        client,
        f"{_local_url('LOCAL_TTS_URL')}/audio/speech",
        "mp3",
        json={"model": env("LOCAL_TTS_MODEL") or "kokoro", "voice": voice, "input": text,
              "response_format": "mp3", "speed": 1.0},
        timeout=LOCAL_TIMEOUT_S,
    )


TTS_PROVIDERS: dict[str, TTSProvider] = {p.id: p for p in [
    TTSProvider("sarvam-bulbul-v3", "Sarvam", "Sarvam Bulbul v3", "bulbul:v3", "SARVAM_API_KEY",
                _sarvam_tts("bulbul:v3"), note="Indian voices (Priya / Shubh). JSON + base64, so no streaming."),
    TTSProvider("sarvam-bulbul-v4-flash", "Sarvam", "Sarvam Bulbul v4 Flash", "bulbul:v4-flash",
                "SARVAM_API_KEY", _sarvam_tts("bulbul:v4-flash"), note="Cheaper, conversational voices."),
    TTSProvider("smallest-lightning-v3.1-pro", "Smallest.ai", "Smallest Lightning v3.1 Pro",
                "lightning_v3.1_pro", "SMALLEST_API_KEY", _smallest, note="Indian voices, streams audio."),
    TTSProvider("elevenlabs-flash-v2.5", "ElevenLabs", "ElevenLabs Flash v2.5", "eleven_flash_v2_5",
                "ELEVENLABS_API_KEY", _elevenlabs("eleven_flash_v2_5"),
                note="Free plan: built-in non-Indian voices only."),
    TTSProvider("elevenlabs-v4-turbo", "ElevenLabs", "ElevenLabs v4 Turbo", "eleven_v4_turbo",
                "ELEVENLABS_API_KEY", _elevenlabs("eleven_v4_turbo"),
                note="Free plan: built-in non-Indian voices only."),
    TTSProvider("cartesia-sonic-3.6", "Cartesia", "Cartesia Sonic 3.6", "sonic-3.6", "CARTESIA_API_KEY",
                _cartesia, note="Not run yet against a real key."),
    TTSProvider("aws-polly-neural", "AWS", "AWS Polly Neural (Kajal)", "neural", "AWS", _polly("neural"),
                note="Needs AWS keys and `pip install boto3`."),
    TTSProvider("aws-polly-generative", "AWS", "AWS Polly Generative", "generative", "AWS",
                _polly("generative"), note="Needs AWS keys and `pip install boto3`."),
    TTSProvider("local-kokoro", "Self-hosted", "Local Kokoro-82M (open source)", env("LOCAL_TTS_MODEL") or "kokoro",
                "LOCAL_TTS_URL", _local_tts,
                note="Kokoro in our own Docker container: no per-character fee, text never leaves the machine.",
                timeout_s=LOCAL_TIMEOUT_S),
]}


@dataclass
class TTSResult:
    audio: Audio | None
    total_ms: int
    error: str | None


async def synthesize(p: TTSProvider, text: str, gender: str) -> TTSResult:
    start = time.perf_counter()
    with observability.span(
        f"Text-to-speech · {p.label}", "vendor",
        request={"provider": p.id, "model": p.model, "voice": gender, "chars": len(text), "text": text},
    ) as sp:
        try:
            audio = await asyncio.wait_for(p.fn(http_client(), text, gender), timeout=p.timeout_s or REQUEST_TIMEOUT_S)
            result = TTSResult(audio, round((time.perf_counter() - start) * 1000), None)
            sp.response = {"audio": f"{audio.ext}, {len(audio.data) / 1024:.0f} KB", "ttfb_ms": audio.ttfb_ms}
        except Exception as exc:  # noqa: BLE001
            msg = str(exc) or type(exc).__name__
            if isinstance(exc, TimeoutError):
                msg = f"Timed out after {REQUEST_TIMEOUT_S:.0f} s"
            result = TTSResult(None, round((time.perf_counter() - start) * 1000), observability.redact(msg)[:400])
            sp.status, sp.error = "error", result.error
    return result
