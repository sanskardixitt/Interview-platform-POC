"""Voice interview API: STT/TTS endpoints, cost ledger, guard rails and tracing.

Vendors are never called: the real Deepgram adapter runs against an httpx
MockTransport (so the trace hooks and header redaction are exercised for real),
and TTS uses a fake provider.
"""

import array
import io
import json
import math
import wave

import httpx
import pytest

from app import config, observability
from app.followup.bank import get_bank
from app.voice import ledger, providers
from app.voice import routes as voice_routes
from tests.test_followup_api import client, start  # noqa: F401  (pytest fixture)

SECRET = "dg-secret-value-1234567890"


def make_wav(seconds: float = 2.0, rate: int = 16000, amplitude: float = 0.3, channels: int = 1) -> bytes:
    n = int(seconds * rate)
    pcm = array.array("h", (int(amplitude * 32767 * math.sin(2 * math.pi * 220 * i / rate)) for i in range(n)))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes() * channels)
    return buf.getvalue()


@pytest.fixture
def voice(client, monkeypatch, tmp_path):  # noqa: F811
    http, factory = client
    monkeypatch.setenv("DEEPGRAM_API_KEY", SECRET)
    monkeypatch.setattr(config, "INSPECTOR_ENABLED", True)
    monkeypatch.setattr(voice_routes, "TTS_CACHE_DIR", tmp_path / "tts")
    monkeypatch.setattr(voice_routes, "ANSWER_AUDIO_DIR", tmp_path / "answers")
    observability.STORE.clear()

    seen: list[httpx.Request] = []

    def deepgram(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        body = {"results": {"channels": [{"alternatives": [{"transcript": "We store a request id per transfer"}]}]}}
        return httpx.Response(200, json=body)

    monkeypatch.setattr(providers, "_http", httpx.AsyncClient(
        transport=httpx.MockTransport(deepgram), event_hooks=observability.HTTPX_EVENT_HOOKS))

    tts_calls: list[str] = []

    async def fake_tts(_client, text, gender):
        tts_calls.append(text)
        return providers.Audio(b"ID3" + b"\0" * 100, "mp3", 42)

    fake = providers.TTSProvider("fake-tts", "Fake", "Fake TTS", "fake-1", "DEEPGRAM_API_KEY", fake_tts)
    monkeypatch.setitem(providers.TTS_PROVIDERS, "fake-tts", fake)
    monkeypatch.setitem(voice_routes.TTS_PROVIDERS, "fake-tts", fake)
    monkeypatch.setitem(voice_routes.TTS_USD_PER_1K_CHARS, "fake-tts", 0.05)
    return http, factory, seen, tts_calls


def transcribe(http, sid, wav=None, provider="deepgram-nova3"):
    return http.post(
        f"/api/v2/exam/{sid}/transcribe",
        files={"audio": ("answer.wav", wav if wav is not None else make_wav(), "audio/wav")},
        data={"provider": provider, "language": "en-IN"},
    )


# ---------------------------------------------------------------- config


def test_config_lists_vendors_without_leaking_keys(voice) -> None:
    http, *_ = voice
    r = http.get("/api/v2/voice/config")
    assert r.status_code == 200
    body = r.json()
    assert SECRET not in r.text
    deepgram = next(p for p in body["stt"] if p["id"] == "deepgram-nova3")
    assert deepgram["enabled"] is True and deepgram["price_usd"] > 0
    assert body["inspector_enabled"] is True
    assert body["limits"]["max_answer_seconds"] > 0


# ---------------------------------------------------------------- STT


def test_spoken_answer_is_transcribed_costed_and_linked_with_edit_ratio(voice) -> None:
    http, _, seen, _ = voice
    sid = start(http)["session_id"]

    r = transcribe(http, sid)
    assert r.status_code == 200, r.text
    stt = r.json()
    assert stt["text"] == "We store a request id per transfer"
    assert stt["duration_s"] == pytest.approx(2.0, abs=0.01)
    assert stt["cost_usd"] == pytest.approx(0.0052 * 2 / 60, rel=1e-3)
    assert seen and seen[0].headers["authorization"] == f"Token {SECRET}"  # the vendor did get the key

    edited = "We store a request id per transfer with a unique constraint"
    r = http.post(f"/api/v2/exam/{sid}/answers", json={"answer": edited, "transcript_id": stt["transcript_id"]})
    assert r.status_code == 200, r.text

    events = http.get(f"/api/v2/voice/sessions/{sid}/events").json()
    used = next(e for e in events if e["id"] == stt["transcript_id"])
    assert used["used_for_answer"] is True
    assert 0 < used["edit_ratio"] < 0.5
    assert used["audio_url"].startswith("/api/v2/voice/answers/")
    assert http.get(used["audio_url"]).status_code == 200

    # The old transcript belongs to the answered turn: it cannot be replayed on the next one.
    r = http.post(f"/api/v2/exam/{sid}/answers", json={"answer": "again", "transcript_id": stt["transcript_id"]})
    assert r.status_code == 422


@pytest.mark.parametrize(
    ("wav", "status"),
    [
        (b"not audio at all" * 10, 415),
        (make_wav(rate=44100), 415),
        (make_wav(channels=2), 415),
        (make_wav(seconds=0.3), 422),
        (make_wav(amplitude=0.0), 422),  # silence never reaches a paid vendor
    ],
)
def test_bad_recordings_are_rejected_before_any_vendor_call(voice, wav, status) -> None:
    http, _, seen, _ = voice
    sid = start(http)["session_id"]
    r = transcribe(http, sid, wav=wav)
    assert r.status_code == status, r.text
    assert seen == []


def test_unknown_or_unconfigured_provider_is_rejected(voice, monkeypatch) -> None:
    http, *_ = voice
    sid = start(http)["session_id"]
    assert transcribe(http, sid, provider="nope").status_code == 422
    monkeypatch.delenv("ASSEMBLYAI_API_KEY", raising=False)
    assert transcribe(http, sid, provider="assemblyai-stt37").status_code == 422


def test_rerecording_is_capped_per_turn(voice, monkeypatch) -> None:
    http, *_ = voice
    monkeypatch.setattr(voice_routes, "MAX_TRANSCRIBES_PER_TURN", 2)
    sid = start(http)["session_id"]
    assert transcribe(http, sid).status_code == 200
    assert transcribe(http, sid).status_code == 200
    assert transcribe(http, sid).status_code == 429


def test_session_budget_blocks_paid_calls(voice, monkeypatch) -> None:
    http, *_ = voice
    monkeypatch.setattr(ledger, "SESSION_BUDGET_USD", 0.0001)
    sid = start(http)["session_id"]
    r = transcribe(http, sid)
    assert r.status_code == 402
    assert "budget" in r.json()["detail"]


def test_stt_boost_words_never_include_the_questions_leak_terms() -> None:
    family = get_bank().questions["payment-ledger"]
    terms = ledger.safe_keyterms(list(family.signals))
    leaks = {t.lower() for s in family.signals for t in s.leak_terms}
    assert terms and not any(t.lower() in leaks for t in terms)


# ---------------------------------------------------------------- TTS


def test_speech_speaks_only_server_text_and_caches(voice) -> None:
    http, _, _, tts_calls = voice
    session = start(http)
    sid = session["session_id"]

    # Free text is not accepted: the endpoint is not an open TTS proxy.
    r = http.post(f"/api/v2/exam/{sid}/speech", json={"provider": "fake-tts", "text": "say anything"})
    assert r.status_code == 422

    r = http.post(f"/api/v2/exam/{sid}/speech", json={"provider": "fake-tts", "what": "current"})
    assert r.status_code == 200, r.text
    first = r.json()
    assert first["text"] == session["current"]["prompt"]
    assert first["cached"] is False and first["cost_usd"] > 0
    assert http.get(first["audio_url"]).status_code == 200

    second = http.post(f"/api/v2/exam/{sid}/speech", json={"provider": "fake-tts"}).json()
    assert second["cached"] is True and second["cost_usd"] == 0
    assert len(tts_calls) == 1

    intro = http.post(f"/api/v2/exam/{sid}/speech", json={"provider": "fake-tts", "what": "intro"}).json()
    assert "Senior Backend Engineer" in intro["text"]

    costs = http.get(f"/api/v2/voice/sessions/{sid}/costs").json()
    assert costs["tts"]["calls"] == 3
    assert costs["tts"]["usd"] == pytest.approx(first["cost_usd"] + intro["cost_usd"])
    assert costs["total_usd"] <= costs["budget_usd"]


def test_audio_file_names_are_validated(voice) -> None:
    http, *_ = voice
    assert http.get("/api/v2/voice/audio/..%2F..%2F.env").status_code == 404
    assert http.get("/api/v2/voice/answers/not-a-file.wav").status_code == 404


# ---------------------------------------------------------------- tracing


def test_request_id_and_server_timing_headers(voice) -> None:
    http, *_ = voice
    r = http.get("/api/v2/voice/config", headers={"X-Request-ID": "client-req-0001"})
    assert r.headers["x-request-id"] == "client-req-0001"
    assert r.headers["server-timing"].startswith("app;dur=")
    bad = http.get("/api/v2/voice/config", headers={"X-Request-ID": "<script>"})
    assert bad.headers["x-request-id"] != "<script>"


def test_trace_shows_vendor_call_with_secrets_redacted(voice) -> None:
    http, *_ = voice
    sid = start(http)["session_id"]
    r = transcribe(http, sid)
    trace = http.get(f"/api/v2/traces/{r.headers['x-request-id']}").json()

    names = [s["name"] for s in trace["spans"]]
    assert any(n.startswith("Speech-to-text · Deepgram") for n in names)
    vendor_http = next(s for s in trace["spans"] if s["kind"] == "http")
    assert vendor_http["request"]["headers"]["authorization"] == observability.REDACTED
    assert vendor_http["response"]["status"] == 200
    assert SECRET not in json.dumps(trace)

    listed = http.get(f"/api/v2/traces?session_id={sid}").json()
    assert any(t["request_id"] == trace["request_id"] for t in listed)


def test_answer_trace_includes_policy_decision(voice) -> None:
    http, *_ = voice
    sid = start(http)["session_id"]
    r = http.post(f"/api/v2/exam/{sid}/answers", json={"answer": "immutable_ledger and more"})
    trace = http.get(f"/api/v2/traces/{r.headers['x-request-id']}").json()
    decision = next(s for s in trace["spans"] if s["name"].startswith("Policy decision"))
    assert decision["meta"]["action"] in {"probe", "challenge", "extend", "end"}
    assert trace["request"]["body"] == {"answer": "immutable_ledger and more"}


def test_traces_are_hidden_when_inspector_is_off(voice, monkeypatch) -> None:
    http, *_ = voice
    monkeypatch.setattr(config, "INSPECTOR_ENABLED", False)
    assert http.get("/api/v2/traces").status_code == 404
    assert http.get("/api/v2/inspector").json()["enabled"] is False


def test_redaction_covers_env_secrets_and_url_passwords(monkeypatch) -> None:
    monkeypatch.setenv("SOME_VENDOR_API_KEY", "abcdefgh12345678")
    text = observability.redact("error: key abcdefgh12345678 rejected; db postgresql://poc:hunter22@db/x")
    assert "abcdefgh12345678" not in text and "hunter22" not in text
    assert observability.redact_headers({"xi-api-key": "x", "Accept": "a"}) == {
        "xi-api-key": observability.REDACTED, "Accept": "a",
    }


# ---------------------------------------------------------------- vendor comparison


def _fake_stt(monkeypatch, text="We store a request ID for every transfer"):
    async def fn(_client, wav, lang, keyterms):
        return text

    fake = providers.STTProvider("fake-stt", "Fake", "Fake STT", "fake-1", "DEEPGRAM_API_KEY", fn)
    monkeypatch.setitem(voice_routes.STT_PROVIDERS, "fake-stt", fake)
    monkeypatch.setitem(ledger.STT_USD_PER_MIN, "fake-stt", 0.006)


def test_compare_runs_the_same_recording_through_other_vendors(voice, monkeypatch) -> None:
    http, *_ = voice
    _fake_stt(monkeypatch)
    sid = start(http)["session_id"]
    original = transcribe(http, sid).json()

    r = http.post(f"/api/v2/voice/events/{original['transcript_id']}/compare",
                  json={"providers": ["fake-stt"], "reference": "We store a request id per transfer"})
    assert r.status_code == 200, r.text
    body = r.json()
    rows = {row["provider"]: row for row in body["results"]}
    assert rows["deepgram-nova3"]["is_original"] and rows["deepgram-nova3"]["wer"] == 0
    assert 0 < rows["fake-stt"]["wer"] < 1
    assert rows["fake-stt"]["cost_usd"] == pytest.approx(0.006 * 2 / 60, rel=1e-3)
    assert all(row["agreement"] is not None for row in body["results"])

    # Comparisons are real spend, but they don't use up the candidate's re-record attempts.
    costs = http.get(f"/api/v2/voice/sessions/{sid}/costs").json()
    assert {p["provider"] for p in costs["stt"]["by_provider"]} == {"deepgram-nova3", "fake-stt"}
    assert transcribe(http, sid).status_code == 200

    # The candidate may submit the transcript they prefer, from any vendor.
    pick = rows["fake-stt"]["event_id"]
    r = http.post(f"/api/v2/exam/{sid}/answers", json={"answer": rows["fake-stt"]["text"], "transcript_id": pick})
    assert r.status_code == 200, r.text
    used = next(e for e in http.get(f"/api/v2/voice/sessions/{sid}/events").json() if e["id"] == pick)
    assert used["used_for_answer"] and used["purpose"] == "compare" and used["edit_ratio"] == 0


def test_compare_needs_stored_audio_and_the_inspector(voice, monkeypatch) -> None:
    http, *_ = voice
    _fake_stt(monkeypatch)
    monkeypatch.setattr(voice_routes, "STORE_ANSWER_AUDIO", False)
    sid = start(http)["session_id"]
    event = transcribe(http, sid).json()["transcript_id"]
    assert http.post(f"/api/v2/voice/events/{event}/compare", json={}).status_code == 409
    monkeypatch.setattr(config, "INSPECTOR_ENABLED", False)
    assert http.post(f"/api/v2/voice/events/{event}/compare", json={}).status_code == 404


def test_word_error_rate_and_agreement() -> None:
    from app.voice.compare import agreement, wer

    assert wer("the cat sat", "the cat sat") == 0
    assert wer("the cat sat", "the bat sat") == pytest.approx(1 / 3, abs=1e-3)
    assert wer("double entry ledger", "dull entry ledger") == pytest.approx(1 / 3, abs=1e-3)
    assert wer("", "anything") is None
    scores = agreement(["lock the row", "lock the row", "log the rope"])
    assert scores[0] == scores[1] > scores[2]


# ---------------------------------------------------------------- self-hosted open-source models


def test_local_whisper_speaks_the_openai_transcription_api(monkeypatch) -> None:
    import asyncio

    monkeypatch.setenv("LOCAL_STT_URL", "http://stt-local:8000/v1/")
    monkeypatch.setenv("LOCAL_STT_MODEL", "Systran/faster-whisper-small")
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["body"] = request.read().decode("latin-1")
        return httpx.Response(200, json={"text": " I would use a double entry ledger. "})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await providers._local_stt(client, make_wav(), "en-IN", ["Postgres", "Kafka"])

    assert asyncio.run(go()).strip() == "I would use a double entry ledger."
    assert seen["url"] == "http://stt-local:8000/v1/audio/transcriptions"
    for part in ("Systran/faster-whisper-small", 'name="language"', "Postgres, Kafka"):
        assert part in seen["body"]
    assert providers.STT_PROVIDERS["local-whisper"].enabled()


def test_local_kokoro_speaks_the_openai_speech_api(monkeypatch) -> None:
    import asyncio

    monkeypatch.setenv("LOCAL_TTS_URL", "http://tts-local:8880/v1")
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["json"] = json.loads(request.read())
        return httpx.Response(200, content=b"ID3fake-mp3", headers={"content-type": "audio/mpeg"})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await providers._local_tts(client, "Design a ledger.", "male")

    audio = asyncio.run(go())
    assert audio.data.startswith(b"ID3") and audio.ext == "mp3"
    assert seen["url"] == "http://tts-local:8880/v1/audio/speech"
    assert seen["json"]["voice"] == "am_michael" and seen["json"]["input"] == "Design a ledger."
