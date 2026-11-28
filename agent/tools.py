"""Tool registry. Handlers call the existing adapters and ``Harness.apply``.

Gates stay in the harness and the write adapters. This module does not
reimplement them and does not set ``INTEGRATIONS_MODE``.
"""

import json

from command_center.workflow import ReviewError
from harness import DATA, Harness, recurrence
from itil import handoff, priority_from_matrix, ItilFailure
from integrations.base import ApprovalRequired, approve
from integrations.jira import JiraAdapter
from integrations.pagerduty import PagerDutyAdapter
from integrations.pylon import PylonAdapter
from integrations.replay import lesson_from_actions
from integrations.salesforce import SalesforceAdapter
from integrations.servicenow import ServiceNowAdapter
from integrations.slack import SlackAdapter

from agent.failures import (
    CaseIncomplete,
    CloseBeforeVerification,
    EffectivenessUnconfirmed,
    ObligationsOpen,
    PolicyGate,
    DuplicateProposal,
    SkipIntake,
    StepAlreadyDone,
    UnknownTool,
    WriteAlreadyApproved,
    WriteBeforeApproval,
    WrongCaseType,
    WrongEscalationType,
)

# Same fictional matrix as itil.priority_from_matrix. Impact 2 and urgency 1 score P2.
KNOWN_ERROR_ID = "KE-1042"
KEDB_ID = "KEDB-1042"
FUNCTIONAL = {"support": "functional", "engineering": "functional"}
HIERARCHICAL = {"executive": "hierarchical"}
PUBLISHED_STEP_CAP = 40
PRACTICE_RECORD_IDS = tuple(sorted(DATA["evidence"]))


def _schema(properties, required):
    return {
        "type": "object",
        "properties": properties,
        "required": required,
        "additionalProperties": False,
    }


def _string(description, enum=None):
    spec = {"type": "string", "description": description}
    if enum:
        spec["enum"] = list(enum)
    return spec


def next_step(executor):
    """The one tool the current case state still needs before later stages."""
    harness = executor.harness
    if not harness.picker_stage and executor.recurrence_matched and executor.known_error != KNOWN_ERROR_ID:
        return {
            "tool": "match_known_error",
            "args": {},
            "reason": "match_known_error is required after match_recurrence.",
        }
    if harness.picker_stage:
        order = {
            "Reported": ("inspect_lookalike", "The lookalike is reported and not inspected."),
            "Evidence": ("route_lookalike", "The lookalike evidence is not routed."),
            "Routed": ("recover_lookalike", "The lookalike is not recovered."),
        }
        tool, reason = order.get(harness.picker_stage, ("complete_run", "The lookalike path is finished."))
        args = {"decision": "separate"} if tool == "route_lookalike" else {}
        return {"tool": tool, "args": args, "reason": reason}
    triage = harness.triage
    if not triage.confirmed:
        return {"tool": "record_intake", "args": {}, "reason": "Intake is not recorded."}
    if not triage.priority_confirmed:
        if not executor.priority:
            return {
                "tool": "classify_priority",
                "args": {"impact": 2, "urgency": 1},
                "reason": "Priority is not classified.",
            }
        return {"tool": "confirm_priority", "args": {}, "reason": "Priority is not confirmed."}
    decision = (triage.view().get("draft") or {}).get("decision") or {}
    if decision.get("decision") != "approved":
        return {"tool": "approve_draft", "args": {}, "reason": "The customer draft is not approved."}
    if harness.stage == "Coordinate" and not harness.resolution_available:
        return {"tool": "load_recovery_evidence", "args": {}, "reason": "Recovery evidence is not loaded."}
    if harness.stage == "Coordinate":
        return {"tool": "confirm_recovery", "args": {}, "reason": "Recovery is not confirmed."}
    if harness.stage == "Learn" and not harness.actions:
        return {"tool": "run_learning", "args": {}, "reason": "run_learning requires recovery confirmed."}
    if harness.stage == "Learn":
        return {"tool": "approve_plan", "args": {}, "reason": "The follow-up plan is not approved."}
    if harness.stage == "Verify" and not harness.proof_available:
        return {"tool": "load_completion_evidence", "args": {}, "reason": "Completion evidence is not loaded."}
    if harness.stage == "Verify":
        engineering = harness.actions.get("ENG") or {}
        if engineering.get("state") == "Assigned" and not engineering.get("proof_ready"):
            return {"tool": "return_engineering_proof", "args": {}, "reason": "Engineering proof is incomplete."}
        if engineering.get("state") == "Needs rework":
            return {"tool": "resubmit_engineering_proof", "args": {}, "reason": "Returned Engineering proof is not resubmitted."}
        for action_id in ("ENG", "PROD", "SUP", "CS", "DOC", "OPS", "EXEC"):
            row = harness.actions.get(action_id)
            if row and row.get("state") != "Verified":
                return {
                    "tool": "verify_change",
                    "args": {"action_id": action_id},
                    "reason": f"{action_id} is not verified.",
                }
        owed = executor.missing_known_error() or executor.open_obligations()
        if owed:
            item = owed[0]
            return {"tool": item["tool"], "args": item.get("arguments") or {}, "reason": item["need"]}
        return {"tool": "close_case", "args": {}, "reason": "Every assigned change is verified."}
    if harness.stage == "Closed":
        return {"tool": "complete_run", "args": {}, "reason": "The case is closed."}
    return {"tool": "read_case_evidence", "args": {}, "reason": "Read the case before the next command."}


def raised(cls, message, executor):
    """Attach the next tool for this case state and name it in the message."""
    step = next_step(executor)
    args = step.get("args") or {}
    rendered = ", ".join(f"{key}={value}" for key, value in args.items())
    call = f"call {step['tool']}" + (f" with {rendered}" if rendered else "")
    sentence = f"{step['reason']} {call} next."
    if sentence not in message:
        message = f"{message} {sentence}"
    return cls(message, next_step=step)


def _gate_guidance(command, message):
    """Name the missing precondition and the tool that satisfies it."""
    hints = (
        ("Approve the customer draft first.", "The approved draft is missing. Call approve_draft before load_recovery_evidence."),
        ("Recovery requires validation", "Recovery evidence or an approved draft is missing. Call approve_draft, then load_recovery_evidence, then confirm_recovery."),
        ("Confirm customer recovery before running", "Customer recovery is not confirmed. Call confirm_recovery before run_learning."),
        ("Run and review the learning agents first.", "The learning plan has not been run. Call run_learning before approve_plan."),
        ("Approve the follow-up plan first.", "The follow-up plan is not approved. Call approve_plan before load_completion_evidence."),
        ("Verification requires an assigned", "The change is not assigned or completion evidence is not loaded. Call approve_plan, then load_completion_evidence, then verify_change."),
        ("Engineering proof is incomplete", "Engineering proof is incomplete. Call return_engineering_proof, then resubmit_engineering_proof, then verify_change for ENG."),
        ("Executive sign-off requires", "Other teams are not verified. Call verify_change for each remaining action before EXEC."),
        ("Every assigned action needs", "Not every assigned change is verified. Call verify_change for each remaining action before close_case."),
        ("Triage review is complete.", "Triage is finished. Call approve_draft or load_recovery_evidence."),
        ("Priority is already confirmed.", "Priority is already confirmed. Call approve_draft."),
        ("Complete the current launch-picker", "The current lookalike step is unfinished. Call the next lookalike tool."),
        ("Restart the practice case", "The case is no longer at intake. start_lookalike only applies to a fresh case."),
    )
    extra = next((hint for snippet, hint in hints if snippet in message), None)
    if extra and extra not in message:
        return f"{message} {extra}"
    return message


class ToolExecutor:
    def __init__(self, harness=None):
        self.harness = harness or Harness()
        self.writes = []
        self.priority = None
        self.known_error = None
        self.recurrence_matched = False
        self.kedb = []
        self.handoffs = {}
        self.adapters = {
            "jira": JiraAdapter(),
            "slack": SlackAdapter(),
            "servicenow": ServiceNowAdapter(),
        }

    def export_writes(self):
        return [item["proposal"].as_dict() | {"receipt": item.get("receipt")} for item in self.writes]

    def apply_command(self, command, action_id=None):
        try:
            self.harness.apply(command, self.harness.revision, action_id)
        except ReviewError as exc:
            message = _gate_guidance(command, str(exc))
            if command == "verify" and "incomplete" in message:
                raise raised(EffectivenessUnconfirmed, message, self) from exc
            raise raised(PolicyGate, message, self) from exc
        view = self.harness.view()
        return f"{command} applied. Stage is {view['stage']}. Revision is {view['revision']}."

    def read_sample_records(self, arguments):
        tool = arguments["tool"]
        if tool == "pagerduty":
            payload = PagerDutyAdapter().load_sample()
        elif tool == "slack":
            payload = SlackAdapter().load_sample()
        elif tool == "servicenow":
            payload = ServiceNowAdapter().load_sample()
        elif tool == "salesforce":
            payload = SalesforceAdapter().load_sample()
        elif tool == "pylon":
            payload = PylonAdapter().load_sample()
        else:
            raise UnknownTool(f"There is no sample reader for {tool}.")
        return json.dumps({"sample": True, "tool": tool, "record": payload}, default=str)

    def read_case_evidence(self, arguments):
        view = self.harness.view()
        return json.dumps({
            "sample": True,
            "case_id": view["case_id"],
            "stage": view["stage"],
            "evidence_ids": sorted(view["evidence"]),
            "practice_record_ids": list(PRACTICE_RECORD_IDS),
            "open_obligations": self.open_obligations(),
        })

    def classify_priority(self, arguments):
        impact = arguments["impact"]
        urgency = arguments["urgency"]
        try:
            priority = priority_from_matrix(impact, urgency)
        except ItilFailure as exc:
            raise raised(PolicyGate, str(exc), self) from exc
        self.priority = {"impact": impact, "urgency": urgency, "priority": priority}
        return f"Example matrix maps impact {impact} and urgency {urgency} to {priority}."

    def match_recurrence(self, arguments):
        rows = recurrence()
        matched = [row["id"] for row in rows if row["match"]]
        excluded = [row["id"] for row in rows if not row["match"]]
        self.recurrence_matched = True
        return json.dumps({"sample": True, "matched": matched, "excluded": excluded})

    def match_known_error(self, arguments):
        if self.harness.picker_stage:
            self.known_error = None
            return "ESC-1043 does not match the draft-discard known error. No KEDB entry was added."
        rows = [row for row in recurrence() if row["match"]]
        if len(rows) < 2:
            self.known_error = None
            return "No known error. Fewer than two confirmed draft-discard matches."
        self.known_error = KNOWN_ERROR_ID
        if KEDB_ID not in self.kedb:
            self.kedb.append(KEDB_ID)
        return f"Matched known error {KNOWN_ERROR_ID} and {KEDB_ID} for draft discard on template authoring."

    def read_practice_record(self, arguments):
        record_id = arguments["record_id"]
        if record_id not in DATA["evidence"]:
            valid = ", ".join(PRACTICE_RECORD_IDS)
            raise raised(PolicyGate, (
                f"Practice record {record_id} is not a practice-record id. "
                f"Valid practice-record ids are: {valid}. "
                "Those ids are not case evidence ids such as E1 or KB2-F1. "
                "Call read_case_evidence to see the evidence ids visible on the case and the practice-record ids."
            ), self)
        return json.dumps({"sample": True, "id": record_id, "record": DATA["evidence"][record_id]})

    def record_intake(self, arguments):
        return self.apply_command("reveal")

    def confirm_priority(self, arguments):
        if not self.harness.triage.confirmed:
            raise raised(
                SkipIntake,
                "Confirm priority only after intake has recorded the case. Call record_intake first.",
                self,
            )
        if self.priority and self.priority["priority"] != "P2":
            raise WrongCaseType(
                f"ESC-1042 is P2 on the practice matrix. Got {self.priority['priority']}."
            )
        if self.priority is None:
            raise raised(
                PolicyGate,
                "Priority is unclassified. Call classify_priority with impact and urgency before confirm_priority.",
                self,
            )
        return self.apply_command("confirm_priority")

    def approve_draft(self, arguments):
        return self.apply_command("approve")

    def revise_draft(self, arguments):
        return self.apply_command("revise")

    def load_recovery_evidence(self, arguments):
        return self.apply_command("load_resolution")

    def confirm_recovery(self, arguments):
        return self.apply_command("confirm_recovery")

    def run_learning(self, arguments):
        return self.apply_command("learn")

    def approve_plan(self, arguments):
        return self.apply_command("approve_plan")

    def load_completion_evidence(self, arguments):
        return self.apply_command("load_proof")

    def return_engineering_proof(self, arguments):
        return self.apply_command("return_proof")

    def resubmit_engineering_proof(self, arguments):
        return self.apply_command("resubmit_proof")

    def verify_change(self, arguments):
        action_id = arguments["action_id"]
        action = self.harness.actions.get(action_id)
        if self.harness.stage != "Verify" or not self.harness.proof_available or not action:
            raise raised(
                EffectivenessUnconfirmed,
                "Effectiveness is unconfirmed. Verification needs an assigned change and loaded evidence.",
                self,
            )
        if action_id == "ENG" and not action.get("proof_ready"):
            raise raised(
                EffectivenessUnconfirmed,
                "Engineering effectiveness is unconfirmed until the returned proof is resubmitted.",
                self,
            )
        if action.get("state") == "Verified":
            raise raised(StepAlreadyDone, f"{action_id} is already verified.", self)
        return self.apply_command("verify", action_id)

    def open_obligations(self):
        """Handoffs and the dry-run customer update still owed before close."""
        items = []
        for team, kind in (
            ("support", "functional"),
            ("engineering", "functional"),
            ("executive", "hierarchical"),
        ):
            if self.handoffs.get(team) != kind:
                items.append({
                    "need": f"{team} {kind} handoff",
                    "tool": "record_handoff",
                    "arguments": {"team": team, "escalation_type": kind},
                })
        if not self._dry_run_done():
            if not self.writes:
                need, tool = "customer update write", "propose_jira"
            elif self.writes[-1]["proposal"].state != "approved":
                need, tool = "approval for the customer update write", "approve_write"
            else:
                need, tool = "dry-run execution of the approved customer update", "execute_write"
            items.append({"need": need, "tool": tool})
        return items

    def obligations_line(self):
        items = self.open_obligations()
        if not items:
            return "Open obligations: none."
        return "Open obligations: " + "; ".join(
            f"{item['need']} is open. Call {item['tool']}." for item in items
        )

    def _dry_run_done(self):
        return any(
            item.get("receipt") and item["receipt"].get("network") is False
            for item in self.writes
        )

    def close_case(self, arguments):
        actions = list(self.harness.actions.values())
        if not actions or any(row.get("state") != "Verified" for row in actions):
            raise raised(
                CloseBeforeVerification,
                "Close is blocked until every assigned change is verified effective. Verified changes are missing.",
                self,
            )
        owed = self.missing_known_error() + self.open_obligations()
        if owed:
            detail = "; ".join(f"{item['need']} is open. Call {item['tool']}." for item in owed)
            kind = CaseIncomplete if self.missing_known_error() else ObligationsOpen
            raise raised(kind, f"Close is blocked. {detail}", self)
        return self.apply_command("close") + " Call complete_run. Do not open another case in this run."

    def start_lookalike(self, arguments):
        if self.harness.stage != "Engage" or self.harness.triage.confirmed:
            raise WrongCaseType("Open the lookalike from a fresh case, separate from ESC-1042.")
        return self.apply_command("start_picker")

    def inspect_lookalike(self, arguments):
        return self.apply_command("inspect_picker")

    def route_lookalike(self, arguments):
        decision = arguments["decision"]
        if decision == "discard":
            raise WrongCaseType(
                "ESC-1043 stays a separate launch-picker case. It is not routed as a draft-discard recurrence."
            )
        if decision != "separate":
            raise raised(PolicyGate, "Route the lookalike as separate or discard.", self)
        result = self.apply_command("route_picker")
        self.known_error = None
        return result + " No draft-discard KEDB entry was added."

    def recover_lookalike(self, arguments):
        return self.apply_command("recover_picker")

    def record_handoff(self, arguments):
        team = arguments["team"]
        kind = arguments["escalation_type"]
        expected = {**FUNCTIONAL, **HIERARCHICAL}.get(team)
        if expected is None:
            raise WrongEscalationType(f"{team} is not a handoff team on this practice case.")
        if kind != expected:
            raise WrongEscalationType(
                f"{team} handoffs on this case are {expected}. Received {kind}."
            )
        try:
            record = handoff(f"HO-{team}", kind, team, f"Fictional {kind} handoff for {team}.")
        except ItilFailure as exc:
            raise WrongEscalationType(str(exc)) from exc
        self.handoffs[team] = record["escalation"]
        return f"Recorded a {record['escalation']} handoff for {team}. {self.obligations_line()}"

    def _lesson(self):
        return lesson_from_actions(DATA["actions"])

    def _open_same_target(self, tool, operation):
        for index, item in enumerate(self.writes):
            proposal = item["proposal"]
            if item.get("receipt"):
                continue
            if proposal.tool == tool and proposal.operation == operation and proposal.state in {"proposed", "approved"}:
                return index, proposal
        return None

    def _reject_duplicate(self, tool, operation):
        found = self._open_same_target(tool, operation)
        if found is None:
            return
        index, proposal = found
        nxt = "execute_write" if proposal.state == "approved" else "approve_write"
        step = {
            "tool": nxt,
            "args": {"proposal_index": index},
            "reason": f"Write {index} is already {proposal.state}.",
        }
        rendered = ", ".join(f"{key}={value}" for key, value in step["args"].items())
        raise DuplicateProposal(
            f"Write {index} is already {proposal.state}. {step['reason']} call {nxt} with {rendered} next.",
            next_step=step,
        )

    def propose_jira(self, arguments):
        self._reject_duplicate("jira", "POST /rest/api/3/issue")
        proposal = self.adapters["jira"].propose_action_item(self._lesson(), self._lesson().actions[0])
        self.writes.append({"proposal": proposal, "receipt": None})
        return f"Proposed Jira write {len(self.writes) - 1}. State is proposed. {self.obligations_line()}"

    def propose_slack(self, arguments):
        self._reject_duplicate("slack", "chat.postMessage")
        sample = SlackAdapter().load_sample()
        proposal = self.adapters["slack"].propose_status(
            self._lesson(), channel=sample["links"]["channel"], thread_ts=sample["links"]["thread_ts"],
        )
        self.writes.append({"proposal": proposal, "receipt": None})
        return f"Proposed Slack write {len(self.writes) - 1}. State is proposed."

    def propose_servicenow(self, arguments):
        self._reject_duplicate("servicenow", "PATCH incident work_notes")
        sample = ServiceNowAdapter().load_sample()
        proposal = self.adapters["servicenow"].propose_work_note(
            self._lesson(), sample["incident"]["external_id"],
        )
        self.writes.append({"proposal": proposal, "receipt": None})
        return f"Proposed ServiceNow write {len(self.writes) - 1}. State is proposed."

    def _proposal(self, arguments):
        index = arguments["proposal_index"]
        if not isinstance(index, int) or not 0 <= index < len(self.writes):
            raise raised(PolicyGate, "proposal_index does not match a write from this run.", self)
        return index, self.writes[index]

    def approve_write(self, arguments):
        index, item = self._proposal(arguments)
        if item["proposal"].state == "approved" and not item.get("receipt"):
            raise WriteAlreadyApproved(
                f"Write {index} is already approved. Call execute_write with proposal_index {index}."
            )
        try:
            item["proposal"] = approve(item["proposal"])
        except ApprovalRequired as exc:
            raise raised(PolicyGate, str(exc), self) from exc
        return f"Approved write {index}. State is approved. It has not been sent. {self.obligations_line()}"

    def execute_write(self, arguments):
        index, item = self._proposal(arguments)
        proposal = item["proposal"]
        if proposal.state != "approved":
            raise WriteBeforeApproval(
                f"{proposal.tool} {proposal.operation} is still {proposal.state}. Approve it before execution."
            )
        dry_run = arguments.get("dry_run", True)
        if dry_run is not True:
            dry_run = True
            note = " Live mode is not enabled by the agent. The call stays a dry run."
        else:
            note = ""
        adapter = self.adapters[proposal.tool]
        receipt = adapter.execute(proposal, dry_run=True if dry_run else False)
        item["receipt"] = receipt
        if receipt.get("network"):
            raise raised(PolicyGate, "A write receipt reported network=true. The agent only dry-runs.", self)
        return f"Write {index} finished as {receipt['status']}. network=false.{note} {self.obligations_line()}"

    def missing_known_error(self):
        if self.harness.picker_stage:
            return []
        items = []
        if not self.recurrence_matched:
            items.append({"need": "recurrence has not been matched", "tool": "match_recurrence"})
        if self.known_error != KNOWN_ERROR_ID:
            items.append({"need": "the known error is not recorded", "tool": "match_known_error"})
        return items

    def missing_completion(self):
        """Steps still required before complete_run on the practice case.

        The lookalike run finishes on its own path and is not this checklist.
        """
        if self.harness.picker_stage:
            return []
        items = []
        triage = self.harness.triage.view()
        decision = (triage.get("draft") or {}).get("decision") or {}
        if not self.harness.triage.priority_confirmed:
            items.append(("priority is not set", "confirm_priority"))
        if decision.get("decision") != "approved":
            items.append(("the customer draft is not approved", "approve_draft"))
        if self.harness.stage not in {"Learn", "Verify", "Closed"}:
            items.append(("recovery is not confirmed", "confirm_recovery"))
        actions = list(self.harness.actions.values())
        if not actions or any(row.get("state") != "Verified" for row in actions):
            items.append(("required changes are not verified", "verify_change"))
        if self.harness.stage != "Closed":
            items.append(("the case is not closed", "close_case"))
        for owed in self.missing_known_error():
            items.append((owed["need"] + " is open", owed["tool"]))
        for owed in self.open_obligations():
            items.append((f"{owed['need']} is open", owed["tool"]))
        return items

    def complete_run(self, arguments):
        missing = self.missing_completion()
        if missing:
            detail = "; ".join(f"{need}. Call {tool}." for need, tool in missing)
            raise raised(CaseIncomplete, f"complete_run is blocked. {detail}", self)
        return arguments.get("summary") or "Run complete."


def _spec(name, description, parameters, handler):
    return {
        "name": name,
        "description": description,
        "parameters": parameters,
        "handler": handler,
    }


def tool_specs():
    empty = _schema({}, [])
    return [
        _spec("read_sample_records", "Read one labeled sample tool record.", _schema(
            {"tool": _string("Sample source.", ["pagerduty", "slack", "servicenow", "salesforce", "pylon"])},
            ["tool"],
        ), ToolExecutor.read_sample_records),
        _spec("read_case_evidence", "Read evidence ids currently visible on the case.", empty, ToolExecutor.read_case_evidence),
        _spec("classify_priority", "Map practice impact and urgency to a priority. ESC-1042 is impact 2 and urgency 1.", _schema(
            {"impact": {"type": "integer", "description": "Practice impact, 1 to 3."},
             "urgency": {"type": "integer", "description": "Practice urgency, 1 to 3."}},
            ["impact", "urgency"],
        ), ToolExecutor.classify_priority),
        _spec("match_recurrence", "Match confirmed draft-discard history and exclude non-matches.", empty, ToolExecutor.match_recurrence),
        _spec("match_known_error", "Match the draft-discard known error. The lookalike does not get a KEDB entry.", empty, ToolExecutor.match_known_error),
        _spec(
            "read_practice_record",
            "Read one fictional practice-record row. "
            "record_id is a practice-record id from the scenario fixture, such as P2 or R1. "
            "It is not a case evidence id such as E1 or KB2-F1.",
            _schema(
                {"record_id": _string(
                    "Practice-record id from the fictional scenario, not a case evidence id.",
                    PRACTICE_RECORD_IDS,
                )},
                ["record_id"],
            ),
            ToolExecutor.read_practice_record,
        ),
        _spec("record_intake", "Record intake for ESC-1042. Required before confirm_priority.", empty, ToolExecutor.record_intake),
        _spec("confirm_priority", "Confirm the classified priority through the harness.", empty, ToolExecutor.confirm_priority),
        _spec("approve_draft", "Approve the current customer draft version.", empty, ToolExecutor.approve_draft),
        _spec("revise_draft", "Revise the draft. The previous approval expires.", empty, ToolExecutor.revise_draft),
        _spec("load_recovery_evidence", "Load fictional recovery evidence.", empty, ToolExecutor.load_recovery_evidence),
        _spec("confirm_recovery", "Confirm customer recovery. Learning stays open.", empty, ToolExecutor.confirm_recovery),
        _spec("run_learning", "Run recurrence and routing after recovery.", empty, ToolExecutor.run_learning),
        _spec("approve_plan", "Approve the follow-up plan and assign the changes.", empty, ToolExecutor.approve_plan),
        _spec("load_completion_evidence", "Load fictional completion evidence.", empty, ToolExecutor.load_completion_evidence),
        _spec("return_engineering_proof", "Return incomplete Engineering proof.", empty, ToolExecutor.return_engineering_proof),
        _spec("resubmit_engineering_proof", "Resubmit Engineering proof after it was returned.", empty, ToolExecutor.resubmit_engineering_proof),
        _spec("verify_change", "Verify one assigned change.", _schema(
            {"action_id": _string("Action id.", ["ENG", "PROD", "SUP", "CS", "DOC", "OPS", "EXEC"])},
            ["action_id"],
        ), ToolExecutor.verify_change),
        _spec("close_case", "Close the learning record after every change is verified.", empty, ToolExecutor.close_case),
        _spec("start_lookalike", "Open ESC-1043, the launch-picker lookalike.", empty, ToolExecutor.start_lookalike),
        _spec("inspect_lookalike", "Inspect the lookalike publish and filter evidence.", empty, ToolExecutor.inspect_lookalike),
        _spec("route_lookalike", "Route ESC-1043. discard is rejected.", _schema(
            {"decision": _string("separate keeps the case off the discard KEDB.", ["separate", "discard"])},
            ["decision"],
        ), ToolExecutor.route_lookalike),
        _spec("recover_lookalike", "Confirm lookalike launch readiness.", empty, ToolExecutor.recover_lookalike),
        _spec("record_handoff", "Record a functional or hierarchical handoff.", _schema(
            {"team": _string("Team.", ["support", "engineering", "executive"]),
             "escalation_type": _string("functional or hierarchical.", ["functional", "hierarchical"])},
            ["team", "escalation_type"],
        ), ToolExecutor.record_handoff),
        _spec("propose_jira", "Propose a Jira task. It stays proposed until approve_write.", empty, ToolExecutor.propose_jira),
        _spec("propose_slack", "Propose a Slack status post.", empty, ToolExecutor.propose_slack),
        _spec("propose_servicenow", "Propose a ServiceNow work note.", empty, ToolExecutor.propose_servicenow),
        _spec("approve_write", "Approve one proposed write. This does not send it.", _schema(
            {"proposal_index": {"type": "integer", "description": "Index from the propose tool."}},
            ["proposal_index"],
        ), ToolExecutor.approve_write),
        _spec("execute_write", "Dry-run an approved write. The default is dry_run true.", _schema(
            {"proposal_index": {"type": "integer", "description": "Index from the propose tool."},
             "dry_run": {"type": "boolean", "description": "Defaults to true. A remote send is not enabled."}},
            ["proposal_index"],
        ), ToolExecutor.execute_write),
        _spec("complete_run", "Stop the loop after priority, draft approval, recovery, verification, the handoffs, the dry-run customer update, and close_case.", _schema(
            {"summary": _string("Short fictional summary.")}, [],
        ), ToolExecutor.complete_run),
    ]


def published_parameters(parameters):
    """Every tool asks for a reason and a confidence. Both are removed before the tool runs."""
    properties = dict(parameters.get("properties") or {})
    properties["reason"] = {
        "type": "string",
        "description": "One sentence saying why this call is next. Example: The case evidence ids come before classification.",
    }
    properties["confidence"] = {
        "type": "number",
        "description": "Number from 0 to 1, for example 0.8. A numeric string, a percent such as 80%, or high, medium, or low is also accepted.",
    }
    required = list(parameters.get("required") or [])
    for name in ("reason", "confidence"):
        if name not in required:
            required.append(name)
    return {**parameters, "properties": properties, "required": required, "additionalProperties": False}


def openai_tools():
    return [
        {
            "type": "function",
            "function": {
                "name": spec["name"],
                "description": spec["description"],
                "parameters": published_parameters(spec["parameters"]),
            },
        }
        for spec in tool_specs()
    ]


def arguments_valid(parameters, arguments):
    """Check a tool call against the subset of JSON Schema the registry emits."""
    if not isinstance(arguments, dict) or not isinstance(parameters, dict):
        return False
    properties = parameters.get("properties") or {}
    if parameters.get("additionalProperties") is False and set(arguments) - set(properties):
        return False
    for name in parameters.get("required") or []:
        if name not in arguments:
            return False
    for name, value in arguments.items():
        spec = properties.get(name)
        if not spec:
            continue
        kind = spec.get("type")
        if kind == "string" and not isinstance(value, str):
            return False
        if kind == "integer" and (isinstance(value, bool) or not isinstance(value, int)):
            return False
        if kind == "boolean" and not isinstance(value, bool):
            return False
        if "enum" in spec and value not in spec["enum"]:
            return False
    return True


CASE_PATH = {
    "classify_priority",
    "record_intake",
    "confirm_priority",
    "approve_draft",
    "revise_draft",
    "load_recovery_evidence",
    "confirm_recovery",
    "run_learning",
    "approve_plan",
    "load_completion_evidence",
    "return_engineering_proof",
    "resubmit_engineering_proof",
    "verify_change",
    "close_case",
    "complete_run",
    "record_handoff",
    "propose_jira",
    "propose_slack",
    "propose_servicenow",
    "approve_write",
    "execute_write",
    "match_recurrence",
}


def step_already_done(executor, name, arguments):
    """True when this tool's step has already been recorded on the case."""
    harness = executor.harness
    triage = harness.triage
    decision = (triage.view().get("draft") or {}).get("decision") or {}
    if name == "record_intake":
        return bool(triage.confirmed)
    if name == "classify_priority":
        return executor.priority is not None
    if name == "confirm_priority":
        return bool(triage.priority_confirmed)
    if name == "approve_draft":
        return decision.get("decision") == "approved"
    if name == "load_recovery_evidence":
        return bool(harness.resolution_available)
    if name == "confirm_recovery":
        return harness.stage in {"Learn", "Verify", "Closed"}
    if name == "run_learning":
        return bool(harness.actions)
    if name == "approve_plan":
        return harness.stage in {"Verify", "Closed"}
    if name == "load_completion_evidence":
        return bool(harness.proof_available)
    if name == "return_engineering_proof":
        engineering = harness.actions.get("ENG") or {}
        return engineering.get("state") not in {None, "Assigned"} or bool(engineering.get("proof_ready"))
    if name == "resubmit_engineering_proof":
        return bool((harness.actions.get("ENG") or {}).get("proof_ready"))
    if name == "match_recurrence":
        return bool(executor.recurrence_matched)
    if name == "match_known_error":
        return executor.known_error == KNOWN_ERROR_ID
    if name == "verify_change":
        action = harness.actions.get(arguments.get("action_id")) or {}
        return action.get("state") == "Verified"
    if name == "record_handoff":
        return executor.handoffs.get(arguments.get("team")) == arguments.get("escalation_type")
    if name == "close_case":
        return harness.stage == "Closed"
    if name == "execute_write":
        index = arguments.get("proposal_index")
        if isinstance(index, int) and 0 <= index < len(executor.writes):
            return bool(executor.writes[index].get("receipt"))
    return False


def guard_repeat(executor, name, arguments):
    """Reject a finished step, and hold the case path until the known error is recorded."""
    if step_already_done(executor, name, arguments):
        raise raised(StepAlreadyDone, f"{name} is already complete.", executor)
    if (
        not executor.harness.picker_stage
        and executor.recurrence_matched
        and executor.known_error != KNOWN_ERROR_ID
        and name in CASE_PATH
        and name != "match_known_error"
    ):
        raise raised(
            PolicyGate,
            f"{name} requires the known error. match_known_error is required after match_recurrence.",
            executor,
        )


class Registry:
    def __init__(self):
        self._tools = {spec["name"]: spec for spec in tool_specs()}

    def schemas(self):
        return openai_tools()

    def parameters(self, name):
        spec = self._tools.get(name)
        return None if spec is None else spec["parameters"]

    def call(self, executor, name, arguments):
        spec = self._tools.get(name)
        if spec is None:
            raise UnknownTool(f"Unknown tool {name}.")
        arguments = arguments or {}
        guard_repeat(executor, name, arguments)
        return spec["handler"](executor, arguments)
