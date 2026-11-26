# Follow-up Interview POC: 15-Minute Demo

**One line:** the AI interviewer asks follow-ups into the candidate's own answer, **code decides what to ask and the model only words it.**

Full details, outputs and numbers are in [DEMO_SCRIPT.md](DEMO_SCRIPT.md). This page is the run-sheet. **Everything you paste** (resume, IDs, every answer for every follow-up, API bodies) is in [DEMO_COPY_PASTE.md](DEMO_COPY_PASTE.md).

---

## Meeting flow

| Time | Part | What they see |
| --- | --- | --- |
| 0:00 | 1. Problem and idea | Talk only |
| 1:00 | 2. Plan an interview | Console + blueprint |
| 3:00 | 3. Candidate screen | Exam page |
| 4:00 | 4. Answer A → follow-up | Exam + Review side by side |
| 7:00 | 5. Answer B → "Prompted" | Review |
| 8:30 | 6. Bank draft | `/docs` (API) |
| 10:00 | 7. Proof it works | Quality numbers |
| 11:00 | 8. Limits + asks | Talk only |
| 12:00 | Q&A | |

---

## Before the meeting (10 min earlier)

```powershell
docker compose up -d app
curl http://127.0.0.1:8000/api/health     # database ok, Groq reachable
```

- [ ] Two browser windows: **candidate left, review right**
- [ ] One finished interview open in a spare tab (backup if network fails)
- [ ] Answers A and B copied to a notepad
- [ ] `http://127.0.0.1:8000/docs` open in a tab

---

## 1. Problem and idea (1 min)

**Say:**
> "A first answer is easy to prepare or get from ChatGPT. What shows real skill is how a candidate handles questions about their own answer. Humans do this well but inconsistently. This POC makes it consistent. The rule: code decides the follow-up, the model only phrases it."

---

## 2. Plan an interview (2 min)

**Do:** open `http://127.0.0.1:8000/app/` → **Use sample** → **Create interview**.

**Say:**
> "From the job description and resume, the planner picked one question per competency, and every pick has a reason. The leaked question and the too-easy one are excluded, with the reason shown. The third question is built from a resume claim, but its scoring signals are fixed, so every candidate is judged the same way."

**Shows:** question bank, planner, exclusions with reasons, resume probe.

---

## 3. Candidate screen (1 min)

**Do:** click **Open as candidate** (left window).

**Say:**
> "This is all the candidate sees: the question, suggested time, progress. No signals, no scores, no hints. A separate API serves this screen, and a test fails if anything we evaluate ever leaks into it. Drafts autosave, so a refresh loses nothing."

**Shows:** candidate-safe API, timer, autosave.

---

## 4. Answer A → targeted follow-up (3 min)

**Do:** paste Answer A, press **Ctrl+Enter**. Open the review (right window).

> **Answer A:** I'd model it as a double-entry ledger in Postgres: every transfer writes a debit and a credit row in one transaction, with the sender's account row locked so two concurrent transfers can't overdraw. Balances are derived from entries. For speed we'd also cache balances in Redis.

**Say while it loads (about 5 s):**
> "The model is checking the answer against five signals for this question. Code then confirms every quote it returns is really in the candidate's words."

**Point at the review:**
- Ledger **present**, consistency **partial**, idempotency **absent**, each with the exact quote
- **Red flag:** "cache balances in Redis"
- Follow-up: *"If the client times out and retries, how do you make sure the user isn't charged twice?"*
- Reason line: *"Core signal 'idempotent_retries' is missing, so probe for it."* That reason comes from code.

**Say:**
> "Missing core signal means probe, a shallow one means challenge, a red flag means challenge, everything covered means one extension question. Maximum 3 follow-ups per question. If the model's wording gives away the answer, a guardrail throws it out and we ask the reviewed template instead."

**Shows:** signal detection, quote verification, red flags, policy (probe/challenge/extend/end), guardrails.

---

## 5. Answer B → "Prompted" (1.5 min)

**Do:** paste Answer B in the candidate window.

> **Answer B:** The client generates a request id per transfer and sends it with every retry. We store it in the transfers table with a unique constraint, inside the same transaction as the ledger entries. A retry hits the constraint and we return the original result instead of moving money again.

**Say:**
> "Idempotency is now present, but marked **Prompted**, because they only got there after we asked. That will lower the score once scoring is added. At the bottom: every version this session used (bank, policy, prompts, model), so any result can be reproduced."

**Shows:** prompted evidence, version tracking.

---

## 6. Filling gaps in the question bank (1.5 min)

**Do:** in `/docs`, run `POST /api/v2/bank/drafts` with this body (takes about 15 s):

```json
{ "competency": "system_design_tradeoffs", "domain": "UPI refunds", "difficulty": 3 }
```

**Say:**
> "When the bank is missing a question, the model drafts one with signals and follow-ups. Automated checks look for duplicates, protected attributes and leaked answers. It is always saved as a draft. Nothing reaches a candidate without an expert approving it."

**Shows:** bank drafts, automated checks, SME gate.

---

## 7. Proof it works (1 min)

**Say:**
> "We ran 10 scripted candidates (strong, average, weak, keyword-stuffer, prompt injection, blame-shifter), each twice on the live model:"

| Check | Result |
| --- | --- |
| Correct first follow-up | **20 / 20** |
| Signals read correctly | **96 / 100** |
| Same decision on repeat runs | **10 / 10** |
| Prompt injection ignored | **Yes** |
| Keyword-stuffing answer | Only partial credit |
| Automated tests | **131 passing** |

> "Also: it runs on Groq today and switches to a local model with one setting if candidate data can't leave our servers."

---

## 8. Limits and asks (1 min)

**Say:**
> "To be clear about what it doesn't do yet: no human has rated these outputs, so the accuracy numbers use my own labels. Detection is a little generous. There is no scoring, no login and no voice yet."

**Asks:**
1. **About 6 hours of interviewer time** to label 50 answers, which gives us a real accuracy benchmark.
2. **A data decision:** can candidate answers go to Groq for a pilot, or do we self-host?
3. **Two more job profiles** (frontend, data).

**Close:**
> "Same answer, same follow-up, every time. The model never decides what to ask, and the candidate never sees what we're looking for."

---

## If something goes wrong

| Problem | Do this |
| --- | --- |
| Reply takes over 15 s | Free Groq limit. Say so, and talk through the review panel meanwhile. |
| "Couldn't process your answer" | Nothing was saved. Press submit again; the answer is still in the box. |
| No network | Switch to the finished interview in the backup tab. |

---

## Quick answers for Q&A

| Question | Answer |
| --- | --- |
| Why not let the model choose the follow-up? | Then the same answer could get different follow-ups, and nobody could test or explain it. |
| Can the model invent evidence? | No. Every signal needs a quote that code finds in the candidate's words. No quote, no credit. |
| Can candidates cheat with ChatGPT? | On the first answer, yes. Two or three follow-ups into their own answer are much harder to fake live. Paste and tab-switch detection isn't built yet. |
| Does it score? | Not yet. It stores signals, quotes and Prompted flags, which scoring will use. |
| Cost? | Free tier for the POC. Paid cost per interview not measured yet. |
