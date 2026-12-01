"""Build speech-layer-hld.docx: high-level design of the STT + TTS layer (POC).

Usage (from anywhere):
    python 09-ai-interview-platform/make_hld_docx.py            # writes next to this script
    python 09-ai-interview-platform/make_hld_docx.py out.docx   # custom path

"Today" figures are measured on the platform DB (data/interview_poc.db, tests of
26-27 Nov 2026); see voice-interview-measured-pricing.docx. Targets marked
"proposed" are not yet agreed.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _docx_lib import BULLET, GREY, flow, p, save, table  # noqa: E402

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "speech-layer-hld.docx")
TITLE = "Speech Layer (STT + TTS) — High-Level Design"

body = []
add = body.append


def bullets(items, after=40):
    for t in items:
        add(p(t, num=BULLET, after=after))


add(p(TITLE, style="Title"))
add(p("POC  ·  Version 0.1  ·  1 December 2026", color=GREY, after=240))

# 1 Purpose and scope
add(p("1. Purpose and scope", style="Heading1"))
add(p("This design covers how the AI interviewer **listens (speech-to-text, STT)** and **speaks "
      "(text-to-speech, TTS)** in real time, and how speech connects to the other platform modules. "
      "The POC must prove three things: natural turn-taking, a reliable transcript and a controlled cost."))
add(table([["In scope", "Out of scope"],
           ["Live STT and TTS for voice interviews\n"
            "Vendor adapters and automatic failover\n"
            "Speech events for other modules\n"
            "Cost and latency tracking\n"
            "Consent and data controls",
            "Video and proctoring models\n"
            "Evaluation and scoring logic\n"
            "ATS integration\n"
            "Phone (PSTN) interviews\n"
            "Languages other than English and Hinglish"]],
          [4650, 4650]))

# 2 Architecture
add(p("2. Architecture overview", style="Heading1"))
add(p("**Hot path (real time):** runs inside the interview agent process, with no extra network hops."))
add(flow(["Candidate mic", "LiveKit (WebRTC)", "STT", "Turn detector", "Interview engine", "TTS",
          "Candidate speaker"]))
add(p("**Cold path (async):** speech publishes events; other modules consume them without slowing the "
      "conversation."))
add(flow(["Speech events", "Event bus", "Integrity · Evaluation · Replay · Cost · Monitoring"],
         box_w=2300, arrow_w=300))
add(p("Detailed diagram: diagrams/12-speech-layer-integration.excalidraw", color=GREY, size=18))

# 3 Components
add(p("3. Components", style="Heading1"))
add(table([["Component", "Responsibility"],
           ["Voice client (browser)", "Mic capture, echo cancellation, playback, consent screen"],
           ["Media transport (LiveKit)", "Real-time audio in and out over WebRTC"],
           ["Audio ingress", "Noise suppression, voice activity detection, resampling"],
           ["STT orchestrator", "Streams audio to the STT vendor; returns partial and final transcripts"],
           ["Turn detector", "Decides when the candidate has finished; allows thinking pauses"],
           ["TTS orchestrator", "Speaks the interviewer's text sentence by sentence; caches audio; "
                                "stops when the candidate interrupts"],
           ["Provider router", "One interface for all vendors; picks by health, region and tenant; failover"],
           ["Guards", "Consent, budget cap, rate limits, redaction of personal data"],
           ["Event publisher", "Publishes speech events for other modules"]],
          [2700, 6600]))

# 4 Integration
add(p("4. Integration with other modules", style="Heading1"))
add(table([["Module", "Receives from speech", "Sends to speech"],
           ["Live Interview", "Final transcript, end-of-turn signal", "Text to speak; stop on interruption"],
           ["Integrity (cheating)", "Transcript, voice features (speaker match, second voice, response delay)",
            "Request for a follow-up probe (never a rejection)"],
           ["Evaluation", "Timestamped transcript; audio for post-call re-transcription", "—"],
           ["Recording and replay", "Audio tracks, transcript timeline", "—"],
           ["Cost ledger", "STT seconds, TTS characters, vendor used", "Budget status"],
           ["Monitoring", "Latency per step, vendor errors, failovers", "—"]],
          [2300, 4200, 2800]))

# 5 Vendors
add(p("5. Vendor choices", style="Heading1"))
add(table([["Role", "Primary", "Fallback", "Reason"],
           ["Live STT", "Deepgram Nova-3", "Sarvam Saaras", "Low latency, key-term boosting; Sarvam for Hinglish "
                                                           "and India data residency"],
           ["TTS", "ElevenLabs (Flash / Turbo)", "Sarvam Bulbul", "First audio in 0.26–0.79 s measured, against "
                                                               "2.4 s for Sarvam"],
           ["Post-call STT", "AssemblyAI", "Sarvam batch", "Speaker separation and accuracy for evaluation"],
           ["Self-hosted option", "Whisper (STT), Kokoro (TTS)", "—", "Data-residency option; needs a GPU "
                                                                     "(about 60 s per answer measured on CPU)"]],
          [1700, 2200, 1700, 3700]))
add(p("All vendors sit behind one STT and one TTS interface, so any of them can be replaced without "
      "changing other modules.", color=GREY, size=18))

# 6 Decisions
add(p("6. Key design decisions", style="Heading1"))
bullets(["**Cascaded pipeline (STT → LLM → TTS)**, not speech-to-speech: it gives a transcript for "
         "evaluation and audit, and each vendor can be swapped.",
         "**Speech runs in-process on the hot path.** Integrity, evaluation, replay and cost are separate "
         "services fed by events.",
         "**TTS audio is cached.** Fixed prompts (intro, questions) are generated once.",
         "**The interviewer speaks only approved text:** the current question, intro or outro. It cannot be "
         "used to speak arbitrary text.",
         "**The current batch flow stays as a fallback** when live streaming fails."])

# 7 Targets
add(p("7. Targets and current baseline", style="Heading1"))
add(table([["Area", "Target", "Today (measured)"],
           ["Response time, voice to voice", "p95 under 1.5 s", "Not measured end to end; batch STT 3.0 s "
                                                                "and Sarvam TTS 2.4 s (medians)"],
           ["TTS first audio", "Under 150 ms (design budget)", "ElevenLabs 0.26–0.79 s; Sarvam 2.4 s"],
           ["STT accuracy (Indian English, Hinglish)", "Word error rate ≤ 10% (proposed)", "Not measured yet"],
           ["Cost per 30-min interview (STT + TTS + LLM)", "≤ $0.30 (proposed)", "$0.21 projected"],
           ["Vendor outage", "Interview continues on fallback", "Manual vendor switch or typing"],
           ["Security and privacy", "Consent first; keys server-side; India region option",
            "Consent and key redaction done"]],
          [3000, 2900, 3400]))

# 8 Plan
add(p("8. POC plan", style="Heading1"))
add(table([["Phase", "Deliverable", "Status"],
           ["0. Batch voice", "Record, transcribe, speak; vendor adapters, cache, cost ledger, guards", "Done"],
           ["1. Live streaming", "LiveKit streaming STT and TTS, turn detection, interruption", "Next"],
           ["2. Integration", "Speech events consumed by Integrity and the cost ledger", "Planned"],
           ["3. Validation", "Latency, accuracy and cost measured on 3 full 30-minute mock interviews",
            "Planned"]],
          [2100, 5800, 1400]))

# 9 Risks
add(p("9. Risks", style="Heading1"))
add(table([["Risk", "Mitigation"],
           ["Slow TTS makes the interviewer feel robotic", "ElevenLabs as primary; sentence streaming; "
                                                          "pre-generated fixed prompts"],
           ["Hinglish transcription errors", "Golden audio test set; technical key terms; Sarvam fallback"],
           ["Vendor outage mid-interview", "Automatic failover, then text mode"],
           ["Candidate audio processed outside India", "Consent; India-region vendors or self-hosted models"],
           ["Cost rises with a stronger LLM", "Per-turn cost tracking; prompt caching; budget cap per interview"]],
          [3800, 5500]))

# 10 Assumptions / open questions
add(p("10. Assumptions and open questions", style="Heading1"))
add(p("**Assumptions**", after=60))
bullets(["LiveKit Agents is the media stack, as in the platform blueprint.",
         "The POC covers English and Hinglish only.",
         "Only the interview product uses the speech layer."])
add(p("**Open questions**", after=60))
bullets(["Must candidate audio stay in India for every client?",
         "Which LLM goes live: Groq (tested) or Claude Haiku?",
         "Is there a GPU budget for self-hosted models?"])

save(body, OUT, TITLE)
