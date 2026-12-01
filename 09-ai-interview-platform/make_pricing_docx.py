"""Build voice-interview-measured-pricing.docx with only the standard library (no python-docx).

Usage (from anywhere):
    python 09-ai-interview-platform/make_pricing_docx.py            # writes next to this script
    python 09-ai-interview-platform/make_pricing_docx.py out.docx   # custom path

Figures come from the platform DB (data/interview_poc.db), sessions a6f2fd39 (26 Nov 2026)
and f958042a (27 Nov 2026). After a new test, update the numbers below and re-run.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _docx_lib import BULLET, GREY, NUMBERED, p, save, table  # noqa: E402

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "voice-interview-measured-pricing.docx")

body = []
add = body.append

add(p("AI Voice Interview — Measured Pricing (POC)", style="Title"))
add(p("Prepared 1 December 2026  ·  Source: platform test data, 26–27 November 2026", color=GREY, after=240))

# 1 Summary
add(p("1. Summary", style="Heading1"))
add(p("A 30-minute AI voice interview costs about **$0.21 (₹20)** in speech and LLM usage, based on the latest "
      "platform tests. This covers speech-to-text (STT), text-to-speech (TTS) and the interview LLM only, at "
      "vendor list prices."))
add(table([["Metric", "USD", "INR"],
           ["Cost per minute (measured)", "$0.0072", "₹0.68"],
           ["Cost per answer (measured)", "$0.0086", "₹0.81"],
           ["**Cost per 30-min interview (projected)**", "**$0.21**", "**₹20**"],
           ["Worst case, no TTS caching", "$0.26", "₹25"]],
          [5000, 2000, 2000], total_rows=(3,)))
add(p("Text-to-speech is the largest cost at 49% of the total, followed by speech-to-text at 40% and the LLM at 11%."))

# 2 Unit prices
add(p("2. Unit prices used", style="Heading1"))
add(p("These are the list prices configured in the platform for the vendors used in the tests."))
add(table([["Service", "Vendor / model", "List price", "Role in tests"],
           ["STT", "Deepgram Nova-3", "$0.0052 per min", "Main STT"],
           ["STT", "ElevenLabs Scribe v3", "$0.0037 per min", "Some answers"],
           ["STT", "Sarvam Saaras v3", "₹0.49 per min ($0.0052)", "Latest test"],
           ["TTS", "Sarvam Bulbul v3", "₹3.00 per 1K chars ($0.0316)", "Main TTS"],
           ["TTS", "ElevenLabs v4 Turbo", "$0.040 per 1K chars", "Latest test"],
           ["LLM", "Groq gpt-oss-120b", "$0.15 / $0.60 per 1M tokens (input / output)", "All LLM calls"]],
          [900, 2300, 3900, 1900]))
add(p("Exchange rate: ₹95 = $1 (platform setting).", color=GREY, size=18))

# 3 Measured results
add(p("3. Measured results", style="Heading1"))
add(p("The main test (11 answers) is the basis for all projections. The latest test had only 2 answers, so "
      "fixed per-question TTS dominates its cost."))
add(table([["Item", "Main test — 26 Nov 2026", "Latest test — 27 Nov 2026"],
           ["Answers / duration", "11 answers / 13.2 min", "2 answers / 4.8 min"],
           ["STT", "478 s of audio — $0.0381", "48.5 s of audio — $0.0042"],
           ["TTS", "1,453 chars billed + 618 cached — $0.0459", "544 chars billed + 533 cached — $0.0203"],
           ["LLM", "21 calls, 29.5K tokens — $0.0103", "5 calls, 7.2K tokens — $0.0027"],
           ["**Total**", "**$0.0943 (₹9.0)**", "**$0.0271 (₹2.6)**"],
           ["Per answer", "$0.0086", "$0.0136"],
           ["Per minute", "$0.0072", "$0.0057"],
           ["Cost split (STT / TTS / LLM)", "40% / 49% / 11%", "15% / 75% / 10%"]],
          [2600, 3200, 3200], total_rows=(5,)))
add(p("Total spent across all platform testing (28 sessions, including vendor comparison runs): $0.43.",
      color=GREY, size=18))

# 4 Projection
add(p("4. Projection", style="Heading1"))
add(p("A 30-minute interview (about 25 answers) is projected by scaling the main test's measured rate."))
add(table([["Component", "Per 30-min interview", "Worst case (no TTS cache)"],
           ["STT", "$0.087", "$0.087"],
           ["TTS", "$0.104", "$0.149"],
           ["LLM", "$0.023", "$0.023"],
           ["**Total**", "**$0.214 (₹20)**", "**$0.259 (₹25)**"]],
          [3000, 3000, 3000], total_rows=(4,)))
add(table([["Interviews per month", "Expected", "Worst case"],
           ["100", "$21 (₹2,035)", "$26 (₹2,456)"],
           ["500", "$107 (₹10,177)", "$129 (₹12,279)"],
           ["1,000", "$214 (₹20,354)", "$259 (₹24,558)"]],
          [3000, 3000, 3000]))

# 5 Assumptions
add(p("5. Assumptions", style="Heading1"))
for t in ["**Linear scaling:** the main test's rate ($0.0072 per minute) holds for a full 30-minute interview. "
          "It comes from one session with one tester.",
          "**List prices:** costs use vendor list prices from the platform settings (Nov 2026). They exclude GST, "
          "free credits, volume discounts and vendor billing rounding.",
          "**Exchange rate:** ₹95 = $1.",
          "**Stack as tested:** Deepgram STT, Sarvam Bulbul v3 TTS and Groq gpt-oss-120b for the LLM.",
          "**TTS caching:** repeated audio (intro, questions already spoken) is served from cache at no cost. "
          "30% of TTS characters were cached in the main test.",
          "**Batch recording:** the candidate records each answer and it is transcribed afterwards. The tests "
          "did not use live streaming."]:
    add(p(t, num=NUMBERED, after=80))

# 6 Not included
add(p("6. Not included", style="Heading1"))
add(p("The figures above are vendor usage only. These costs are not yet measured and will add to the total:"))
for t in ["Real-time media (LiveKit / WebRTC) for live voice",
          "Post-interview evaluation and scoring by the LLM (not run in these sessions)",
          "Post-call re-transcription for evaluation",
          "Recording storage, hosting and servers",
          "Candidate ID verification",
          "A change of LLM to Claude Haiku or Sonnet, as planned, which will raise the LLM cost",
          "GST and other taxes"]:
    add(p(t, num=BULLET, after=40))

# 7 Source
add(p("7. Data source and method", style="Heading1"))
for t in ["**Source:** the platform database (voice and LLM call logs), main test session a6f2fd39 and latest "
          "test session f958042a.",
          "**Check:** every stored cost was recalculated as units × list price. All 128 voice calls matched, "
          "and none failed.",
          "**Excluded:** vendor comparison runs are left out of interview cost.",
          "**Open item:** match these figures against the Deepgram, Sarvam and Groq billing dashboards for "
          "26–27 Nov 2026."]:
    add(p(t, num=BULLET, after=40))

save(body, OUT, "AI Voice Interview — Measured Pricing (POC)")
