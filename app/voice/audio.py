"""WAV helpers. The browser always uploads 16 kHz mono 16-bit PCM WAV, so the
server validates that exact format instead of shelling out to ffmpeg for
arbitrary (and potentially hostile) media."""

from __future__ import annotations

import array
import io
import wave

TARGET_RATE = 16000


class AudioFormatError(ValueError):
    pass


def wav_duration(wav: bytes) -> float:
    """Validate a 16 kHz mono s16le WAV and return its length in seconds."""
    if len(wav) < 44 or wav[:4] != b"RIFF" or wav[8:12] != b"WAVE":
        raise AudioFormatError("Upload must be a WAV file.")
    try:
        with wave.open(io.BytesIO(wav)) as w:
            if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (TARGET_RATE, 1, 2):
                raise AudioFormatError(
                    f"Audio must be 16 kHz mono 16-bit (got {w.getframerate()} Hz, "
                    f"{w.getnchannels()} ch, {8 * w.getsampwidth()}-bit)."
                )
            return w.getnframes() / w.getframerate()
    except (wave.Error, EOFError) as exc:
        raise AudioFormatError(f"Could not read the WAV file: {exc}") from exc


def peak_level(wav: bytes) -> float:
    """Peak amplitude 0..1, used to reject silent recordings before paying a vendor."""
    with wave.open(io.BytesIO(wav)) as w:
        pcm = array.array("h", w.readframes(w.getnframes()))
    return max((abs(s) for s in pcm[::8]), default=0) / 32768


def split_wav(wav: bytes, max_s: float = 29.0, search_s: float = 8.0) -> list[bytes]:
    """Split into chunks <= max_s, cutting at the quietest 20 ms frame near each
    boundary so words are rarely cut in half (Sarvam's REST API takes <= 30 s)."""
    with wave.open(io.BytesIO(wav)) as w:
        rate = w.getframerate()
        pcm = array.array("h", w.readframes(w.getnframes()))
    frame = rate // 50
    max_n, search_n = int(max_s * rate), int(search_s * rate)
    chunks, start = [], 0
    while len(pcm) - start > max_n:
        lo, hi = start + max_n - search_n, start + max_n
        best, best_energy = hi, float("inf")
        for f in range(lo, hi - frame, frame):
            energy = sum(abs(s) for s in pcm[f : f + frame : 4])
            if energy < best_energy:
                best, best_energy = f + frame // 2, energy
        chunks.append(pcm[start:best])
        start = best
    chunks.append(pcm[start:])

    out = []
    for chunk in chunks:
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(chunk.tobytes())
        out.append(buf.getvalue())
    return out
