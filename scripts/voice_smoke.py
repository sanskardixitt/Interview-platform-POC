"""Live smoke test of the voice interview against real vendors (costs a fraction of a cent).

    docker compose exec app python scripts/voice_smoke.py [stt_provider] [tts_provider]

1. creates an interview, 2. speaks the first question (TTS), 3. synthesizes a
spoken answer and sends it through /transcribe (STT), 4. submits it, then
prints the server traces and the cost ledger.
"""

import array
import asyncio
import io
import json
import sys
import uuid
import wave

import httpx

from app.voice.providers import TTS_PROVIDERS, synthesize

BASE = "http://127.0.0.1:8000/api/v2"
STT = sys.argv[1] if len(sys.argv) > 1 else "deepgram-nova3"
TTS = sys.argv[2] if len(sys.argv) > 2 else "sarvam-bulbul-v3"
ANSWER = (
    "I would keep a double entry ledger in Postgres. Every transfer writes a debit and a credit "
    "in one transaction and locks the sender's account row, so two transfers cannot overdraw it."
)


def to_16k_mono(wav: bytes) -> bytes:
    with wave.open(io.BytesIO(wav)) as w:
        rate, ch = w.getframerate(), w.getnchannels()
        pcm = array.array("h", w.readframes(w.getnframes()))
    if ch == 2:
        pcm = array.array("h", ((pcm[i] + pcm[i + 1]) // 2 for i in range(0, len(pcm), 2)))
    step = rate / 16000
    out = array.array("h", (pcm[int(i * step)] for i in range(int(len(pcm) / step))))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(out.tobytes())
    return buf.getvalue()


def show(title: str, body) -> None:
    print(f"\n=== {title}\n{json.dumps(body, indent=2)[:1500]}")


def main() -> None:
    c = httpx.Client(timeout=120)
    s = c.post(f"{BASE}/sessions", json={"candidate_id": f"smoke-voice-{uuid.uuid4().hex[:6]}", "resume_text": None})
    s.raise_for_status()
    sid = s.json()["session_id"]
    print("session", sid)

    r = c.post(f"{BASE}/exam/{sid}/speech", json={"what": "current", "provider": TTS, "voice": "female"})
    show(f"speech ({r.status_code}) request_id={r.headers['x-request-id']}", r.json())
    audio = c.get("http://127.0.0.1:8000" + r.json()["audio_url"])
    print("audio bytes", len(audio.content), audio.headers.get("content-type"))

    spoken = asyncio.run(synthesize(TTS_PROVIDERS["sarvam-bulbul-v3"], ANSWER, "male"))
    wav = to_16k_mono(spoken.audio.data)
    r = c.post(f"{BASE}/exam/{sid}/transcribe", files={"audio": ("a.wav", wav, "audio/wav")},
               data={"provider": STT, "language": "en-IN"})
    show(f"transcribe ({r.status_code}) request_id={r.headers['x-request-id']}", r.json())
    stt = r.json()
    trace = c.get(f"{BASE}/traces/{r.headers['x-request-id']}").json()
    print("transcribe spans:", [(sp["kind"], sp["name"], sp["duration_ms"]) for sp in trace["spans"]])
    http_span = next(sp for sp in trace["spans"] if sp["kind"] == "http")
    print("vendor auth header in trace:", {k: v for k, v in http_span["request"]["headers"].items() if "auth" in k.lower() or "key" in k.lower()})

    r = c.post(f"{BASE}/exam/{sid}/answers", json={"answer": stt["text"], "transcript_id": stt["transcript_id"]})
    print("\nanswer status", r.status_code, "next prompt:", (r.json().get("current") or {}).get("prompt"))
    trace = c.get(f"{BASE}/traces/{r.headers['x-request-id']}").json()
    print("answer spans:", [(sp["kind"], sp["name"], sp["duration_ms"]) for sp in trace["spans"]])
    show("costs", c.get(f"{BASE}/voice/sessions/{sid}/costs").json())


if __name__ == "__main__":
    main()
