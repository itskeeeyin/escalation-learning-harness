import json
import unittest

import measurement
from lesson_events import (
    ACTIVITY_TYPES, ARTIFACT_STATES, DERIVED_TYPE, EXAMPLE, HOLD_DAYS, MILESTONE_TYPES,
    STALL_DAYS, STATE_LIFECYCLE, EventMissingField, EventOutOfOrder, ExampleLabelMissing,
    UnknownEventType, UnknownTeam, load_attention,
)
from measurement import LIFECYCLE, OWNERS


def _payload():
    return json.loads(EXAMPLE.read_text(encoding="utf-8"))


class LessonEventSchemaTests(unittest.TestCase):
    def test_example_file_loads_as_labeled_example_data(self):
        loaded = load_attention()
        self.assertTrue(loaded["example"])
        self.assertEqual(loaded["label"], "example data")
        self.assertEqual(loaded["hold_days"], 30)
        self.assertEqual(loaded["stall_days"], STALL_DAYS)
        self.assertEqual(HOLD_DAYS, measurement.CONFIG["hold_days"])
        self.assertGreaterEqual(len(loaded["artifacts"]), 4)
        for artifact in loaded["artifacts"]:
            self.assertTrue(artifact.example)
            self.assertEqual(artifact.label, "example data")
            self.assertIn(artifact.state, ARTIFACT_STATES)
            self.assertIn(artifact.lifecycle, LIFECYCLE)
            for event in artifact.events:
                self.assertTrue(event.example)
                self.assertEqual(event.label, "example data")
                self.assertIn(event.team, {name for name, _blurb in OWNERS})

    def test_states_cover_the_lifecycle_without_changing_it(self):
        self.assertEqual(LIFECYCLE, ("created", "routed", "accepted", "implemented", "verified", "held"))
        covered = []
        for state in ARTIFACT_STATES:
            covered.extend(STATE_LIFECYCLE[state])
        self.assertEqual(tuple(covered), LIFECYCLE)
        self.assertNotIn("stalled", ARTIFACT_STATES)
        self.assertNotIn("Won't do", ARTIFACT_STATES)

    def test_tracks_and_the_derived_collaborator_join(self):
        self.assertEqual(len(MILESTONE_TYPES), 9)
        self.assertEqual(len(ACTIVITY_TYPES), 7)
        held = next(item for item in load_attention()["artifacts"] if item.id == "EX-ATT-1")
        joins = [event for event in held.events if event.type == DERIVED_TYPE]
        self.assertEqual(len(joins), 2)
        self.assertEqual(joins[0].actor, "Sasha Vale")
        self.assertTrue(joins[0].is_new_collaborator)
        self.assertTrue(joins[0].is_new_team)
        self.assertEqual(joins[0].track, "engagement")
        self.assertEqual(joins[1].actor, "Morgan Ibarra")
        self.assertTrue(joins[1].is_new_collaborator)
        self.assertFalse(joins[1].is_new_team)
        self.assertTrue(held.done)
        self.assertEqual(held.state, "Held")
        self.assertEqual(held.lifecycle, "held")
        self.assertFalse(held.stalled)
        self.assertFalse(held.wont_do)

    def test_stalled_and_wont_do_are_flags(self):
        by_id = {item.id: item for item in load_attention()["artifacts"]}
        waiting = by_id["EX-ATT-2"]
        self.assertTrue(waiting.stalled)
        self.assertFalse(waiting.wont_do)
        self.assertEqual(waiting.state, "In progress")
        self.assertEqual(waiting.lifecycle, "routed")
        parked = by_id["EX-ATT-3"]
        self.assertTrue(parked.wont_do)
        self.assertFalse(parked.stalled)
        self.assertFalse(parked.done)
        self.assertEqual(parked.state, "Opened")
        reopened = by_id["EX-ATT-4"]
        self.assertFalse(reopened.done)
        self.assertEqual(reopened.state, "In progress")
        self.assertTrue(any(event.type == "recurrence_detected" for event in reopened.events))
        self.assertTrue(any(
            event.type == DERIVED_TYPE and event.is_new_team and event.team == "Customer Success"
            for event in reopened.events
        ))
        functions = {event.detail["function"] for event in reopened.events if event.type == "handoff"}
        self.assertEqual(functions, {"PS", "FDEs"})

    def test_unknown_event_type(self):
        payload = _payload()
        payload["artifacts"][0]["events"][0]["type"] = "reaction"
        with self.assertRaises(UnknownEventType) as caught:
            load_attention_from(payload)
        self.assertIn("reaction", str(caught.exception))
        self.assertEqual(caught.exception.failure_class, "UnknownEventType")

    def test_derived_type_cannot_be_supplied(self):
        payload = _payload()
        payload["artifacts"][0]["events"][0]["type"] = DERIVED_TYPE
        with self.assertRaises(UnknownEventType):
            load_attention_from(payload)

    def test_missing_field(self):
        payload = _payload()
        del payload["artifacts"][0]["events"][4]["function"]
        with self.assertRaises(EventMissingField) as caught:
            load_attention_from(payload)
        self.assertIn("function", str(caught.exception))
        self.assertEqual(caught.exception.failure_class, "EventMissingField")

    def test_events_out_of_order(self):
        payload = _payload()
        payload["artifacts"][0]["events"][3]["at"] = "2026-09-01"
        with self.assertRaises(EventOutOfOrder):
            load_attention_from(payload)

    def test_done_before_evidence_is_out_of_order(self):
        payload = _payload()
        events = payload["artifacts"][0]["events"]
        evidence = next(event for event in events if event["type"] == "evidence_attached")
        events.remove(evidence)
        with self.assertRaises(EventOutOfOrder) as caught:
            load_attention_from(payload)
        self.assertIn("evidence", str(caught.exception))

    def test_unknown_team(self):
        payload = _payload()
        payload["artifacts"][2]["events"][0]["team"] = "PS"
        with self.assertRaises(UnknownTeam) as caught:
            load_attention_from(payload)
        self.assertIn("PS", str(caught.exception))
        self.assertEqual(caught.exception.failure_class, "UnknownTeam")

    def test_unlabeled_record_is_rejected(self):
        payload = _payload()
        payload["artifacts"][0]["example"] = False
        with self.assertRaises(ExampleLabelMissing):
            load_attention_from(payload)


def load_attention_from(payload):
    from pathlib import Path
    import tempfile
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "lesson-attention.example.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        return load_attention(path)


if __name__ == "__main__":
    unittest.main()
