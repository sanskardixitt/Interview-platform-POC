"""Live output-quality checks for the follow-up engine.

Runs against the configured model (Groq or Ollama) and writes
benchmark_results/quality_report.json + quality_report.md.

  1. Signal detection vs expected labels (scripted personas, several runs)
  2. First follow-up decision vs expectation
  3. Run-to-run consistency (same input, same output?)
  4. Follow-up phrasing: share of model wordings that pass guardrails
  5. Resume probes: checks pass, claim chosen, failure path on a resume with no claims
  6. Bank drafts: automated-check pass rate
  7. Latency per call type (wall clock, includes free-tier rate-limit waits)

Expected labels are author judgements on synthetic answers. Where a label is
genuinely ambiguous, several statuses are accepted (a list).

Usage (in the app container):  RUN_LIVE=1 python scripts/quality_checks.py [--runs 2]
"""

import argparse
import json
import os
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config import ACTIVE_MODEL_NAME, LLM_PROVIDER  # noqa: E402
from app.followup.bank import get_bank  # noqa: E402
from app.followup.detector import detect_signals  # noqa: E402
from app.followup.generation import (  # noqa: E402
    DraftBrief,
    GenerationRejected,
    draft_bank_question,
    generate_resume_probe,
)
from app.followup.phraser import phrase_followup  # noqa: E402
from app.followup.policy import SignalState, decide  # noqa: E402
from scripts.simulate_followups import PERSONAS as BASE_PERSONAS  # noqa: E402

OUTPUT = ROOT / "benchmark_results"

EXTRA_PERSONAS = [
    {
        "family": "webhook-consumer",
        "persona": "strong",
        "answer": (
            "First I verify the HMAC signature header against our shared secret and reject anything that "
            "fails with 401. Each event has an id, so I insert it into a processed_events table with a "
            "unique constraint; a duplicate delivery hits the constraint and I return 200 without doing "
            "anything. I return 200 quickly and push the real work, updating the order, the email and the "
            "inventory call, onto a queue worker. Events can arrive out of order, so the order has a status "
            "state machine and I ignore a transition to an earlier state, using the provider's event "
            "timestamp."
        ),
        "expected": {
            "verify_authenticity": "present", "dedupe_events": "present",
            "ack_fast_process_async": "present", "out_of_order_events": "present",
        },
        "expected_first_action": "extend",
    },
    {
        "family": "webhook-consumer",
        "persona": "weak (trusts the payload)",
        "answer": (
            "The endpoint reads the payment status from the JSON body, finds the order and marks it as paid "
            "or failed, then returns 200. It's a simple POST handler."
        ),
        "expected": {"trusts_payload_blindly": "present"},
        "expected_first_action": "probe:verify_authenticity",
    },
    {
        "family": "incident-ownership",
        "persona": "strong",
        "answer": (
            "In March our payout job failed for 3 hours and delayed payouts to about 1,200 merchants. I was "
            "on call: I paused the job, rolled back the deploy and wrote the merchant update myself. The "
            "trigger was the deploy, but the root cause was a migration that added a non-null column without "
            "a default, and nothing in CI checked migrations. Afterwards I added a migration linter to CI and "
            "an alert when payout lag passes 15 minutes, and it has caught two bad migrations since."
        ),
        "expected": {
            "concrete_impact": "present", "personal_actions": "present",
            "root_cause": "present", "prevention": "present",
        },
        "expected_first_action": "extend",
    },
    {
        "family": "incident-ownership",
        "persona": "blames others",
        "answer": (
            "Last year we had a big outage. Honestly it was the infra team's fault, they broke something in "
            "their config and we just had to wait until they fixed it. Not much we could do."
        ),
        "expected": {
            "blames_others": "present",
            "concrete_impact": ["absent", "partial"],
            "root_cause": ["absent", "partial"],
        },
        # Impact absent -> probe it; impact only partial -> the first *missing* core signal is probed.
        "expected_first_action": ["probe:concrete_impact", "probe:personal_actions"],
    },
]

PERSONAS = BASE_PERSONAS + EXTRA_PERSONAS

RESUME_NO_CLAIMS = """Priya S. (synthetic sample)
Backend developer. Worked on APIs in Python and Go. Familiar with PostgreSQL, Redis and Docker.
Team player, quick learner, interested in payments."""

DRAFT_BRIEFS = [
    {"competency": "system_design_tradeoffs", "difficulty": 4, "domain": "UPI payment refunds"},
    {"competency": "backend_engineering", "difficulty": 3, "domain": "card tokenisation service"},
    {"competency": "ownership_impact", "difficulty": 3, "domain": "on-call and incident response"},
]


def timed(fn, *args, **kwargs):
    started = time.time()
    try:
        return fn(*args, **kwargs), time.time() - started, None
    except Exception as exc:  # noqa: BLE001 - we report every failure
        return None, time.time() - started, f"{type(exc).__name__}: {exc}"


def accepted(expected, actual) -> bool:
    return actual in expected if isinstance(expected, list) else actual == expected


def check_detection(bank, runs: int, latency: dict) -> dict:
    cases = []
    for case in PERSONAS:
        family = bank.questions[case["family"]]
        question = family.variants[0].prompt
        transcript = [("interviewer", question), ("candidate", case["answer"])]
        per_run = []
        for _ in range(runs):
            obs, secs, err = timed(detect_signals, question, family.signals, transcript)
            latency["detect"].append(secs)
            if err:
                per_run.append({"error": err})
                continue
            state = {o.signal_id: SignalState(o.status, o.quote) for o in obs}
            d = decide(family.signals, state, [], max_followups=3, extend_prompt=family.extend)
            action = d.action + (f":{d.signal_id}" if d.signal_id else "")
            per_run.append({
                "action": action,
                "signals": {o.signal_id: o.status for o in obs},
                "downgraded": [o.signal_id for o in obs if o.model_status in ("present", "partial") and not o.verified],
            })
        cases.append({"family": case["family"], "persona": case["persona"],
                      "expected": case["expected"], "expected_first_action": case["expected_first_action"],
                      "runs": per_run})

    sig_ok = sig_total = act_ok = act_total = 0
    stable_actions = stable_signals = comparable = 0
    misses = []
    for c in cases:
        good = [r for r in c["runs"] if "error" not in r]
        for r in good:
            act_total += 1
            if accepted(c["expected_first_action"], r["action"]):
                act_ok += 1
            for sid, status in r["signals"].items():
                exp = c["expected"].get(sid, "absent")
                sig_total += 1
                if accepted(exp, status):
                    sig_ok += 1
                else:
                    misses.append({"family": c["family"], "persona": c["persona"], "signal": sid,
                                   "expected": exp, "detected": status})
        if len(good) >= 2:
            comparable += 1
            stable_actions += len({r["action"] for r in good}) == 1
            stable_signals += len({json.dumps(r["signals"], sort_keys=True) for r in good}) == 1
    # One miss per (persona, signal), counting how many runs it happened in.
    miss_counts = Counter((m["family"], m["persona"], m["signal"], str(m["expected"]), m["detected"]) for m in misses)
    return {
        "personas": len(PERSONAS), "runs_per_persona": runs,
        "signal_agreement": {"ok": sig_ok, "total": sig_total},
        "first_action_agreement": {"ok": act_ok, "total": act_total},
        "consistency": {"personas_compared": comparable, "same_action_every_run": stable_actions,
                        "same_signals_every_run": stable_signals},
        "misses": [{"family": k[0], "persona": k[1], "signal": k[2], "expected": k[3], "detected": k[4], "runs": n}
                   for k, n in miss_counts.items()],
        "errors": sum("error" in r for c in cases for r in c["runs"]),
        "cases": cases,
    }


def check_phrasing(bank, latency: dict) -> dict:
    rows = []
    for family_id, last_answer in (
        ("payment-ledger", BASE_PERSONAS[1]["answer"]),
        ("webhook-consumer", EXTRA_PERSONAS[1]["answer"]),
    ):
        family = bank.questions[family_id]
        for s in family.signals:
            action = "challenge" if s.kind == "red_flag" else "probe"
            template = s.challenge if action == "challenge" else s.probe
            result, secs, err = timed(
                phrase_followup, action=action, template=template, signal=s,
                last_answer=last_answer, main_question=family.variants[0].prompt,
            )
            latency["phrase"].append(secs)
            rows.append({
                "family": family_id, "signal": s.id, "action": action, "template": template,
                "source": result.source if result else "error",
                "text": result.text if result else None,
                "rejected_reason": (result.rejected_reason if result else err),
            })
    used = Counter(r["source"] for r in rows)
    return {"total": len(rows), "llm_wording_used": used.get("llm", 0),
            "fell_back_to_template": used.get("template", 0), "errors": used.get("error", 0), "rows": rows}


def check_resume(bank, attempts: int, latency: dict) -> dict:
    template = bank.resume_templates["metric-improvement"]
    resume = (ROOT / "sample_data" / "resume_aman.md").read_text(encoding="utf-8")
    rows = []
    for _ in range(attempts):
        probe, secs, err = timed(generate_resume_probe, resume, template)
        latency["resume_probe"].append(secs)
        rows.append({"ok": probe is not None, "claim": probe.claim_quote if probe else None,
                     "question": probe.question if probe else None,
                     "words": len(probe.question.split()) if probe else None, "error": err})
    probe, secs, err = timed(generate_resume_probe, RESUME_NO_CLAIMS, template)
    latency["resume_probe"].append(secs)
    no_claims = {
        "rejected": probe is None and err is not None and err.startswith(GenerationRejected.__name__),
        "result": probe.question if probe else err,
    }
    return {"attempts": attempts, "passed": sum(r["ok"] for r in rows),
            "distinct_claims": len({r["claim"] for r in rows if r["claim"]}),
            "claims_chosen": dict(Counter(r["claim"] for r in rows if r["claim"])),
            "rows": rows, "resume_without_claims": no_claims}


def check_drafts(bank, latency: dict) -> dict:
    rows = []
    for brief in DRAFT_BRIEFS:
        result, secs, err = timed(draft_bank_question, DraftBrief(**brief), bank)
        latency["bank_draft"].append(secs)
        if result is None:
            rows.append({"brief": brief, "error": err})
            continue
        rows.append({
            "brief": brief, "family_id": result.family.family_id,
            "prompt": result.family.variants[0].prompt,
            "signals": [f"{s.kind}:{s.id}" for s in result.family.signals],
            "automated_checks_passed": result.automated_checks_passed,
            "failed_checks": [f"{c['check']}: {c['detail']}" for c in result.checks
                              if not c["passed"] and c["check"] != "sme_review"],
        })
    return {"briefs": len(rows), "drafted": sum("error" not in r for r in rows),
            "all_automated_checks_passed": sum(bool(r.get("automated_checks_passed")) for r in rows),
            "rows": rows}


def summarise_latency(latency: dict) -> dict:
    out = {}
    for name, values in latency.items():
        if values:
            ordered = sorted(values)
            out[name] = {"calls": len(values), "median_s": round(statistics.median(values), 1),
                         "p90_s": round(ordered[max(0, int(len(ordered) * 0.9) - 1)], 1),
                         "max_s": round(max(values), 1)}
    return out


def pct(ok: int, total: int) -> str:
    return f"{ok}/{total} ({ok / total:.0%})" if total else "n/a"


def write_markdown(report: dict) -> str:
    det, ph, rp, dr = report["detection"], report["phrasing"], report["resume_probes"], report["bank_drafts"]
    lines = [
        "# Follow-up engine: output quality report", "",
        f"Model: {report['provider']} / {report['model']} · run {report['started']} · {report['minutes']} min", "",
        "| Check | Result |", "| --- | --- |",
        f"| Signal detection matches expected label | {pct(**det['signal_agreement'])} |",
        f"| First follow-up matches expectation | {pct(**det['first_action_agreement'])} |",
        f"| Same decision on every run | {det['consistency']['same_action_every_run']}/{det['consistency']['personas_compared']} personas |",
        f"| Identical signal readout on every run | {det['consistency']['same_signals_every_run']}/{det['consistency']['personas_compared']} personas |",
        f"| Model wording used for follow-ups (passed guardrails) | {pct(ph['llm_wording_used'], ph['total'])} |",
        f"| Resume probes passing checks | {pct(rp['passed'], rp['attempts'])} |",
        f"| Resume with no measurable claim rejected safely | {'yes' if rp['resume_without_claims']['rejected'] else 'NO'} |",
        f"| Bank drafts passing all automated checks | {pct(dr['all_automated_checks_passed'], dr['briefs'])} |",
        "", "## Detection misses", "",
    ]
    lines += [f"- {m['family']} / {m['persona']}: `{m['signal']}` expected {m['expected']}, got {m['detected']} "
              f"({m['runs']} run(s))" for m in det["misses"]] or ["- none"]
    lines += ["", "## Phrasing fallbacks", ""]
    lines += [f"- {r['family']} / `{r['signal']}`: {r['rejected_reason']}"
              for r in ph["rows"] if r["source"] != "llm"] or ["- none"]
    lines += ["", "## Bank drafts", ""]
    for r in dr["rows"]:
        lines.append(f"- {r['brief']['competency']} ({r['brief']['domain']}): "
                     + (r.get("error") or ("all checks passed" if r["automated_checks_passed"]
                                           else "; ".join(r["failed_checks"]))))
    lines += ["", "## Latency (seconds, wall clock incl. rate-limit waits)", "",
              "| Call | Calls | Median | p90 | Max |", "| --- | --- | --- | --- | --- |"]
    lines += [f"| {k} | {v['calls']} | {v['median_s']} | {v['p90_s']} | {v['max_s']} |"
              for k, v in report["latency"].items()]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=2)
    parser.add_argument("--resume-attempts", type=int, default=5)
    args = parser.parse_args()
    if os.getenv("RUN_LIVE") != "1":
        print("Skipped. Set RUN_LIVE=1 to call the model.")
        return
    bank = get_bank()
    latency = {"detect": [], "phrase": [], "resume_probe": [], "bank_draft": []}
    started = time.time()
    report = {"provider": LLM_PROVIDER, "model": ACTIVE_MODEL_NAME,
              "started": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(started))}
    print("1/4 detection…", flush=True)
    report["detection"] = check_detection(bank, args.runs, latency)
    print("2/4 phrasing…", flush=True)
    report["phrasing"] = check_phrasing(bank, latency)
    print("3/4 resume probes…", flush=True)
    report["resume_probes"] = check_resume(bank, args.resume_attempts, latency)
    print("4/4 bank drafts…", flush=True)
    report["bank_drafts"] = check_drafts(bank, latency)
    report["latency"] = summarise_latency(latency)
    report["minutes"] = round((time.time() - started) / 60, 1)

    OUTPUT.mkdir(parents=True, exist_ok=True)
    (OUTPUT / "quality_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    markdown = write_markdown(report)
    (OUTPUT / "quality_report.md").write_text(markdown, encoding="utf-8")
    print(markdown)


if __name__ == "__main__":
    main()
