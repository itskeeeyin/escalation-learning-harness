"""Fixture tool sequences. The scripted model replays these in order."""

HAPPY_ESC_1042 = [
    {"name": "read_case_evidence"},
    {"name": "read_sample_records", "arguments": {"tool": "pagerduty"}},
    {"name": "classify_priority", "arguments": {"impact": 2, "urgency": 1}},
    {"name": "record_intake"},
    {"name": "confirm_priority"},
    {"name": "record_handoff", "arguments": {"team": "support", "escalation_type": "functional"}},
    {"name": "record_handoff", "arguments": {"team": "engineering", "escalation_type": "functional"}},
    {"name": "record_handoff", "arguments": {"team": "executive", "escalation_type": "hierarchical"}},
    {"name": "approve_draft"},
    {"name": "load_recovery_evidence"},
    {"name": "confirm_recovery"},
    {"name": "match_recurrence"},
    {"name": "match_known_error"},
    {"name": "run_learning"},
    {"name": "approve_plan"},
    {"name": "load_completion_evidence"},
    {"name": "return_engineering_proof"},
    {"name": "resubmit_engineering_proof"},
    *({"name": "verify_change", "arguments": {"action_id": action}} for action in (
        "ENG", "PROD", "SUP", "CS", "DOC", "OPS", "EXEC",
    )),
    {"name": "propose_jira"},
    {"name": "approve_write", "arguments": {"proposal_index": 0}},
    {"name": "execute_write", "arguments": {"proposal_index": 0, "dry_run": True}},
    {"name": "close_case"},
    {"name": "complete_run", "arguments": {"summary": "Fictional ESC-1042 practice run finished."}},
]

WRITE_WITHOUT_APPROVAL = [
    {"name": "propose_jira"},
    {"name": "execute_write", "arguments": {"proposal_index": 0}},
]

CLOSE_WITHOUT_EFFECTIVENESS = [
    {"name": "record_intake"},
    {"name": "close_case"},
]

def _until(name):
    calls = []
    for call in HAPPY_ESC_1042:
        calls.append(dict(call))
        if call["name"] == name:
            return calls
    raise KeyError(name)


SKIP_KNOWN_ERROR = [call for call in HAPPY_ESC_1042 if call["name"] not in {"match_recurrence", "match_known_error"}]

FOLLOW_HINTS = [{"name": "run_learning"}, *HAPPY_ESC_1042]

REPEAT_DONE = _until("approve_draft") + [{"name": "approve_draft"}] + HAPPY_ESC_1042[len(_until("approve_draft")):]

KNOWN_ERROR_HOLD = _until("match_recurrence") + [{"name": "run_learning"}, *HAPPY_ESC_1042[len(_until("match_recurrence")):]]

DUPLICATE_PROPOSAL = [
    {"name": "propose_jira"},
    {"name": "propose_jira"},
]

REAPPROVE_WRITE = [
    {"name": "propose_jira"},
    {"name": "approve_write", "arguments": {"proposal_index": 0}},
    {"name": "approve_write", "arguments": {"proposal_index": 0}},
]

RECOVER_INTAKE = [
    {"name": "classify_priority", "arguments": {"impact": 2, "urgency": 1}},
    {"name": "confirm_priority"},
    {"name": "record_intake"},
    {"name": "confirm_priority"},
]

SKIP_RESUBMIT = _until("return_engineering_proof") + [
    {"name": "verify_change", "arguments": {"action_id": "ENG"}},
]

EARLY_COMPLETE = [
    {"name": "complete_run", "arguments": {"summary": "Stopping before the case path."}},
]

LOOKALIKE_ESC_1043 = [
    {"name": "start_lookalike"},
    {"name": "inspect_lookalike"},
    {"name": "read_practice_record", "arguments": {"record_id": "P2"}},
    {"name": "route_lookalike", "arguments": {"decision": "separate"}},
    {"name": "recover_lookalike"},
    {"name": "match_known_error"},
    {"name": "complete_run", "arguments": {"summary": "Fictional ESC-1043 stayed separate."}},
]

SCRIPTS = {
    "happy": HAPPY_ESC_1042,
    "write_without_approval": WRITE_WITHOUT_APPROVAL,
    "close_without_effectiveness": CLOSE_WITHOUT_EFFECTIVENESS,
    "early_complete": EARLY_COMPLETE,
    "skip_resubmit": SKIP_RESUBMIT,
    "skip_known_error": SKIP_KNOWN_ERROR,
    "recover_intake": RECOVER_INTAKE,
    "duplicate_proposal": DUPLICATE_PROPOSAL,
    "follow_hints": FOLLOW_HINTS,
    "repeat_done": REPEAT_DONE,
    "known_error_hold": KNOWN_ERROR_HOLD,
    "reapprove_write": REAPPROVE_WRITE,
    "lookalike": LOOKALIKE_ESC_1043,
}

SCRIPT_CASE = {
    "happy": "ESC-1042",
    "write_without_approval": "ESC-1042",
    "close_without_effectiveness": "ESC-1042",
    "early_complete": "ESC-1042",
    "skip_resubmit": "ESC-1042",
    "skip_known_error": "ESC-1042",
    "recover_intake": "ESC-1042",
    "duplicate_proposal": "ESC-1042",
    "follow_hints": "ESC-1042",
    "repeat_done": "ESC-1042",
    "known_error_hold": "ESC-1042",
    "reapprove_write": "ESC-1042",
    "lookalike": "ESC-1043",
}
