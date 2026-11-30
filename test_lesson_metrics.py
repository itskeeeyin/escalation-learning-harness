import unittest

from lesson_events import HandoffTeamMismatch, UnknownHandoffFunction, load_attention
from lesson_metrics import (
    HANDOFF_TEAMS, AttentionConfig, AttentionConfigInvalid, AttentionInputInvalid,
    freshness, score_example,
)
from test_lesson_events import load_attention_from, _payload


class AttentionMathTests(unittest.TestCase):
    def test_freshness_is_linear_to_the_stall_line(self):
        self.assertEqual(freshness(0, 14), 100)
        self.assertEqual(freshness(7, 14), 50)
        self.assertEqual(freshness(14, 14), 0)
        self.assertEqual(freshness(48, 14), 0)

    def test_weights_and_targets_are_configurable(self):
        shifted = AttentionConfig(stall_days=60, activity_target=1, team_target=1, collaborator_target=1)
        self.assertEqual(shifted.stall_days, 60)
        with self.assertRaises(AttentionConfigInvalid) as caught:
            AttentionConfig(freshness_weight=0.5, activity_weight=0.5, engagement_weight=0.5)
        self.assertEqual(caught.exception.failure_class, "AttentionConfigInvalid")
        with self.assertRaises(AttentionConfigInvalid):
            AttentionConfig(stall_days=0)

    def test_example_golden_scores(self):
        scores = {row.artifact_id: row for row in score_example()["scores"]}
        held = scores["EX-ATT-1"]
        self.assertFalse(held.scored)
        self.assertIsNone(held.attention)
        self.assertTrue(held.done)
        self.assertFalse(held.stalled)
        self.assertEqual(held.state, "Held")

        waiting = scores["EX-ATT-2"]
        self.assertTrue(waiting.scored)
        self.assertTrue(waiting.stalled)
        self.assertFalse(waiting.done)
        self.assertEqual(waiting.days_since_milestone, 48)
        self.assertEqual(waiting.freshness, 0)
        self.assertEqual(waiting.activity_count, 1)
        self.assertEqual(waiting.activity_score, 12.5)
        self.assertEqual(waiting.team_count, 1)
        self.assertEqual(waiting.new_collaborators, 0)
        self.assertEqual(waiting.engagement_score, 10)
        self.assertEqual(waiting.attention, 6.75)

        parked = scores["EX-ATT-3"]
        self.assertTrue(parked.scored)
        self.assertFalse(parked.stalled)
        self.assertEqual(parked.attention, 6.75)
        self.assertEqual(parked.days_since_milestone, 18)
        self.assertEqual(parked.freshness, 0)

        reopened = scores["EX-ATT-4"]
        self.assertTrue(reopened.scored)
        self.assertTrue(reopened.stalled)
        self.assertFalse(reopened.done)
        self.assertEqual(reopened.days_since_milestone, 90)
        self.assertEqual(reopened.activity_count, 1)
        self.assertEqual(reopened.team_count, 2)
        self.assertEqual(reopened.new_collaborators, 1)
        self.assertEqual(reopened.activity_score, 12.5)
        self.assertEqual(reopened.engagement_score, 45)
        self.assertEqual(reopened.attention, 17.25)

    def test_a_shorter_stall_line_changes_the_example(self):
        config = AttentionConfig(stall_days=7)
        waiting = next(row for row in score_example(config)["scores"] if row.artifact_id == "EX-ATT-2")
        self.assertEqual(waiting.freshness, 0)
        self.assertTrue(waiting.stalled)
        self.assertEqual(waiting.attention, 6.75)

    def test_a_longer_stall_line_restores_freshness(self):
        config = AttentionConfig(stall_days=96)
        waiting = next(row for row in score_example(config)["scores"] if row.artifact_id == "EX-ATT-2")
        self.assertEqual(waiting.days_since_milestone, 48)
        self.assertEqual(waiting.freshness, 50)
        self.assertFalse(waiting.stalled)
        self.assertEqual(waiting.attention, 0.4 * 50 + 0.3 * 12.5 + 0.3 * 10)

    def test_missing_input(self):
        with self.assertRaises(AttentionInputInvalid) as caught:
            from lesson_metrics import score_attention
            score_attention({})
        self.assertEqual(caught.exception.failure_class, "AttentionInputInvalid")

    def test_handoff_map_is_data_and_keeps_functions(self):
        self.assertEqual(HANDOFF_TEAMS["PS"], HANDOFF_TEAMS["FDEs"])
        self.assertEqual(HANDOFF_TEAMS["Training"], "Support")
        self.assertEqual(HANDOFF_TEAMS["DC ops"], "Data center / hardware operations")
        self.assertEqual(HANDOFF_TEAMS["SAs"], "Solutions Architects")
        loaded = load_attention()
        functions = [
            event.detail["function"]
            for artifact in loaded["artifacts"]
            for event in artifact.events
            if event.type == "handoff"
        ]
        self.assertIn("PS", functions)
        self.assertIn("FDEs", functions)

    def test_unknown_function_and_mismatched_team(self):
        payload = _payload()
        payload["artifacts"][0]["events"][4]["function"] = "Finance"
        with self.assertRaises(UnknownHandoffFunction):
            load_attention_from(payload)
        payload = _payload()
        payload["artifacts"][0]["events"][4]["team"] = "Engineering"
        with self.assertRaises(HandoffTeamMismatch) as caught:
            load_attention_from(payload)
        self.assertIn("Training", str(caught.exception))
        self.assertEqual(caught.exception.failure_class, "HandoffTeamMismatch")


if __name__ == "__main__":
    unittest.main()
