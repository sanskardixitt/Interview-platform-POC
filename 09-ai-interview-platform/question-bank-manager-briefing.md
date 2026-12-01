# Question Bank Design: Manager Briefing Script

> **Audience:** engineering / product manager
> **Duration:** ~20–25 minutes, plus discussion
> **Use with:** [`diagrams/11-question-bank-design.excalidraw`](diagrams/11-question-bank-design.excalidraw)
> **Format:** every part has a **Say** section to speak and **Key points** to keep on screen or in your notes. Parts marked *(optional)* can be skipped if time is short.

**Running example used throughout**
- **Job:** Senior Backend Engineer at a fintech (payments) company
- **Candidate:** Aman. Resume claim: *"Migrated payment reconciliation from batch to streaming (Kafka), cutting settlement delay from 24 hours to 15 minutes."*
- **Interview:** 45 minutes, voice + scratchpad + code

---

## Agenda (say this first, 20 sec)

> "I'll cover this in six parts: why the question bank matters, how it works, how we create and pick questions, how scoring works, how we keep it fair and leak-resistant, and finally the decisions, risks, PoC plan and what I need from you."

1. Why it matters
2. How it works: competency, rubric, signals, questions
3. Question generation and selection
4. The interview and scoring
5. Fairness, equal difficulty and leak control
6. Decisions, risks, PoC plan and asks

---

# Part 1: Why this matters

## 1.1 The problem (1 min)

**Say:**
> "The question bank sounds like a content problem, but it decides whether our product can be trusted. If our scores aren't consistent, hiring managers won't trust the report. If they aren't fair, we carry legal risk. If questions leak, cheating becomes easy. And if every candidate gets the same generic questions, we're no different from existing tools.
>
> So the question bank has to do five things at once: measure fairly, produce defensible evidence, resist leaks, personalise to each candidate, and get better over time."

**Key points:**
- The question bank decides whether customers trust the report
- Five requirements: **fair · defensible · leak-resistant · personalised · self-improving**
- Personalised, resume-based questioning is our differentiator. No competitor publicly documents it.

## 1.2 The core idea in one line (30 sec)

**Say:**
> "The design rests on one idea: a question bank is not a list of questions, it's a **measurement system**. We're measuring a candidate's ability, which is invisible. We can only observe what they say, write and draw. Every design choice that follows comes from that."

**Key points:**
- Question bank = measurement system
- We measure hidden ability through observable evidence

---

# Part 2: How it works

## 2.1 The measurement chain (1.5 min)

*[Diagram: Section 1]*

**Say:**
> "Measurement works as a chain of five links. We ask a **question**. The candidate gives an **answer**. In that answer we look for specific **signals**, which are concrete things we can point to. Those signals are compared against a **rubric**, a fixed 1-to-4 scale. The result is a **competency score**, backed by exact quotes from the interview.
>
> A doctor works the same way. The disease is hidden, so the doctor looks at symptoms, runs tests, orders follow-up tests based on the results, and diagnoses using standard guidelines. For us, the competency is the disease, signals are the symptoms, the question is the test, follow-ups are the next tests, and the rubric is the guideline."

**Key points:**
- Question → Answer → Signals → Rubric → Competency score
- **No quote, no score.** Every score is traceable to evidence.

## 2.2 Competency: *what* we measure (1.5 min)

**Say:**
> "A competency is an ability the job needs, one level above a skill. 'Knows Kafka' is a skill. It's a yes or no, and it doesn't tell us much. 'Can make the right trade-offs in system design' is a competency, and we can measure it on a scale with evidence.
>
> For Aman's role there are four competencies. Each has a weight, and two of them are **must-haves**. A must-have works as a gate: if a candidate is weak on one, the recommendation is no, however good the total is.
>
> Competencies live in a **global library**. 'System design trade-offs' means the same thing for a fintech job and an e-commerce job. Only the weight changes per job. That lets us compare candidates across roles and reuse everything we build."

| Competency | Weight | Must-have | Tested through |
|---|---|---|---|
| System design: trade-offs | 35% | Yes | Scratchpad design question |
| Backend coding | 30% | Yes | Code editor problem |
| Ownership / impact | 20% | No | Resume claim probe |
| Communication | 15% | No | Observed throughout |

**Key points:**
- Competency = ability; skill = a single piece of knowledge
- 4–5 competencies per job, each with a weight and a must-have flag
- Global library; weights are set per job
- The recruiter approves the competency list for every job

## 2.3 Rubric: *how* we measure (2 min)

**Say:**
> "The rubric is the ruler for a competency. We use **BARS**, a behaviourally anchored rating scale. Every level describes what the candidate actually **did**, not vague words like 'good' or 'average'. That's what makes scoring consistent and defensible.
>
> Take two answers to the same question. Candidate X says: 'I'll use a double-entry ledger in Postgres. Caching balances is risky because stale money data is dangerous, so balances always come from the database. If the primary fails, writes stop, so I'll add a synchronous replica and accept a bit more latency.' That's **level 4**: options compared, a choice driven by a constraint, and a failure mode raised without prompting.
>
> Candidate Y says: 'Microservices, Kafka, Redis, Kubernetes. It'll scale.' That's **level 1 to 2**: buzzwords with no reasoning.
>
> The most important design decision here is that **the rubric belongs to the competency, not to the question.** If every question came with its own ruler, we could never compare two candidates. Everyone is measured on the same ruler, even when they get different questions."

| Level | Anchor: System design trade-offs |
|---|---|
| 4 · Strong | Compares 2+ options · chooses based on constraints · raises failure modes unprompted |
| 3 · Solid | Correct design · explains trade-offs when asked · 1–2 gaps |
| 2 · Partial | One option only · vague trade-offs · partly recovers on follow-up |
| 1 · Weak | Buzzwords · design won't work · collapses on follow-up |

**Key points:**
- Rubric = a fixed ruler, the same for every candidate
- Levels describe observable behaviour, not opinion
- One rubric per competency, versioned. Changing it creates a new version, so old scores stay explainable.

## 2.4 Signals: the bridge (1.5 min)

**Say:**
> "The rubric says what level 4 means in general. **Signals** say what level 4 looks like **for one specific question**. For the payment ledger question, the signals are: an immutable or double-entry log, choosing consistency over latency for money, idempotency on retries, and handling the primary database going down.
>
> Some signals are **core**: without them a candidate can't reach level 3. Some are **red flags**, like caching balances with no invalidation. One question can also produce evidence for more than one competency. The ledger question gives us evidence on communication as well.
>
> Signals are the most important part of the design, because they connect a question to the competencies it measures. Without signals, the bank is just text."

**Key points:**
- Signal = a specific piece of observable evidence with a stable ID
- Each signal maps to a competency and indicates a level
- Core signals gate the higher levels; red flags lower the score
- Signals drive three things: follow-ups, scoring and the evidence in the report

## 2.5 How a question is stored (1.5 min)

*[Diagram: Section 2]*

**Say:**
> "A question is stored at four levels. The **family** is the idea, like 'design a payment ledger'. The **version** is the exact content: prompt, difficulty, level, mode, time and signals. The **variant** is the same question with a different surface, for example 'digital wallet' instead of 'payment ledger'. And the **asked question** is exactly what was said in one specific interview.
>
> Versions are **immutable**: editing creates a new version. Here's why. If Aman interviews in March and we overwrite the question in April, Aman's report would show a question they never saw. If that decision is ever challenged, we'd have no evidence. With immutable versions, every past report stays accurate and auditable.
>
> On the technical side, it all lives in one Postgres database: structured columns for anything we filter on, flexible JSON for type-specific content like coding test cases, and pgvector for semantic search. The bank will hold tens of thousands of questions, not millions, so a separate vector database would be extra infrastructure we don't need."

**Key points:**
- Family = idea · Version = exact content · Variant = new surface · Asked question = what was actually said
- Edits create new versions; history is never overwritten, so it's audit-safe
- One Postgres database (+ pgvector); no extra infrastructure

---

# Part 3: Question generation and selection

## 3.1 Where questions come from (2.5 min)

**Say:**
> "Questions come from four sources.
>
> **One, the bank.** An LLM drafts a question from a structured brief: competency, level, difficulty, time and rubric. Automated checks then run: format validation, near-duplicate detection, and a bias check. If a draft is 94% similar to an existing question, it's flagged. Finally, an SME reviews, fixes and approves it. The LLM does the heavy lifting; the SME guarantees quality.
>
> **Two, variants.** The same question with a different surface, used for rotation. If one variant leaks, we keep using the others. If the whole idea leaks, we retire the family.
>
> **Three, resume-based questions, generated live for each candidate.** This is our differentiator. The LLM doesn't write freely. It fills a **fixed template**. Aman's claim is '24 hours down to 15 minutes'. The template is 'metric improvement', and its signals are fixed: baseline, measurement method, personal role, and trade-off. The generated question is: 'You cut settlement delay from 24 hours to 15 minutes. What was the real bottleneck in the batch system, and how did you handle duplicate or out-of-order events after moving to streaming?'
>
> Every candidate gets a different question, so there's nothing to leak, but everyone is scored on the same four signals, so scores stay comparable. It also catches inflated resumes: a candidate who didn't really do the work struggles to explain the baseline and the trade-offs.
>
> **Four, gap fill.** When the bank has nothing suitable for a competency, the planner drafts a new question. A recruiter must approve it before it's used."

**Key points:**
- **Bank:** LLM draft → automated checks → SME approval
- **Variants:** rotate surfaces to limit leaks
- **Resume probes:** fixed template and signals; only the wording is personal. They're leak-proof and they verify resume claims.
- **Gap fill:** needs recruiter approval
- Generated questions are validated: they must reference a real claim, have at most 2 sub-questions, and mention no protected attributes

## 3.2 How the planner picks questions (2 min)

**Say:**
> "Before the interview, the planner picks a question for each competency in three steps.
>
> **First, hard filters.** For system design we need senior level, scratchpad mode, at most 15 minutes, and the right difficulty. The URL shortener is out because it's too easy. Chat system is out because it takes 25 minutes. Rate limiter is out because Aman saw it in an earlier round. Video feed is out because it leaked.
>
> **Second, ranking.** The remaining questions are ranked by how well they match the job description, minus a penalty for overuse. Payment ledger wins: the JD is fintech, and it has only been used five times. A caching question that has been used 40 times drops down.
>
> **Third, variant choice.** We pick the least-used variant that this company hasn't used recently.
>
> The output is an **interview blueprint**: which competencies, which questions, how much time each, and which resume claims to probe. The recruiter reviews and approves it, and then it's locked. Nothing reaches a candidate without a human seeing the plan first."

**Key points:**
- **Filter:** approved · level · mode · time · difficulty · not leaked · not already seen by this candidate
- **Rank:** relevance to the JD − overuse penalty
- **Variant:** least used, not used recently by this company
- **Blueprint:** recruiter-approved, then locked

---

# Part 4: The interview and scoring

## 4.1 Adaptive follow-ups (1.5 min)

**Say:**
> "During the interview, follow-ups aren't random. Each one is triggered by a signal. Aman describes a double-entry ledger, so the core signal is there, but says nothing about idempotency. That missing signal triggers a **probe**: 'The client retried after a timeout. Will the user be charged twice?' Aman answers well, but only after being asked. Since the core signal is in place, the interviewer then **challenges**: 'The primary database is down for two minutes. What happens to payments?' Aman says, 'Hmm, we'll retry?' That's a weak answer on the failure mode.
>
> Code decides which follow-up comes next. The LLM only phrases it naturally. That keeps every interview consistent. It's also our strongest anti-cheating tool: an AI copilot can produce a good first answer, but it struggles to hold up through three levels of targeted follow-ups."

**Key points:**
- Signal missing → **probe** · present but shallow → **challenge** · everything covered → **extend**
- Code decides; the LLM phrases
- Same follow-up depth, hint policy and time limits for every candidate
- Follow-ups are the strongest defence against AI-assisted cheating

## 4.2 Scoring: from answer to recommendation (2.5 min)

**Say:**
> "Scoring happens after the interview, in five steps.
>
> **One: find the signals.** The AI judge reads the transcript and marks which signals appeared, saving the exact quote and timestamp for each.
>
> **Two: match them to the rubric.** Aman described the double-entry ledger, explained idempotency only when asked, and was weak on the failure mode. That fits level 3: 'correct design, trade-offs explained when asked, a few gaps'. The judge writes the evidence first and the level last. A score without a quote is rejected automatically.
>
> **Three: two judges.** Two independent judges score each competency. If they're more than one level apart, a third judge or a human reviews it. The judge model is also different from the interviewer model, so the AI isn't grading its own work.
>
> **Four: weights.** Each level is multiplied by its weight. Aman scores 3.10 out of 4.
>
> **Five: the must-have gate.** System design and coding are must-haves, and both are at level 3 or above, so the gate passes. The recommendation is 'lean hire', with a note to probe ownership in the next round.
>
> A human always makes the final decision. The AI provides scores, evidence and a recommendation. In the report, the hiring manager can click any quote and jump to that moment in the recording."

| Competency | Level | Weight | Score |
|---|---|---|---|
| System design | 3 | 35% | 1.05 |
| Coding | 4 | 30% | 1.20 |
| Ownership | 2 | 20% | 0.40 |
| Communication | 3 | 15% | 0.45 |
| **Total** | | | **3.10 / 4** |

**Key points:**
- Signals + quotes → rubric level → 2 judges → weighted total → must-have gate → recommendation
- Evidence first, score last; no quote means the score is invalid
- The judge model is different from the interviewer model
- A human makes the final decision; every quote links to the recording

---

# Part 5: Fairness, equal difficulty and leak control

## 5.1 Same difficulty for different candidates (3 min)

**Say:**
> "An obvious question is: if candidates get different questions, how do we make sure they're equally hard? An LLM alone can't guarantee that, so we control it at three stages: design difficulty in before the interview, keep conditions identical during it, and check with data afterwards.
>
> **Before the interview, four controls.**
>
> First, difficulty is **defined by a spec**, not by feel. For system design, difficulty 4 means millions of transactions a day, two or three conflicting constraints, some ambiguity, and at least one failure mode to handle. Every question is checked against that spec, so 'difficulty 4' means the same thing everywhere.
>
> Second, **variants can change only the surface**: names, domain and numbers within a band. The structure, the constraints and the signals must stay identical. Here's a trap we caught in our own design. A 'loyalty points ledger' looks like a variant of the 'payment ledger', but it isn't. With money, stale data is dangerous, so strict consistency is required. With points, a little staleness is fine. The hardest trade-off disappears and the question becomes easier. Variant reviews look for exactly this.
>
> Third, **for the same job, everyone gets the same question family**. Candidates for one opening get different variants of the same underlying question. This is the simplest and strongest control.
>
> Fourth, for **resume questions**, we control the structure rather than the topic: the same template, the same four signals, the same number of sub-questions, the same follow-up depth. The rubric measures how well candidates explain their own work, not how impressive the project was. A separate check rejects generated questions that come out too easy or too hard.
>
> **During the interview**, conditions are identical: the same follow-up depth, hint policy, time limits and interviewer persona. If a candidate needs a hint, their score on that signal is capped, so a hint doesn't give an unfair advantage.
>
> **After the interview**, data confirms it. Before a variant goes live, we run it against simulated candidates: AI personas with strong, average and weak answers. If one variant scores lower for the same persona, it's harder, and we fix it before any real candidate sees it. After launch, we track results per variant. If a variant's average differs from its siblings by more than about half a level after 30 or so interviews, it's flagged for review. Later, with enough data, we can statistically adjust scores for small difficulty differences. That's the same technique standardised tests like the GRE use."

**Key points:**
- **Before:** difficulty spec · surface-only variants · same family per job · fixed resume template
- **During:** same follow-up depth, hint policy (hints cap the score), time and persona
- **After:** simulated-candidate test before launch · per-variant tracking · flag drift > ~0.5 level after ~30 interviews · statistical adjustment later
- Design alone doesn't guarantee equal difficulty, so data has to confirm it

## 5.2 Leak control and keeping the bank healthy (1.5 min)

**Say:**
> "Questions leak to sites like Glassdoor and LeetCode over time. We defend in layers. We track how often each question is used, overall and per company. Overused questions are ranked lower. Variants rotate. Leaked questions are retired. Resume-based questions are unique to each candidate, so there's nothing to leak.
>
> The bank also gets better over time. An SME's 'difficulty 3' is a guess, and real interview data shows how hard a question actually is. If strong and weak candidates score the same on a question, it isn't measuring anything, and we retire it. So the full lifecycle is a loop: draft, check, review, approve, use in interviews, collect stats, then revise or retire."

**Key points:**
- Usage is tracked overall and per company; overused questions rank lower
- Variants rotate; leaked questions are retired; resume probes can't leak
- Real data replaces guessed difficulty; questions that don't separate strong from weak candidates are retired
- Lifecycle: Draft → Checks → Review → Approved → Interview → Stats → revise or retire

---

# Part 6: Decisions, risks, plan and asks

## 6.1 Key decisions and why (2 min)

**Say:**
> "These are the main decisions and the alternatives we considered."

| Decision | What we chose | Alternatives considered | Why |
|---|---|---|---|
| Where rubrics live | Per **competency** | Per question | Only per-competency rubrics make scores comparable across candidates |
| Editing questions | **Immutable versions** | Edit in place | Audit trail; past reports stay accurate; legally defensible |
| Storage | **Postgres + JSON + pgvector** | Flat table · one table per question type · MongoDB · separate vector DB | One database, flexible for new question types, no extra infrastructure at our scale |
| Question source | **LLM draft + SME review**, plus resume templates | SME-only · licensed bank | Fast to scale with quality control. A licensed bank is expensive, may already be leaked, and doesn't differentiate us |
| Personalisation | **Fixed templates, personal wording** | Free LLM generation | Keeps scores fair and comparable |
| Who decides follow-ups | **Code (signal rules)** | LLM decides freely | Consistent across candidates, testable, harder to game |
| Content workflow (PoC) | **Questions as files in git, reviewed through PRs** | Admin UI | No UI to build during the PoC; full change history; SMEs review like code review |

**Key points:**
- Every decision optimises for **fairness, auditability and simplicity**
- Nothing exotic in the stack; the value is in the design, not the tooling

## 6.2 Risks and mitigations (1.5 min)

| Risk | Impact | Mitigation |
|---|---|---|
| SME time is limited | Slow bank growth, quality drops | LLM drafts do the bulk; SME only reviews; PoC needs only ~180 questions |
| LLM judge scores inconsistently | Loss of trust in reports | Two judges + disagreement check; golden set of human-rated interviews; target judge↔human agreement ≥ 0.7 |
| Variants aren't truly equal | Unfair to some candidates | Difficulty spec, simulated-candidate test, per-variant tracking |
| Questions leak | Cheating, invalid scores | Exposure tracking, rotation, retirement, resume probes |
| Resume questions target weak or irrelevant claims | Uneven difficulty | Planner picks relevant claims for the level; post-generation check |
| Bias in questions | Legal and reputational risk | Automated bias check, SME review, no protected attributes, human final decision |

## 6.3 PoC plan for the question bank (1.5 min)

**Say:**
> "In the overall 10-week PoC, the question bank is seeded in weeks 1 to 2 and used from week 3, when the first text interview runs end to end."

| Phase | Weeks | Deliverable |
|---|---|---|
| Foundations | 1–2 | Competency library, rubrics, data model, seed questions (system design + coding first) |
| First use | 2–4 | Planner selects from the bank; text interview end to end (milestone at week 3) |
| Depth | 4–7 | Signal-driven follow-ups, resume templates, simulated-candidate tests |
| Scoring | 6–9 | Evidence-linked scoring, report with quotes |
| Pilot | 9–10 | ~100 real interviews with 2–3 friendly customers |

**PoC scope:** 3 domains (backend, frontend, data) × ~60 questions each ≈ **180 questions**, plus 3–4 resume templates.

**Success criteria for the question bank:**
- Judge ↔ human agreement **≥ 0.7** on 50 interviews
- Hiring managers who trust the report: **≥ 70%**
- **0** protected-attribute questions in red-team tests
- No variant drifting more than ~0.5 level from its siblings in the pilot data

**Later (not in PoC):** statistical difficulty calibration, a leak-monitoring crawler, a self-serve authoring UI, multi-language support.

## 6.4 What I need from you (1 min)

**Say:**
> "To deliver this, I need a few things."

1. **SME time:** about half an SME for the PoC, mainly to review questions and write rubrics. *(Estimate: ~180 questions at ~10–15 minutes of review each ≈ 30–45 hours, plus rubric workshops.)*
2. **Rubric sign-off:** agreement on the 4–5 core competencies and their rubrics before week 2.
3. **Human review policy:** a decision on who reviews flagged scores and judge disagreements during the pilot.
4. **Golden set:** help getting ~50 interviews rated by two human interviewers to calibrate the AI judge.
5. **Pilot customers:** 2–3 friendly customers for weeks 9–10.

---

## Closing (30 sec)

**Say:**
> "To sum up: we keep **what we measure** (the competency), **what counts as proof** (signals and rubric), and **the task that draws it out** (the question) **separate**, and signals connect them. That lets us personalise every interview, keep every score fair and comparable, back every score with evidence, and keep the bank improving with every interview. Happy to take questions."

---

## Appendix: likely manager questions

**"Why not just buy a question bank?"**
Licensed banks are expensive, often already leaked, and every competitor can buy the same one. Our differentiation is resume-based questions and evidence-linked scoring, which a bought bank can't give us. We may still license content later to fill coverage gaps.

**"How do we know the AI scores are right?"**
We compare AI scores against human ratings on a golden set of ~50 interviews and target agreement of 0.7 or higher. Every prompt, rubric or model change is re-tested against that set before release. Two judges score each competency, and disagreements go to a human.

**"If every candidate gets a different question, how is that fair?"**
Every candidate is scored on the same competencies and the same rubric. For the same job, everyone gets the same question family, and only the variant changes. Resume questions follow fixed templates with fixed signals. Variants are tested for equal difficulty before launch and tracked after.

**"What if the LLM generates a bad or biased question?"**
Bank questions go through automated checks and SME approval. Live resume questions fill a fixed template and are validated before use; they can't include protected attributes. Gap-fill questions need recruiter approval. Red-team tests check for protected-attribute questions.

**"Can candidates cheat with AI tools?"**
They can get help with a first answer, but signal-driven follow-ups dig two or three levels deeper into their own answer and their own resume, and that's hard to fake live. A collapse at the follow-up stage is itself a strong signal. Integrity detection runs separately from skill scoring.

**"What's the biggest risk?"**
SME bandwidth, and AI judge accuracy. LLM drafting reduces the SME load to review only, and the golden set plus two-judge scoring makes judge accuracy measurable before customers see any score.

**"How much does this add to cost per interview?"**
Very little. Question selection is a database query. Resume probes and scoring are a few LLM calls, and scoring runs offline at batch pricing. The main cost of the question bank is SME review time, not compute.

**"Is this legally defensible?"**
That's a core design goal: competencies are job-relevant and recruiter-approved, every score has quoted evidence, question and rubric versions are frozen for audit, and a human makes the final decision.
