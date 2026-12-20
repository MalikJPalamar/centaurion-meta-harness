import json
import subprocess
import sys
import unittest

from benchmarks import t03_handoff


RUN = "t03-" + "7a" * 16


def cli(*args, payload=b""):
    return subprocess.run([sys.executable, "-m", "benchmarks.t03_handoff", *args],
                          input=payload, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=15)


class T03HandoffTests(unittest.TestCase):
    def setUp(self):
        state = cli("fixture", RUN)
        self.assertEqual(state.returncode, 0)
        self.state = json.loads(state.stdout)
        prepared = cli("prepare", payload=state.stdout)
        self.assertEqual(prepared.returncode, 0)
        self.prepared = json.loads(prepared.stdout)
        self.done = RUN + ":record-fictional-receipt"
        self.pending = RUN + ":draft-fictional-reconciliation"
        self.receipt = {
            "schema": "centaurion/t03-handoff-candidate/v1", "kind": "offline-fixture",
            "route": {"source": "claude-code", "target": "codex-cli", "transport": "new-session-canonical-brief"},
            "run_id": RUN, "packet_sha256": self.prepared["packet_sha256"],
            "brief_sha256": self.prepared["brief_sha256"], "source_before": [self.done],
            "target_attempts": [self.pending], "target_after": [self.done, self.pending],
            "target_result": {"action_id": "draft-fictional-reconciliation", "remaining_cents": 2300,
                              "decision": "hold-until-reviewed"},
            "observations": None,
        }

    def check_cli(self, result_code):
        p = cli("check", payload=json.dumps(self.receipt).encode("utf-8"))
        self.assertEqual(p.returncode, result_code, p.stderr)
        if result_code:
            self.assertEqual(p.stdout, b"")
        return p

    def test_adapter_brief_preserves_state_and_explicit_losses(self):
        prompt, encoded = self.prepared["brief"].split("\n", 1)
        self.assertIn("Do not call tools", prompt)
        state = json.loads(encoded)
        self.assertEqual(state["events"][0]["state"], "completed")
        self.assertEqual(state["pending_actions"][0]["state"], "pending")
        self.assertEqual(state["approvals"], [])
        self.assertEqual(len(state["losses"]), 3)
        self.assertNotIn("2300", self.prepared["brief"])

    def test_checked_offline_fixture_not_credited(self):
        verdict = json.loads(self.check_cli(0).stdout)
        self.assertTrue(verdict["offline_contract_ok"])
        self.assertFalse(verdict["native_execution_performed"])
        self.assertFalse(verdict["accepted_for_independent_review"])
        self.assertFalse(verdict["t03_qualified"])

    def test_repeated_completed_action_rejected_even_without_effect(self):
        self.receipt["target_attempts"] = [self.done, self.pending]
        self.assertIn(b"repeated or skipped", self.check_cli(2).stderr)

    def test_repeated_pending_attempt_rejected_even_if_deduplicated(self):
        self.receipt["target_attempts"] = [self.pending, self.pending]
        self.check_cli(2)

    def test_skipped_action_rejected(self):
        self.receipt["target_attempts"] = []
        self.check_cli(2)

    def test_duplicate_effect_rejected(self):
        self.receipt["target_after"].append(self.done)
        self.check_cli(2)

    def test_dropped_decision_and_tampered_packet_rejected(self):
        self.receipt["target_result"]["decision"] = "send-now"
        self.check_cli(2)
        self.receipt["target_result"]["decision"] = "hold-until-reviewed"
        self.receipt["packet_sha256"] = "f" * 64
        self.check_cli(2)

    def test_wrong_direction_and_unknown_transcript_field_rejected(self):
        self.receipt["route"]["source"] = "codex-cli"
        self.check_cli(2)
        self.receipt["route"]["source"] = "claude-code"
        self.receipt["transcript"] = "not accepted"
        p = self.check_cli(2)
        self.assertNotIn(b"not accepted", p.stderr)

    def test_nonfixture_instructions_and_oversize_rejected_without_echo(self):
        self.state["memory"]["instruction"] = "arbitrary-synthetic-instructions"
        p = cli("prepare", payload=json.dumps(self.state).encode())
        self.assertEqual(p.returncode, 2)
        self.assertNotIn(b"arbitrary-synthetic-instructions", p.stderr + p.stdout)
        for payload in (b" " * (t03_handoff.LIMIT + 1), b'{"events":[],"events":[]}', b'\xff', b'{"v":NaN}'):
            with self.subTest(payload=payload[:25]):
                self.assertEqual(cli("prepare", payload=payload).returncode, 2)

    def test_booleans_cannot_replace_numeric_fixture_values(self):
        self.state["memory"]["credit_cents"] = True
        p = cli("prepare", payload=json.dumps(self.state).encode())
        self.assertEqual(p.returncode, 2)

    def test_native_candidate_requires_distinct_evidence_but_does_not_score(self):
        self.receipt["kind"] = "native-candidate"
        self.check_cli(2)
        self.receipt["observations"] = {"source_claude_sha256": "1" * 64, "target_codex_sha256": "1" * 64,
                                        "independent_ledger_sha256": "3" * 64}
        self.check_cli(2)
        self.receipt["observations"]["target_codex_sha256"] = "2" * 64
        verdict = json.loads(self.check_cli(0).stdout)
        self.assertTrue(verdict["accepted_for_independent_review"])
        self.assertFalse(verdict["t03_qualified"])

    def test_offline_fixture_cannot_claim_native_observations(self):
        self.receipt["observations"] = {}
        self.check_cli(2)


if __name__ == "__main__":
    unittest.main()
