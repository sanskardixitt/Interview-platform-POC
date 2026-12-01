"""Voice settings: limits, list prices and voice presets.

Prices are list prices (USD) checked Nov 2026 in the voice-compare POC, before
free credits, GST or enterprise discounts. They are estimates for comparing
vendors, not invoices.
"""

from __future__ import annotations

import os
from pathlib import Path

from app.config import PROJECT_ROOT


def env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def _int(name: str, default: int) -> int:
    try:
        return int(env(name) or default)
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(env(name) or default)
    except ValueError:
        return default


VOICE_DIR = Path(env("VOICE_DATA_DIR") or PROJECT_ROOT / "data" / "voice")
TTS_CACHE_DIR = VOICE_DIR / "tts"
ANSWER_AUDIO_DIR = VOICE_DIR / "answers"

# Candidate audio is personal data: keep it only when reviewers need to replay it.
STORE_ANSWER_AUDIO = env("VOICE_STORE_ANSWER_AUDIO", "true").lower() in {"1", "true", "yes"}
MIN_ANSWER_SECONDS = 1.0
MAX_ANSWER_SECONDS = _int("VOICE_MAX_ANSWER_SECONDS", 240)
# 16 kHz mono 16-bit = 32 kB/s, plus multipart overhead.
MAX_UPLOAD_BYTES = MAX_ANSWER_SECONDS * 32_000 + 64_000
MAX_TRANSCRIBES_PER_TURN = _int("VOICE_MAX_TRANSCRIBES_PER_TURN", 5)
# Hard stop on vendor spend per interview (STT + TTS + LLM), so a stuck client or
# an abusive loop cannot run up a bill.
SESSION_BUDGET_USD = _float("VOICE_SESSION_BUDGET_USD", 0.50)
REQUEST_TIMEOUT_S = _float("VOICE_REQUEST_TIMEOUT_S", 45.0)
DEFAULT_STT = env("VOICE_DEFAULT_STT", "deepgram-nova3")
DEFAULT_TTS = env("VOICE_DEFAULT_TTS", "sarvam-bulbul-v3")

INR_PER_USD = 95.0

STT_USD_PER_MIN = {
    "deepgram-nova3": 0.0052,
    "assemblyai-stt37": 0.21 / 60,
    "sarvam-saaras-v4": 0.49 / INR_PER_USD,
    "sarvam-saaras-v3-roman": 0.49 / INR_PER_USD,
    "elevenlabs-scribe-v3": 0.22 / 60,
    "aws-transcribe": 0.010,
    "local-whisper": 0.0,  # self-hosted: you pay for the machine, not per minute
}

TTS_USD_PER_1K_CHARS = {
    "elevenlabs-flash-v2.5": 0.04,
    "elevenlabs-v4-turbo": 0.04,
    "sarvam-bulbul-v3": 3.0 / INR_PER_USD,
    "sarvam-bulbul-v4-flash": 2.0 / INR_PER_USD,
    "smallest-lightning-v3.1-pro": 0.0175,
    "cartesia-sonic-3.6": 0.045,
    "aws-polly-neural": 0.016,
    "aws-polly-generative": 0.030,
    "local-kokoro": 0.0,  # self-hosted
}

VOICES = {
    # Free ElevenLabs accounts cannot use library (Indian) voices over the API.
    "elevenlabs": {"female": "Xb7hH8MSUJpSbSDYk0k2", "male": "JBFqnCBsd6RMkjVDRZzb"},  # Alice / George
    "sarvam-v3": {"female": "priya", "male": "shubh"},
    "sarvam-v4-flash": {"female": "simran_en_conversation", "male": "dev_en_conversational"},
    "smallest": {"female": "meher", "male": "aviraj"},
    "cartesia": {
        "female": env("CARTESIA_VOICE_FEMALE") or "db6b0ed5-d5d3-463d-ae85-518a07d3c2b4",
        "male": env("CARTESIA_VOICE_MALE") or "db6b0ed5-d5d3-463d-ae85-518a07d3c2b4",
    },
    "polly-neural": {"female": "Kajal", "male": "Kajal"},
    "polly-generative": {"female": "Kajal", "male": "Arjun"},
}

# Generic tech vocabulary sent to STT vendors as recognition boosts. Words that
# are also a question's signal leak terms are removed per question (see
# ``safe_keyterms``): boosting the exact words we score on could make the
# transcript "hear" evidence the candidate never said.
KEYTERMS = [
    "Kafka", "Kubernetes", "gRPC", "PostgreSQL", "Postgres", "Redis", "microservices",
    "API", "webhook", "UPI", "NPCI", "p99", "SQS", "DynamoDB", "Elasticsearch", "CI/CD",
]
AWS_REGION = env("AWS_REGION") or "ap-south-1"
