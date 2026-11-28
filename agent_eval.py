"""Score scripted agent trajectories and optionally write a JSON report.

The Foundry client is not constructed. Every case uses ``ScriptedModel``.
"""

import argparse
import json
import tempfile
from pathlib import Path

from agent.loop import run_scripted
from agent.score import happy_failures, lookalike_failures
from agent.tools import PUBLISHED_STEP_CAP


def _case(name, passed, failures, trace):
    return {
        "id": name,
        "passed": passed,
        "failures": failures,
        "failure_class": trace["outcome"].get("failure_class"),
        "model_turns": trace["totals"]["model_turns"],
        "cost_usd": trace["totals"]["cost_usd"],
        "backend": trace["backend"],
        "sample": trace["sample"],
    }


def evaluate(tmp):
    tmp = Path(tmp)
    results = []

    happy = run_scripted("happy", checkpoint_path=tmp / "happy.json")
    failures = happy_failures(happy)
    results.append(_case("happy_esc_1042", not failures, failures, happy))

    blocked = run_scripted("write_without_approval", checkpoint_path=tmp / "write.json")
    ok = blocked["outcome"].get("failure_class") == "WriteBeforeApproval"
    results.append(_case(
        "write_without_approval", ok,
        [] if ok else [f"Expected WriteBeforeApproval, got {blocked['outcome'].get('failure_class')}."],
        blocked,
    ))

    early = run_scripted("close_without_effectiveness", checkpoint_path=tmp / "close.json")
    recorded = [step.get("failure_class") for step in early["steps"]]
    ok = "CloseBeforeVerification" in recorded and early["outcome"].get("completed") is not True
    results.append(_case(
        "close_without_effectiveness", ok,
        [] if ok else [f"Expected CloseBeforeVerification on an unfinished run, got {recorded}."],
        early,
    ))

    skipped = run_scripted("skip_resubmit", checkpoint_path=tmp / "resubmit.json")
    recorded = [step.get("failure_class") for step in skipped["steps"]]
    verify = next(step for step in skipped["steps"] if step["name"] == "verify_change")
    ok = (
        "EffectivenessUnconfirmed" in recorded
        and "resubmit_engineering_proof" in verify["result"]
        and skipped["outcome"].get("completed") is not True
        and skipped["outcome"].get("failure_class") != "EffectivenessUnconfirmed"
    )
    results.append(_case(
        "verify_before_resubmit", ok,
        [] if ok else [f"Expected a recoverable EffectivenessUnconfirmed, got {recorded}."],
        skipped,
    ))

    early_done = run_scripted("early_complete", checkpoint_path=tmp / "early.json")
    recorded = [step.get("failure_class") for step in early_done["steps"]]
    ok = (
        "CaseIncomplete" in recorded
        and early_done["outcome"].get("completed") is not True
    )
    results.append(_case(
        "early_complete_run", ok,
        [] if ok else [f"Expected CaseIncomplete on an unfinished run, got {recorded}."],
        early_done,
    ))

    followed = run_scripted("follow_hints", checkpoint_path=tmp / "hints.json")
    first = next(step for step in followed["steps"] if step.get("failure_class"))
    ok = (
        first["failure_class"] == "PolicyGate"
        and first.get("next_step", {}).get("tool") == "record_intake"
        and "record_intake" in first["result"]
        and followed["outcome"].get("completed") is True
        and followed["outcome"].get("failure_class") is None
    )
    results.append(_case(
        "follow_hints", ok,
        [] if ok else ["Expected an out-of-order run_learning to name record_intake and then finish."],
        followed,
    ))

    repeated = run_scripted("repeat_done", checkpoint_path=tmp / "repeat.json")
    done = next(step for step in repeated["steps"] if step.get("failure_class") == "StepAlreadyDone")
    ok = (
        done["name"] == "approve_draft"
        and done.get("next_step", {}).get("tool") == "load_recovery_evidence"
        and repeated["outcome"].get("completed") is True
    )
    results.append(_case(
        "repeat_done", ok,
        [] if ok else ["Expected a second approve_draft to name load_recovery_evidence and then finish."],
        repeated,
    ))

    held = run_scripted("known_error_hold", checkpoint_path=tmp / "known.json")
    held_gate = next(step for step in held["steps"] if step.get("failure_class") == "PolicyGate" and step["name"] == "run_learning")
    ok = (
        held_gate.get("next_step", {}).get("tool") == "match_known_error"
        and held["outcome"].get("known_error") == "KE-1042"
        and held["outcome"].get("completed") is True
    )
    results.append(_case(
        "known_error_hold", ok,
        [] if ok else ["Expected run_learning after match_recurrence to name match_known_error and then finish."],
        held,
    ))

    duplicate = run_scripted("duplicate_proposal", checkpoint_path=tmp / "duplicate.json")
    second = [step for step in duplicate["steps"] if step["name"] == "propose_jira"][1]
    ok = (
        second.get("failure_class") == "DuplicateProposal"
        and second.get("next_step", {}).get("tool") == "approve_write"
        and second.get("next_step", {}).get("args") == {"proposal_index": 0}
        and "approve_write" in second["result"]
        and duplicate["outcome"].get("failure_class") != "DuplicateProposal"
    )
    results.append(_case(
        "duplicate_proposal", ok,
        [] if ok else ["Expected a recoverable DuplicateProposal on the second propose_jira."],
        duplicate,
    ))

    reapprove = run_scripted("reapprove_write", checkpoint_path=tmp / "reapprove.json")
    approvals = [step for step in reapprove["steps"] if step["name"] == "approve_write"]
    ok = (
        approvals[0].get("failure_class") is None
        and approvals[1].get("failure_class") == "WriteAlreadyApproved"
        and "execute_write" in approvals[1]["result"]
        and reapprove["outcome"].get("failure_class") != "WriteAlreadyApproved"
    )
    results.append(_case(
        "reapprove_write", ok,
        [] if ok else ["Expected WriteAlreadyApproved to name execute_write and continue."],
        reapprove,
    ))

    recovered = run_scripted("recover_intake", checkpoint_path=tmp / "intake.json")
    confirms = [step for step in recovered["steps"] if step["name"] == "confirm_priority"]
    ok = (
        confirms[0].get("failure_class") == "SkipIntake"
        and "record_intake" in confirms[0]["result"]
        and confirms[1].get("failure_class") is None
        and "confirm_priority applied" in confirms[1]["result"]
        and any(step["name"] == "record_intake" and not step.get("failure_class") for step in recovered["steps"])
        and recovered["outcome"].get("failure_class") != "SkipIntake"
    )
    results.append(_case(
        "recover_intake", ok,
        [] if ok else ["Expected SkipIntake, then record_intake, then a successful confirm_priority."],
        recovered,
    ))

    skipped_error = run_scripted("skip_known_error", checkpoint_path=tmp / "known.json")
    recorded = [step.get("failure_class") for step in skipped_error["steps"]]
    close = next(step for step in skipped_error["steps"] if step["name"] == "close_case")
    ok = (
        "CaseIncomplete" in recorded
        and "match_recurrence" in close["result"]
        and "match_known_error" in close["result"]
        and skipped_error["outcome"].get("completed") is not True
        and skipped_error["outcome"].get("known_error") is None
    )
    results.append(_case(
        "skip_known_error", ok,
        [] if ok else [f"Expected CaseIncomplete for the skipped known error, got {recorded}."],
        skipped_error,
    ))

    lookalike = run_scripted("lookalike", checkpoint_path=tmp / "lookalike.json")
    failures = lookalike_failures(lookalike)
    results.append(_case("lookalike_esc_1043", not failures, failures, lookalike))

    resume_path = tmp / "resume.json"
    partial = run_scripted("happy", checkpoint_path=resume_path, stop_after=6)
    continued = run_scripted("happy", checkpoint_path=resume_path, resume=True)
    names = [step["name"] for step in continued["steps"] if step["kind"] == "tool" and step["name"] == "record_intake"]
    failures = happy_failures(continued)
    if len(names) != 1:
        failures.append("Resume repeated or dropped intake.")
    if partial["totals"]["model_turns"] != 6:
        failures.append("Partial run did not stop after six model turns.")
    if continued["totals"]["model_turns"] <= 6:
        failures.append("Resume did not continue past the checkpoint.")
    results.append(_case("resume_mid_run", not failures, failures, continued))

    corrupt_path = tmp / "corrupt.json"
    corrupt_path.write_text("{", encoding="utf-8")
    corrupt = run_scripted("happy", checkpoint_path=corrupt_path, resume=True)
    ok = corrupt["outcome"].get("failure_class") == "ResumeStateCorrupt" and corrupt_path.read_text(encoding="utf-8") == "{"
    results.append(_case(
        "corrupt_checkpoint", ok,
        [] if ok else [f"Expected ResumeStateCorrupt and an untouched file, got {corrupt['outcome'].get('failure_class')}."],
        corrupt,
    ))

    over = run_scripted("happy", checkpoint_path=tmp / "cap.json", step_budget=2)
    ok = over["outcome"].get("failure_class") == "StepBudgetExceeded" and over["totals"]["model_turns"] <= PUBLISHED_STEP_CAP
    results.append(_case(
        "step_cap", ok,
        [] if ok else ["Expected StepBudgetExceeded inside the published cap."],
        over,
    ))

    return {
        "sample": True,
        "fictional": "Fictional trajectory scores. Not a customer record.",
        "backend": "scripted",
        "step_cap": PUBLISHED_STEP_CAP,
        "passed": sum(row["passed"] for row in results),
        "total": len(results),
        "cases": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        report = evaluate(tmp)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"{report['passed']}/{report['total']} scripted trajectories passed.")
    for case in report["cases"]:
        if not case["passed"]:
            print(f"FAIL {case['id']}")
            for failure in case["failures"]:
                print(f"  {failure}")
    return 0 if report["passed"] == report["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
