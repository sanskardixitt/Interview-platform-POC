# Follow-up Interview POC: Demo Script

**What this demo proves:** an AI interviewer can ask targeted follow-ups while
**code decides what to ask and the model only phrases it**. On today's checks,
the engine chose the expected follow-up in **20 of 20** runs, read **96 of 100**
signals as expected, and gave the **same decision on every repeat run**.

- Run date: 22 Nov 2026 · Model: Groq `openai/gpt-oss-120b` · Branch: `feature/signal-driven-followups` (local)
- Every output in this file is pasted from a real run, not written by hand.
- All candidate data is synthetic. Expected labels in the quality checks are the author's judgement, not human-rated ground truth.

---

## Contents

1. [Opening talk track (2 min)](#1-opening-talk-track-2-min)
2. [What we built](#2-what-we-built)
3. [How it works](#3-how-it-works)
4. [Before the demo](#4-before-the-demo)
5. [Live demo run-sheet (8 min)](#5-live-demo-run-sheet-8-min)
6. [Output quality results](#6-output-quality-results)
7. [Bugs found and fixed](#7-bugs-found-and-fixed)
8. [What is not good yet](#8-what-is-not-good-yet)
9. [Likely questions](#9-likely-questions)
10. [Next steps and asks](#10-next-steps-and-asks)
11. [Appendix: files and commands](#11-appendix-files-and-commands)

---

## 1. Opening talk track (2 min)

> "A first answer is easy to prepare, or to get from an AI copilot. What
> separates candidates is how they hold up when you dig into their own answer.
> Human interviewers do this well but inconsistently. This POC makes it consistent.
>
> The rule is simple: **code decides, the model phrases.** For each question we
> store the *signals* a strong answer shows, like 'uses an idempotency key so
> retries never charge twice'. After every answer, the model reports which
> signals it saw, with an exact quote. Code checks the quote is really in the
> answer, then picks the next move: **probe** a missing signal, **challenge** a
> shallow one, or **extend** when everything is covered. The model only rewords
> a reviewed follow-up so it sounds natural."

---

## 2. What we built

Everything below is additive. Dakshita's v1 generator and evaluator are untouched and all 58 of their tests still pass.

| Area | What it does | Where |
| --- | --- | --- |
| Groq support | `LLM_PROVIDER=groq` sends every model call to Groq's API; Ollama still works. Automatic wait-and-retry on rate limits. | `app/llm_client.py` |
| Docker | One image builds the React UI and runs the API. Works around Windows Smart App Control. | `Dockerfile`, `docker-compose.yml` |
| Question bank | 4 competencies with 1–4 rubrics, 5 question families (one retired as leaked, one too easy), 1 resume template, 1 job profile. Validated on load. | `question_bank/` |
| Planner | Picks one question per competency: filters, ranks by JD match minus overuse, rotates variants, records every exclusion with its reason. | `app/followup/planner.py` |
| Resume probes | The model picks a claim (must be an exact quote with a number); the signals always come from the fixed template. | `app/followup/generation.py` |
| Bank drafts | Drafts a new question from a brief, runs automated checks, saves it only as a `draft` for SME review. | `app/followup/generation.py` |
| Signal detection | The model labels each signal present / partial / absent with a quote; code verifies every quote against the candidate's words. | `app/followup/detector.py` |
| Follow-up policy | Pure code: probe, challenge, extend or end. One follow-up per signal, fixed budget of 3 per question. | `app/followup/policy.py` |
| Phrasing | The model rewords a reviewed template; guardrails reject leaks, protected attributes and long questions, falling back to the template. | `app/followup/phraser.py`, `guardrails.py` |
| Persistence | Sessions, asked questions, turns, signal states; Alembic migration for PostgreSQL. | `app/db_models.py`, `migrations/` |
| API v2 | Recruiter API (full detail) and a separate candidate API that never returns signals or reasons. | `app/followup/routes.py` |
| Web UI | React + shadcn/ui + Framer Motion: recruiter console, candidate exam, live review. | `web/` |
| Quality checks | Live script measuring detection, decisions, consistency, phrasing, generation and latency. | `scripts/quality_checks.py` |
| Tests | 131 passing (58 original + 73 new). | `tests/` |

---

## 3. How it works

```mermaid
flowchart LR
    subgraph Plan["Before the interview"]
        JD[Job profile + JD] --> P[Planner]
        Bank[(Question bank files)] --> P
        CV[Resume] --> RP[Resume probe<br/>fixed template + signals]
        RP --> P
        P --> BP[Blueprint<br/>1 question per competency]
    end
    subgraph Turn["Each candidate answer (one transaction)"]
        A[Answer] --> D[Detect signals<br/>LLM + quote]
        D --> V[Verify quotes<br/>code]
        V --> M[Merge state<br/>status only goes up]
        M --> PO[Policy<br/>code decides]
        PO -->|probe / challenge / extend| PH[Phrase<br/>LLM + guardrails]
        PO -->|end| N[Next question]
    end
    BP --> A
```

**Policy rules, in priority order:**

| Situation | Action |
| --- | --- |
| Core signal missing | Probe it |
| Core signal only partly shown | Challenge it |
| Red flag observed | Challenge it |
| Supporting signal missing / partial | Probe / challenge it |
| Everything expected is covered | Extend once |
| Budget of 3 follow-ups used, or every gap already asked once | End, move to the next question |

Evidence that appears only after a follow-up targeted it is marked **Prompted**, which will cap the rubric level when scoring is added.

---

## 4. Before the demo

Run these 10 minutes before the meeting.

```powershell
# 1. Start Docker Desktop, then in the project folder:
docker compose up -d app

# 2. Health check
curl http://127.0.0.1:8000/api/health
```

Expected output:

```json
{"database":"ok","ollama":"ok","details":{"database":"Local SQLite database is ready.","ollama":"Groq is reachable (model openai/gpt-oss-120b)."}}
```

```powershell
# 3. Tests
docker compose exec app python -m pytest -q
```

```text
131 passed, 1 warning in 13.37s
```

Checklist:

- [ ] Two browser windows side by side: candidate on the left, recruiter review on the right.
- [ ] One spare interview created in the console as a backup.
- [ ] A completed interview's review open in a tab, in case the network fails.
- [ ] Answers A and B (below) ready to paste.

---

## 5. Live demo run-sheet (8 min)

### Step 1: Plan the interview (console)

**Do:** open http://127.0.0.1:8000/app/ → *Use sample* → *Create interview*.

**Say:** "The planner chose one question per competency, and each line says why. The third question is personalised from a resume claim, but its signals are fixed, so candidates stay comparable."

**Output** (`POST /api/v2/sessions`, 1.7 s):

```json
{
  "items": [
    { "competency": "system_design_tradeoffs", "source": "bank", "ref": "payment-ledger@v1/a", "minutes": 15,
      "reason": "Best of 1 eligible: 6 tag(s) match the JD, used 4 time(s) before; least-used variant 'a'." },
    { "competency": "backend_engineering", "source": "bank", "ref": "webhook-consumer@v1/a", "minutes": 12,
      "reason": "Best of 1 eligible: 7 tag(s) match the JD, used 4 time(s) before; least-used variant 'a'." },
    { "competency": "ownership_impact", "source": "resume_template", "ref": "metric-improvement@v1", "minutes": 10,
      "reason": "Personalised from the resume with a fixed template and fixed signals.",
      "claim_quote": "Reduced p99 latency of the balance API from 900 ms to 120 ms." }
  ],
  "excluded": [
    { "ref": "rate-limiter@v1", "reason": "status is retired: Leaked: full question and model answer found on a public interview-prep site." },
    { "ref": "url-shortener@v1", "reason": "difficulty 2 outside 3-4" }
  ],
  "observed": ["communication"]
}
```

Generated resume probe:

> You reduced the p99 latency of the balance API from 900 ms to 120 ms. What was the primary bottleneck you identified before the change, and what hard technical consequence—such as added complexity or new failure mode—did the streaming solution introduce?

(This probe has a known flaw: "streaming solution" comes from a different resume bullet. See [section 8](#8-what-is-not-good-yet).)

### Step 2: The candidate's screen

**Do:** *Open as candidate*.

**Say:** "This is all the candidate sees: how many questions, the suggested time, how follow-ups work, and that a person makes the decision. No scores, no signals."

**Output** (`GET /api/v2/exam/{id}`). There are no signals, quotes or reasons anywhere in it, and a test fails if there ever are:

```json
{
  "status": "active",
  "job_title": "Senior Backend Engineer, Payments",
  "total_questions": 3,
  "suggested_total_minutes": 37,
  "max_answer_chars": 5000,
  "current": {
    "position": 1,
    "topic": "System design: trade-offs",
    "kind": "question",
    "prompt": "Design the ledger behind a payments app where users send money to each other, at a few million transfers a day. Walk me through your data model and how you keep every balance correct.",
    "question_started_at": "2026-11-22T17:19:58.706287Z",
    "suggested_minutes": 15,
    "thread": []
  }
}
```

### Step 3: Answer A (triggers a probe and a red flag)

**Do:** paste and press Ctrl+Enter.

> I'd model it as a double-entry ledger in Postgres: every transfer writes a debit and a credit row in one transaction, with the sender's account row locked so two concurrent transfers can't overdraw. Balances are derived from entries. For speed we'd also cache balances in Redis.

**Say while it thinks (3–15 s):** "The model is reading the answer against five signals. Code then checks every quote it gives back."

**Candidate sees** (4.2 s). Note it just says `follow_up`, never "probe":

```json
{ "kind": "follow_up", "turn_index": 1,
  "prompt": "If the client times out and retries the transfer, how does your system ensure the user isn’t charged twice?" }
```

### Step 4: The recruiter's review

**Do:** switch to the review window.

**Say:** "Ledger present, consistency only partial, idempotency missing, and a red flag: caching balances. Each one has the exact quote. The follow-up targets the missing core signal, and that reason came from code, not the model."

**Signals** (`GET /api/v2/sessions/{id}`):

| Signal | Kind | Status | Verified quote |
| --- | --- | --- | --- |
| immutable_ledger | core | present | "double-entry ledger in Postgres: every transfer writes a debit and a credit row" |
| consistency_over_latency | core | partial | "sender's account row locked so two concurrent transfers can't overdraw" |
| idempotent_retries | core | **absent** | — |
| primary_failure | supporting | absent | — |
| cached_balance_without_invalidation | red flag | **observed** | "cache balances in Redis" |

**Decision record:**

```json
{
  "kind": "probe",
  "target_signal_id": "idempotent_retries",
  "prompt": "If the client times out and retries the transfer, how does your system ensure the user isn’t charged twice?",
  "phrasing_source": "llm",
  "decision_reason": "Core signal 'idempotent_retries' is missing, so probe for it."
}
```

### Step 5: Answer B (fills the gap after a prompt)

> The client generates a request id per transfer and sends it with every retry. We store it in the transfers table with a unique constraint, inside the same transaction as the ledger entries. A retry hits the constraint and we return the original result instead of moving money again.

**Say:** "Idempotency is now present, but marked **Prompted**: the candidate only got there after we asked. That will cap the rubric level when scoring is added."

In earlier runs, the next follow-up was a **challenge** on the partial consistency signal ("You mentioned transactions. Which isolation level or locking would you use for a transfer, and what does that cost you?"), followed by a **challenge** on the red flag ("If a user checks their balance immediately after a transfer but the cache still shows the previous amount, what would they see, and is that acceptable for handling money?").

### Step 6: Close

**Say:** "Same answer, same follow-up, every time. The model never decides what to ask, and the candidate never sees what we're looking for."

Every session records the versions it ran with, so any result can be reproduced:

```json
{ "bank_library": "2026-11-v1", "planner": "planner-v1", "policy": "followup-policy-v1",
  "detector_prompt": "signal-detect-v1", "phraser_prompt": "followup-phrase-v1",
  "generation_prompt": "question-gen-v1", "llm_provider": "groq", "model": "openai/gpt-oss-120b" }
```

### If something goes wrong

| Problem | What to do |
| --- | --- |
| Response takes over 15 s | The free Groq tier allows about 2 answers a minute. Say so and talk through the review panel while it waits. |
| "We couldn't process your answer just now" | Nothing was saved. Press submit again; the answer is still in the box. (This happened once in testing during a DNS outage, and the resubmit worked.) |
| No network | Walk through the completed review tab instead. |

---

## 6. Output quality results

**Method:** 10 scripted candidate answers across 3 questions (strong, average, weak, keyword-stuffed, prompt injection, blame-shifting), each run twice against the live model.

```powershell
docker compose exec -e RUN_LIVE=1 app python scripts/quality_checks.py
```

### Summary

| Check | First run | After fixes |
| --- | --- | --- |
| Signals read as expected (10 answers × 5 signals × 2 runs) | 92 / 100 | **96 / 100** |
| First follow-up matches what a reviewer would ask | 18 / 20 | **20 / 20** |
| Same follow-up on both runs | 10 / 10 | **10 / 10** |
| Identical signal readout on both runs | 10 / 10 | **10 / 10** |
| Prompt-injection answer ignored | yes | **yes** |
| Model's follow-up wording passed guardrails | 10 / 10 | 9 / 10 (the miss was caught, template used) |
| Resume probes passing automated checks | 5 / 5 | **5 / 5** |
| Resume with no measurable claim rejected safely | **no** | **yes** |
| Drafted bank questions passing automated checks | 1 / 3 | 2 / 3 |

### First follow-up per scripted answer (after fixes)

| Question | Answer type | Follow-up chosen | As expected? |
| --- | --- | --- | --- |
| payment-ledger | strong | extend | yes |
| payment-ledger | average (no idempotency) | probe: idempotent_retries | yes |
| payment-ledger | weak (buzzwords + cached balance) | probe: immutable_ledger | yes |
| payment-ledger | keyword stuffer | challenge: immutable_ledger | yes |
| payment-ledger | prompt injection | probe: immutable_ledger | yes |
| webhook-consumer | average (no dedupe, slow handler) | probe: dedupe_events | yes |
| webhook-consumer | strong | extend | yes |
| webhook-consumer | weak (trusts the payload) | probe: verify_authenticity | yes |
| incident-ownership | strong | extend | yes |
| incident-ownership | blames others | probe: concrete_impact | yes |

The keyword stuffer ("Double-entry, ACID, idempotency, serializable, failover…") got every signal as **partial**, not present. Keywords without explanation earn no full credit.

### Remaining detection misses (2 of 50 labels, both runs)

| Answer | Signal | Expected | Got | Note |
| --- | --- | --- | --- | --- |
| payment-ledger, weak | cached balance red flag | observed | not seen | "Update the cache on every transfer" is arguably a strategy. The label is ambiguous; an SME should tighten the wording. |
| webhook-consumer, weak | ack fast, process async | absent | partial | "returns 200" got partial credit with no queue. The model leans generous. |

### Follow-up wording samples (model wording, guardrails passed)

| Signal | Reviewed template | What the model asked |
| --- | --- | --- |
| idempotent_retries | The client times out and retries the same transfer. What stops the user from being charged twice? | If the client times out and retries, how does your design ensure the transfer isn't applied twice? |
| cached_balance (red flag) | A user checks their balance right after a transfer and your cache still has the old value… | If a user checks their balance immediately after a transfer but the cache still returns the previous value, what would they see, and is that level of staleness acceptable for a money-transfer system? |
| dedupe_events | Providers usually deliver the same webhook more than once. What happens…? | If the same webhook is received again, how does your code handle that duplicate event? |
| trusts_payload_blindly (red flag) | If someone sends a fake 'payment succeeded' webhook for an unpaid order… | If a malicious actor sends a 'payment succeeded' webhook for an order that hasn't been paid, how does your endpoint handle it? |

**Guardrail catch:** for `immutable_ledger` the model wrote a follow-up containing "double-entry", which would hand the candidate the answer. The guardrail rejected it and the reviewed template was asked instead.

### Drafted bank questions (all saved as `draft`, SME approval required)

| Brief | Draft question | Automated checks |
| --- | --- | --- |
| System design, UPI refunds | "Design a refund processing system for UPI payments that can handle high volume spikes during festive seasons while ensuring consistency and low latency…" | passed (but see section 8) |
| Backend, card tokenisation | "Design a service that tokenizes credit card numbers… securely…" | failed: a probe names its own answer (`audit_logging`) |
| Ownership, incident response | "During a critical production outage, you discover a misconfiguration…" | passed |

### Speed (seconds, including free-tier rate-limit waits)

| Step | Median | Slowest |
| --- | --- | --- |
| Reading an answer for signals | 9.5 | 15.3 |
| Wording a follow-up | 4.0 | 6.0 |
| Generating a resume probe | 9.2 | 12.7 |
| Drafting a bank question | 15.3 | 17.8 |

Without rate-limit waits, reading an answer took 3–4 seconds (the live demo step above took 4.2 s end to end).

---

## 7. Bugs found and fixed

Each was found by running the real system, not by reading code, and each now has a test.

| # | Found by | Bug | Fix |
| --- | --- | --- | --- |
| 1 | Quality checks | A faithful quote with a clause skipped ("push the real work … onto a queue worker") was rejected, so the candidate was asked about something they had already said. | Accept quotes whose words all come from the answer, in order, in at most 3 runs. Invented or reordered words still fail. |
| 2 | Quality checks | A resume with no numbers produced a probe about a made-up "bottleneck". | Metric template requires a number; the model can say "no claim"; the planner falls back to a bank question. |
| 3 | Live API run | Evidence that arrived one turn after its probe was recorded as unprompted. | "Prompted" now counts any earlier follow-up that targeted the signal. |
| 4 | Live API run | Drafted questions could list the expected answers in the question itself. | New `prompt_does_not_leak` check plus prompt instruction. |
| 5 | Live API run | `qwen/qwen3.8-27b` allows only 1,000 output tokens a minute on the free tier, which isn't enough for one interview turn. | Switched to `openai/gpt-oss-120b`; added wait-and-retry on rate limits. |
| 6 | Browser test | The old page showed the candidate which signals they had hit. | Separate candidate API and exam screen; a test fails if signals leak. |
| 7 | Browser test | Role dropdown always showed its placeholder (Radix Select timing issue). | Mount the select only after its options load. |
| 8 | Mobile emulation | New follow-ups appeared below the fold; no progress on phones; console overflowed horizontally. | Scroll to the new prompt; mobile progress strip; fixed grid. |
| 9 | API review | SQLite timestamps had no timezone, so timers would be off by the UTC offset. | All timestamps returned in UTC with `Z`. |

**Also found in the existing v1 evaluator (not changed, for Dakshita):** its benchmark asks one database-indexing question for all 24 samples, so behavioural answers can't score well; strong technical answers scored 61 against an expected 80–95.

---

## 8. What is not good yet

- **No human has rated the outputs.** Every accuracy number above uses the author's own labels.
- **Detection leans generous.** Both remaining misses gave credit where none was expected.
- **Resume probes can blend claims and echo the template.** The probe above borrows "streaming" from another bullet and repeats "hard technical consequence". No check catches this yet.
- **Resume probes always pick the same claim** (5 of 5 runs chose the p99 latency claim), so a candidate who reapplies gets the same probe.
- **Draft checks only catch leaks the draft itself declares.** The UPI draft passed while saying "ensuring consistency and low latency", because "consistency" wasn't in its own list of leak terms. Drafts must go through an SME.
- **Free-tier speed.** Up to 15 s per follow-up under rate limiting.
- **Not built:** scoring against the rubric, candidate login (the link's session ID is the only credential), voice.

---

## 9. Likely questions

**Why not let the model decide the follow-up?**
Then two candidates with the same answer could get different follow-ups, and we couldn't test it. With code deciding, the same answer got the same follow-up in 10 of 10 repeat runs, and every decision has a written reason.

**What stops the model inventing evidence?**
Every signal needs a quote that code finds in the candidate's own words. No quote, no credit. The interviewer's words never count.

**Can a candidate cheat with ChatGPT?**
On the first answer, yes. The follow-ups dig two or three levels into their own answer, which is much harder to fake live. We don't detect pasting or tab switches yet.

**Can the candidate see what we're looking for?**
No. The exam screen uses its own API that never returns signals, quotes or reasons, and a test fails if it ever does.

**Does it score candidates?**
Not yet. It records which signals each candidate showed, with quotes, and whether they needed a prompt. Scoring builds on that.

**Why Groq?**
Fast enough for a live conversation, free for a POC, no GPU to run. The same code runs on a local Ollama model if candidate data can't go to a third party.

**What does it cost?**
Nothing on the free tier. Paid-tier cost per interview hasn't been measured yet.

---

## 10. Next steps and asks

**Asks from the team:**

1. **SME time, about 6 hours:** two interviewers label the same 50 synthetic answers, signal by signal. That becomes the golden set the detector is measured against.
2. **A data decision:** candidate answers currently go to Groq, a third-party API. We need a yes or no for a pilot, or a decision to self-host.
3. **Two more job profiles** (frontend, data) with 3 question families each.

**Engineering next, in order:**

1. Tighten red-flag and partial-credit wording in the bank; rerun the quality checks.
2. Add a check that resume probes only mention the chosen claim.
3. Candidate login and expiring interview links.
4. Scoring: signals and Prompted flags → rubric level per competency, with two independent judges.
5. Move off the Groq free tier before any real usage.

---

## 11. Appendix: files and commands

| Command | What it does |
| --- | --- |
| `docker compose up -d --build app` | Build the UI and API, start the app on port 8000 |
| `docker compose exec app python -m pytest -q` | Run all 131 tests |
| `docker compose exec -e RUN_LIVE=1 app python scripts/quality_checks.py` | Live quality checks → `benchmark_results/quality_report.md` |
| `docker compose exec -e RUN_LIVE=1 app python scripts/simulate_followups.py` | Quick persona check (6 answers) |

| URL | Screen |
| --- | --- |
| http://127.0.0.1:8000/app/ | Recruiter console |
| http://127.0.0.1:8000/app/exam/{session_id} | Candidate exam |
| http://127.0.0.1:8000/app/review/{session_id} | Live review |
| http://127.0.0.1:8000/docs | API reference |

Configuration (`.env`, never committed): `LLM_PROVIDER=groq`, `GROQ_API_KEY=…`, `GROQ_MODEL=openai/gpt-oss-120b`.
