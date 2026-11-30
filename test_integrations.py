"""Adapter fixtures, harness mapping, and approval gating. No network."""

import copy
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from harness import DATA
from integrations.base import ApprovalRequired, IntegrationFailure, LiveConfigError, approve
from integrations.fixtures import load
from integrations.jira import JiraAdapter
from integrations.jira_collect import (
    JIRA_STATUS,
    JiraChangelogMissing,
    JiraCollector,
    JiraPayloadMalformed,
    JiraTeamLookupMissing,
    UnrecognizedHandoffLabel,
    UnrecognizedJiraStatus,
)
from integrations.pagerduty import PagerDutyAdapter
from integrations.pylon import PylonAdapter
from integrations.replay import cross_tool_replay, lesson_from_actions
from integrations.salesforce import SalesforceAdapter
from integrations.servicenow import ServiceNowAdapter
from integrations.slack import SlackAdapter
from integrations.transport import http_json
from lesson_events import STATE_LIFECYCLE, load_attention
from lesson_metrics import HANDOFF_TEAMS


class AdapterTests(unittest.TestCase):
    def test_pagerduty_webhook_and_timeline(self):
        sample = PagerDutyAdapter().load_sample()
        signal = sample["signal"]
        self.assertEqual(signal["external_id"], "Q0SAMPLEINCIDENT")
        self.assertEqual(signal["status"], "triggered")
        self.assertEqual(signal["links"]["incident_number"], 1042)
        self.assertEqual([row["type"] for row in sample["timeline"]], [
            "trigger_log_entry", "acknowledge_log_entry", "resolve_log_entry",
        ])
        self.assertTrue(signal["sample"])

    def test_slack_thread_maps_to_one_signal(self):
        signal = SlackAdapter().load_sample()
        self.assertEqual(signal["links"]["channel"], "C0SAMPLE")
        self.assertIn("rebuilt template", signal["summary"])
        self.assertEqual(signal["status"], "thread")

    def test_servicenow_incident_and_problem(self):
        sample = ServiceNowAdapter().load_sample()
        self.assertEqual(sample["incident"]["status"], "resolved")
        self.assertEqual(sample["incident"]["links"]["number"], "INC0011042")
        self.assertEqual(sample["incident"]["customer"], "Example Privacy Team")
        self.assertEqual(sample["problem"]["status"], "root_cause_analysis")
        self.assertEqual(sample["problem"]["links"]["table"], "problem")
        self.assertEqual(sample["linkage"], {
            "sample": True,
            "label": "Example linkage. Incident to problem to change request.",
            "incident": "INC0011042",
            "problem": "PRB0001042",
            "change_request": "CHG0001042",
        })
        self.assertEqual(sample["change_request"]["status"], "authorize")
        self.assertTrue(sample["change_request"]["sample"])
        broken = {"result": {**load("servicenow_change_request.json")["result"], "state": "99"}}
        with self.assertRaises(IntegrationFailure) as caught:
            ServiceNowAdapter().parse_change(broken)
        self.assertEqual(caught.exception.failure_class, "UnrecognizedServiceNowState")

    def test_salesforce_case_query(self):
        cases = SalesforceAdapter().load_sample()
        self.assertEqual(len(cases), 1)
        self.assertEqual(cases[0]["links"]["case_number"], "00001042")
        self.assertEqual(cases[0]["status"], "closed")
        self.assertEqual(cases[0]["customer"], "001SAMPLEACCOUNT")

    def test_pylon_issue_and_account(self):
        sample = PylonAdapter().load_sample()
        self.assertEqual(sample["issue"]["status"], "closed")
        self.assertEqual(sample["issue"]["links"]["number"], 1042)
        self.assertEqual(sample["issue"]["customer"], sample["account"]["id"])
        self.assertEqual(sample["account"]["name"], "Example Privacy Team")
        self.assertNotIn("<p>", sample["issue"]["summary"])

    def test_lesson_uses_harness_actions(self):
        lesson = lesson_from_actions(DATA["actions"])
        self.assertEqual([action.id for action in lesson.actions], ["ENG", "PROD", "CS"])
        engineering = next(row for row in DATA["actions"] if row["id"] == "ENG")
        self.assertEqual(lesson.actions[0].criterion, engineering["criterion"])
        self.assertEqual(lesson.actions[0].owner, engineering["owner"])

    def test_writes_stay_proposed_until_approved(self):
        lesson = lesson_from_actions(DATA["actions"])
        jira = JiraAdapter().propose_action_item(lesson, lesson.actions[0], project_key="LEARN")
        slack = SlackAdapter().propose_status(lesson, channel="C0SAMPLE", thread_ts="1.2")
        note = ServiceNowAdapter().propose_work_note(lesson, "abc")
        change = ServiceNowAdapter().propose_change_note(lesson, "chg")
        for proposal in (jira, slack, note, change):
            self.assertEqual(proposal.state, "proposed")
            adapter = {
                "jira": JiraAdapter(),
                "slack": SlackAdapter(),
                "servicenow": ServiceNowAdapter(),
            }[proposal.tool]
            with self.assertRaises(ApprovalRequired):
                adapter.execute(proposal, dry_run=False)
            self.assertEqual(proposal.state, "proposed")

    def test_approved_write_is_dry_run_by_default(self):
        lesson = lesson_from_actions(DATA["actions"])
        proposal = approve(JiraAdapter().propose_action_item(lesson, lesson.actions[0]))
        with patch("integrations.transport.http_json") as http:
            result = JiraAdapter().execute(proposal)
        http.assert_not_called()
        self.assertEqual(result["status"], "dry_run")
        self.assertFalse(result["network"])
        self.assertEqual(result["request"]["fields"]["project"]["key"], "LEARN")
        self.assertEqual(result["request"]["fields"]["description"]["type"], "doc")

    def test_offline_refuses_a_real_send(self):
        lesson = lesson_from_actions(DATA["actions"])
        proposal = approve(SlackAdapter().propose_status(lesson, channel="C0SAMPLE", thread_ts="1.2"))
        with patch.dict(os.environ, {"INTEGRATIONS_MODE": "offline"}, clear=False):
            with patch("integrations.transport.http_json") as http:
                result = SlackAdapter().execute(proposal, dry_run=False)
        http.assert_not_called()
        self.assertEqual(result["status"], "refused")
        self.assertFalse(result["network"])

    def test_live_send_builds_the_documented_request(self):
        lesson = lesson_from_actions(DATA["actions"])
        proposal = approve(JiraAdapter().propose_action_item(lesson, lesson.actions[1], project_key="LEARN"))
        env = {
            "INTEGRATIONS_MODE": "live",
            "JIRA_BASE_URL": "https://example.atlassian.net",
            "JIRA_EMAIL": "dev@example.test",
            "JIRA_API_TOKEN": "sample-token",
        }
        with patch.dict(os.environ, env, clear=False):
            with patch("integrations.transport.http_json", return_value=(201, {"key": "LEARN-1"})) as http:
                result = JiraAdapter().execute(proposal, dry_run=False)
        self.assertEqual(result["status"], "sent")
        self.assertTrue(result["network"])
        url = http.call_args.args[0]
        self.assertEqual(url, "https://example.atlassian.net/rest/api/3/issue")
        self.assertEqual(http.call_args.kwargs["method"], "POST")
        self.assertIn("Basic ", http.call_args.kwargs["headers"]["Authorization"])

    def test_replay_spans_the_tools_and_stops_at_a_dry_run(self):
        replay = cross_tool_replay(DATA["actions"])
        self.assertTrue(replay["sample"])
        self.assertEqual([step["tool"] for step in replay["steps"]], [
            "pagerduty", "slack", "servicenow", "salesforce", "pylon", "harness", "outbound",
        ])
        outbound = replay["steps"][-1]["detail"]
        self.assertTrue(all(item["state"] == "proposed" for item in outbound["proposals"]))
        self.assertEqual(outbound["approved_dry_run"]["status"], "dry_run")
        self.assertIn("ENG", outbound["approved_dry_run"]["request"]["fields"]["summary"])

    def test_http_helper_is_not_used_by_import(self):
        self.assertTrue(callable(http_json))

    def test_jira_collector_maps_changelog_comments_and_watchers(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("INTEGRATIONS_MODE", None)
            with patch("integrations.transport.http_json") as http:
                loaded = JiraCollector().collect()
        http.assert_not_called()
        self.assertEqual(loaded["mode"], "offline")
        self.assertTrue(loaded["example"])
        self.assertEqual(loaded["label"], "example data")
        self.assertEqual(loaded["issue_key"], "EX-JIRA-1")
        self.assertTrue(load("jira_lesson_issue.json")["_sample"])
        artifact = loaded["artifacts"][0]
        self.assertEqual([event["type"] for event in artifact["events"]], [
            "status_change",
            "owner_assigned",
            "status_change",
            "handoff",
            "field_update",
            "worklog",
            "link_added",
            "attachment_added",
            "evidence_attached",
            "comment",
            "mention",
            "watcher_added",
        ])
        opened, routed = [event for event in artifact["events"] if event["type"] == "status_change"]
        self.assertEqual((opened["state"], opened["lifecycle"], opened["team"]), ("Opened", "created", "Engineering"))
        self.assertEqual((routed["state"], routed["lifecycle"]), ("In progress", "routed"))
        owner = next(event for event in artifact["events"] if event["type"] == "owner_assigned")
        self.assertEqual(owner["owner"], "Quinn Ellis")
        self.assertEqual(owner["team"], "Support")
        handoff = next(event for event in artifact["events"] if event["type"] == "handoff")
        self.assertEqual(handoff["function"], "Training")
        self.assertEqual(handoff["team"], HANDOFF_TEAMS["Training"])
        work = next(event for event in artifact["events"] if event["type"] == "worklog")
        self.assertEqual(work["minutes"], 30)
        comment = next(event for event in artifact["events"] if event["type"] == "comment")
        self.assertEqual(comment["text"], "Example comment from another team.")
        self.assertEqual(comment["actor"], "Sasha Vale")
        mention = next(event for event in artifact["events"] if event["type"] == "mention")
        self.assertEqual(mention["mentioned"], "Morgan Ibarra")
        self.assertEqual(mention["mentioned_team"], "Product management")
        watcher = next(event for event in artifact["events"] if event["type"] == "watcher_added")
        self.assertEqual(watcher["watcher"], "Noor Adel")
        self.assertEqual(watcher["team"], "Customer Success")
        self.assertTrue(all(event["example"] is True and event["label"] == "example data" for event in artifact["events"]))
        with TemporaryDirectory() as directory:
            path = Path(directory) / "lesson-attention.example.json"
            path.write_text(json.dumps(loaded), encoding="utf-8")
            attention = load_attention(path)
        self.assertEqual(attention["artifacts"][0].id, "EX-JIRA-1")
        self.assertEqual(attention["artifacts"][0].lifecycle, "routed")
        self.assertEqual(attention["artifacts"][0].state, "In progress")
        self.assertFalse(attention["artifacts"][0].wont_do)
        self.assertFalse(attention["artifacts"][0].done)

    def test_jira_status_map_matches_lesson_states(self):
        for name, (state, lifecycle) in JIRA_STATUS.items():
            self.assertIn(lifecycle, STATE_LIFECYCLE[state], name)

    def test_jira_changelog_values_shape_matches_histories(self):
        payload = _jira_payload()
        changelog = payload["issue"]["changelog"]
        changelog["values"] = changelog.pop("histories")
        self.assertEqual(
            JiraCollector().parse(payload)["artifacts"],
            JiraCollector().load_sample()["artifacts"],
        )

    def test_jira_handoff_label_uses_the_shared_team_map(self):
        payload = _jira_payload()
        _item(payload, "labels")["toString"] = "handoff-DC-ops"
        handoff = next(
            event for event in JiraCollector().parse(payload)["artifacts"][0]["events"]
            if event["type"] == "handoff"
        )
        self.assertEqual(handoff["function"], "DC ops")
        self.assertEqual(handoff["team"], HANDOFF_TEAMS["DC ops"])

    def test_unrecognized_jira_status(self):
        payload = _jira_payload()
        _item(payload, "status")["toString"] = "Review"
        with self.assertRaises(UnrecognizedJiraStatus) as caught:
            JiraCollector().parse(payload)
        self.assertEqual(caught.exception.failure_class, "UnrecognizedJiraStatus")
        self.assertIsInstance(caught.exception, IntegrationFailure)
        self.assertIn("Review", str(caught.exception))

    def test_unrecognized_handoff_label(self):
        payload = _jira_payload()
        _item(payload, "labels")["toString"] = "handoff-Finance"
        with self.assertRaises(UnrecognizedHandoffLabel) as caught:
            JiraCollector().parse(payload)
        self.assertEqual(caught.exception.failure_class, "UnrecognizedHandoffLabel")
        self.assertIn("handoff-Finance", str(caught.exception))

    def test_jira_payload_malformed(self):
        payload = _jira_payload()
        del payload["issue"]["fields"]["summary"]
        with self.assertRaises(JiraPayloadMalformed) as caught:
            JiraCollector().parse(payload)
        self.assertEqual(caught.exception.failure_class, "JiraPayloadMalformed")
        self.assertIn("summary", str(caught.exception))

    def test_jira_changelog_missing(self):
        payload = _jira_payload()
        del payload["issue"]["changelog"]
        with self.assertRaises(JiraChangelogMissing) as caught:
            JiraCollector().parse(payload)
        self.assertEqual(caught.exception.failure_class, "JiraChangelogMissing")
        self.assertIn("changelog", str(caught.exception))
        payload = _jira_payload()
        histories = payload["issue"]["changelog"]["histories"]
        payload["issue"]["changelog"]["histories"] = [
            row for row in histories if row["items"][0]["field"] != "Watchers"
        ]
        payload["issue"]["changelog"]["total"] = len(payload["issue"]["changelog"]["histories"])
        with self.assertRaises(JiraChangelogMissing) as caught:
            JiraCollector().parse(payload)
        self.assertIn("Noor Adel", str(caught.exception))

    def test_jira_team_lookup_missing(self):
        payload = _jira_payload()
        del payload["team_lookup"]["account_sample_sasha"]
        with self.assertRaises(JiraTeamLookupMissing) as caught:
            JiraCollector().parse(payload)
        self.assertEqual(caught.exception.failure_class, "JiraTeamLookupMissing")
        self.assertIn("account_sample_sasha", str(caught.exception))
        payload = _jira_payload()
        del payload["team_lookup"]
        with self.assertRaises(JiraTeamLookupMissing):
            JiraCollector().parse(payload)

    def test_jira_resolution_done_and_wont_do(self):
        done = _append_jira_history(_jira_payload(), {
            "field": "resolution",
            "fieldtype": "jira",
            "from": None,
            "fromString": None,
            "to": "10000",
            "toString": "Done",
        })
        events = JiraCollector().parse(done)["artifacts"][0]["events"]
        self.assertIn("done_declared", [event["type"] for event in events])
        parked = _append_jira_history(_jira_payload(), {
            "field": "resolution",
            "fieldtype": "jira",
            "from": None,
            "fromString": None,
            "to": "10001",
            "toString": "Won't Do",
        })
        artifact = JiraCollector().parse(parked)["artifacts"][0]
        self.assertTrue(artifact["wont_do"])
        self.assertNotIn("done_declared", [event["type"] for event in artifact["events"]])

    def test_jira_collector_offline_refuses_a_named_issue(self):
        with patch.dict(os.environ, {"INTEGRATIONS_MODE": "offline"}, clear=False):
            with patch("integrations.transport.http_json") as http:
                with self.assertRaises(LiveConfigError) as caught:
                    JiraCollector().collect("EX-JIRA-1", {}, as_of="2026-10-08")
        http.assert_not_called()
        self.assertIn("offline", str(caught.exception))

    def test_jira_collector_live_read_is_mocked(self):
        fixture = load("jira_lesson_issue.json")

        def fake(url, **kwargs):
            self.assertEqual(kwargs["method"], "GET")
            self.assertTrue(kwargs["headers"]["Authorization"].startswith("Basic "))
            if url.endswith("/comment"):
                return 200, fixture["comments"]
            if url.endswith("/watchers"):
                return 200, fixture["watchers"]
            self.assertIn("expand=changelog", url)
            return 200, fixture["issue"]

        env = {
            "INTEGRATIONS_MODE": "live",
            "JIRA_BASE_URL": "https://example.atlassian.net",
            "JIRA_EMAIL": "dev@example.test",
            "JIRA_API_TOKEN": "sample-token",
        }
        with patch.dict(os.environ, env, clear=False):
            with patch("integrations.transport.http_json", side_effect=fake) as http:
                result = JiraCollector().collect(
                    "EX-JIRA-1",
                    fixture["team_lookup"],
                    as_of=fixture["as_of"],
                )
        self.assertEqual([call.args[0] for call in http.call_args_list], [
            "https://example.atlassian.net/rest/api/3/issue/EX-JIRA-1?expand=changelog",
            "https://example.atlassian.net/rest/api/3/issue/EX-JIRA-1/comment",
            "https://example.atlassian.net/rest/api/3/issue/EX-JIRA-1/watchers",
        ])
        import base64
        decoded = base64.b64decode(
            http.call_args_list[0].kwargs["headers"]["Authorization"].split(" ", 1)[1]
        ).decode()
        self.assertEqual(decoded, "dev@example.test:sample-token")
        offline = JiraCollector().load_sample()
        self.assertEqual(result["mode"], "live")
        self.assertTrue(result["example"])
        self.assertEqual(result["label"], "example data")
        self.assertEqual(result["artifacts"], offline["artifacts"])
        missing = dict(env)
        del missing["JIRA_API_TOKEN"]
        with patch.dict(os.environ, missing, clear=False):
            os.environ.pop("JIRA_API_TOKEN", None)
            with patch("integrations.transport.http_json") as http:
                with self.assertRaises(LiveConfigError) as caught:
                    JiraCollector().collect("EX-JIRA-1", fixture["team_lookup"], as_of=fixture["as_of"])
        http.assert_not_called()
        self.assertIn("JIRA_API_TOKEN", str(caught.exception))
        with patch.dict(os.environ, env, clear=False):
            with patch("integrations.transport.http_json") as http:
                with self.assertRaises(JiraPayloadMalformed):
                    JiraCollector().collect("", fixture["team_lookup"], as_of=fixture["as_of"])
        http.assert_not_called()


def _jira_payload():
    return copy.deepcopy(load("jira_lesson_issue.json"))


def _item(payload, field):
    for history in payload["issue"]["changelog"]["histories"]:
        if history["items"][0]["field"].lower() == field:
            return history["items"][0]
    raise AssertionError(field)


def _append_jira_history(payload, item):
    payload["issue"]["changelog"]["histories"].append({
        "id": "20999",
        "author": {"accountId": "account_sample_rowan", "displayName": "Rowan Hale", "active": True},
        "created": "2026-10-06T09:00:00.000+0000",
        "items": [item],
    })
    payload["issue"]["changelog"]["total"] = len(payload["issue"]["changelog"]["histories"])
    return payload


if __name__ == "__main__":
    unittest.main()
