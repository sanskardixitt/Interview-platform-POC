# 09 — AI Interview Platform: diagrams 🎨

> [`../ai-interview-platform-blueprint.md`](../ai-interview-platform-blueprint.md) ke **10 visual maps**. Sab `.excalidraw` files hain — **editable**, read-only image nahi.

---

## Kaise kholein

| Tarika | Kaise |
|---|---|
| **Browser** | [excalidraw.com](https://excalidraw.com) → `Menu → Open` → file drag-drop |
| **VS Code** | extension `pomdtr.excalidraw-editor` → file pe click |
| **Obsidian** | Excalidraw plugin |

> **Naya kya hai (08-diagrams se):** box ke labels box se **bound** hain — box hilaoge to label saath chalega. Notes aur arrows pehle jaise free elements hain.

---

## Diagrams — kaunsa kab padho

| # | File | Kya dikhata hai | Padho iske saath |
|---|---|---|---|
| 01 | [01-system-architecture.excalidraw](01-system-architecture.excalidraw) | 6 layers: clients → edge → core services → real-time + async agent planes → data → external, plus observability/security/evals bars | §4 |
| 02 | [02-interview-lifecycle.excalidraw](02-interview-lifecycle.excalidraw) | 5 swimlanes, 13 steps — job create se human decision tak; kahan agent, kahan plain code | §4.2 |
| 03 | [03-interviewer-agent-brain.excalidraw](03-interviewer-agent-brain.excalidraw) | Phases, turn loop (ask → listen → assess → decide → probe/clarify/challenge/move on), persona, tools, guardrails, cache-friendly context order | M5, §6 |
| 04 | [04-realtime-voice-pipeline.excalidraw](04-realtime-voice-pipeline.excalidraw) | LiveKit → VAD → STT → turn detector → LLM → TTS, barge-in, ~1 s latency budget, cascaded vs speech-to-speech | M6 |
| 05 | [05-integrity-fraud-detection.excalidraw](05-integrity-fraud-detection.excalidraw) | Threat model, 5 signal layers, risk engine → evidence → human review, legal no-go list | M10, M11 |
| 06 | [06-evaluation-pipeline.excalidraw](06-evaluation-pipeline.excalidraw) | Evidence-linked judging, BARS rubric example, calibration loop, bias monitoring | M12 |
| 07 | [07-tech-stack-map.excalidraw](07-tech-stack-map.excalidraw) | 24 layers × (PoC pick · scale pick · open-source · khud banao?) | §7 |
| 08 | [08-competitor-landscape.excalidraw](08-competitor-landscape.excalidraw) | Depth × autonomy quadrant, integrity vendors, cheating tools, white space | §2 |
| 09 | [09-poc-roadmap.excalidraw](09-poc-roadmap.excalidraw) | 10-week Gantt, 4 milestones, success criteria, team, out-of-scope | §12 |
| 10 | [10-unit-economics.excalidraw](10-unit-economics.excalidraw) | Lean / recommended / premium cost per 30-min interview, market price ladder, pricing recommendation | §9 |
| 11 | [11-question-bank-design.excalidraw](11-question-bank-design.excalidraw) | *(English · clean style)* Measurement flow, data model (taxonomy · question family/version/signals · runtime), 6 design principles, lifecycle, PoC scope + pitfalls | M3, §8 |
| 12 | [12-speech-layer-integration.excalidraw](12-speech-layer-integration.excalidraw) | *(English · clean style)* STT + TTS integration map: hot path inside the agent worker, provider router + vendors, `speech.*` event bus, Integrity / Evaluation / Replay / Cost / Observability consumers, 4 placement options, failure fallbacks, POC → target | M6, M10, M14 |

---

## Har diagram se ek line ka takeaway

1. **Architecture:** hot path (real-time) aur cold path (async) alag — yahi poore system ki reedh ki haddi hai.
2. **Lifecycle:** 13 mein se sirf 6 steps mein LLM hai. Final decision hamesha insaan ka.
3. **Interviewer brain:** LLM propose karta hai, code decide karta hai.
4. **Voice pipeline:** interview support bot nahi hai — candidate sochta hai, isliye patience tune karo.
5. **Integrity:** ek signal = kuch nahi. Pattern + evidence + human. Detection se zyada design se jeeto.
6. **Evaluation:** quote nahi, toh score nahi.
7. **Tech stack:** commodity BUY, differentiators BUILD.
8. **Landscape:** screeners crowded hain; deep technical AI interviewer abhi khaali hai.
9. **Roadmap:** pehle text mode end-to-end, phir voice. Pilot ke bina PoC adhoora hai.
10. **Economics:** ~$2 vendor cost vs $11–15 technical interview price — margin TTS aur IDV mein leak hota hai.
11. **Question bank:** question bank ek measurement instrument hai — competency, evidence (signals + rubric) aur task (question) alag rakho; `question_signals` inko jodta hai.

---

## Regenerate / customize

Files [`_generator.py`](_generator.py) se banti hain:

```bash
cd 09-ai-interview-platform/diagrams
python _generator.py        # saari 12 files dobara likh degi + overflow warnings print karegi
python -c "import _generator as g; g.d12()"   # sirf ek diagram (baaki manual edits safe)
```

Kuch badalna hai? `_generator.py` mein us diagram ka function (`d01`…`d10`) edit karo aur dobara chalao.
Agar tumne file ko Excalidraw mein manually edit kiya hai, to **generator mat chalao** — wo overwrite kar dega.
