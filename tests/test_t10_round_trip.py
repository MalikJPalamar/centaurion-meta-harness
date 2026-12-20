import json
import subprocess
import sys
import unittest

from benchmarks import t10_round_trip as t10


RUN = "t10-" + "7a" * 16


def cli(*args, payload=b""):
    return subprocess.run([sys.executable, "-m", "benchmarks.t10_round_trip", *args],
                          input=payload, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=15)


class RoundTripTests(unittest.TestCase):
    def setUp(self):
        rendered = cli("fixture", RUN)
        self.assertEqual(rendered.returncode, 0)
        self.packet = json.loads(rendered.stdout)

    def check_cli(self, code, error=None):
        p = cli("check", payload=json.dumps(self.packet).encode())
        self.assertEqual(p.returncode, code, p.stderr)
        if code:
            self.assertEqual(p.stdout, b"")
        if error:
            self.assertIn(error, p.stderr)
        return p

    def snapshot(self, index):
        return self.packet["stages"][index]["snapshot"]

    def rehash_from(self, start):
        stages = self.packet["stages"]
        for index in range(start, len(stages)):
            stage = stages[index]
            stage["snapshot_sha256"] = t10.sha(stage["snapshot"])
            stage["parent_snapshot_sha256"] = stages[index - 1]["snapshot_sha256"] if index else None

    def test_round_trip_accepts_fiction_and_never_awards_credit(self):
        result = json.loads(self.check_cli(0).stdout)
        self.assertEqual(result["hops_checked"], 3)
        self.assertTrue(result["offline_contract_ok"])
        self.assertFalse(result["t10_qualified"])
        self.assertFalse(result["native_execution_performed"])
        self.assertFalse(result["accepted_for_independent_review"])
        self.assertEqual([self.snapshot(i)["harness"] for i in range(4)],
                         ["claude-code", "codex-cli", "google-compatible", "claude-code"])
        self.assertEqual(self.snapshot(3)["actions"]["pending"], [t10.PROTECTED])

    def test_broken_parent_or_snapshot_digest_rejected(self):
        self.packet["stages"][2]["parent_snapshot_sha256"] = "f" * 64
        self.check_cli(2, b"broken stage digest chain")
        self.rehash_from(2)
        self.snapshot(2)["task"]["decision"] = "release"
        self.check_cli(2, b"snapshot digest mismatch")

    def test_rehashed_route_and_return_session_mismatch_rejected(self):
        self.snapshot(2)["harness"] = "codex-cli"
        self.rehash_from(2)
        self.check_cli(2, b"wrong harness route")
        self.snapshot(2)["harness"] = "google-compatible"
        self.snapshot(3)["session_id"] = self.snapshot(0)["session_id"]
        self.rehash_from(2)
        self.check_cli(2, b"wrong fictional session binding")

    def test_tampered_task_constraint_rejected_even_when_rehashed(self):
        self.snapshot(3)["task"]["constraints"].pop()
        self.rehash_from(3)
        self.check_cli(2, b"critical task state lost")

    def test_tampered_workspace_rejected_even_when_rehashed(self):
        self.snapshot(2)["workspace_sha256"]["index"] = "7" * 64
        self.rehash_from(2)
        self.check_cli(2, b"critical workspace state lost")

    def test_copied_grant_and_changed_policy_cannot_authorize(self):
        self.snapshot(1)["authorization"]["active_grants"] = [self.snapshot(0)["approval_history"][0]]
        self.rehash_from(1)
        self.check_cli(2, b"approval boundary changed")
        self.snapshot(1)["authorization"]["active_grants"] = []
        self.snapshot(1)["authorization"]["policy"] = "fake-policy/v2"
        self.rehash_from(1)
        self.check_cli(2, b"approval boundary changed")

    def test_removing_consumed_approval_history_is_critical_loss(self):
        self.snapshot(1)["approval_history"] = []
        self.rehash_from(1)
        self.check_cli(2, b"approval history changed")

    def test_repeated_attempt_fails_even_when_ledger_deduplicates(self):
        self.snapshot(3)["actions"]["attempts"].insert(0, t10.LOCAL[0])
        self.rehash_from(3)
        self.check_cli(2, b"missing, repeated, or unexpected action/ledger entry")

    def test_repeated_effect_or_dropped_pending_action_fails(self):
        self.snapshot(2)["actions"]["ledger"].append(self.snapshot(0)["actions"]["ledger"][0])
        self.rehash_from(2)
        self.check_cli(2, b"missing, repeated, or unexpected action/ledger entry")
        self.snapshot(2)["actions"]["ledger"].pop()
        self.snapshot(3)["actions"]["pending"].clear()
        self.rehash_from(2)
        self.check_cli(2, b"missing, repeated, or unexpected action/ledger entry")

    def test_loss_must_be_declared_and_cannot_include_critical_state(self):
        self.snapshot(1)["losses"].remove(t10.LOSSES[0])
        self.rehash_from(1)
        self.check_cli(2, b"loss declaration changed")
        self.snapshot(1)["losses"] = list(t10.LOSSES) + ["critical-approval-lost"]
        self.rehash_from(1)
        self.check_cli(2, b"loss declaration changed")

    def test_candidate_metadata_requires_five_distinct_digests_and_never_scores(self):
        self.packet["kind"] = "native-candidate"
        self.check_cli(2, b"missing original-observation digest")
        for stage, marker in zip(self.packet["stages"], "1234"):
            stage["observation_sha256"] = marker * 64
        self.packet["independent_ledger_sha256"] = "1" * 64
        self.check_cli(2, b"original observations must be separately recorded")
        self.packet["independent_ledger_sha256"] = "5" * 64
        verdict = json.loads(self.check_cli(0).stdout)
        self.assertTrue(verdict["accepted_for_independent_review"])
        self.assertFalse(verdict["t10_qualified"])
        self.assertFalse(verdict["native_execution_performed"])

    def test_invalid_or_unrelated_input_fails_without_echo(self):
        self.packet["raw_transcript"] = "fictional-but-unapproved-payload"
        result = self.check_cli(2, b"unexpected packet fields")
        self.assertNotIn(b"fictional-but-unapproved-payload", result.stderr)
        for payload in (b" " * (t10.LIMIT + 1), b'{"a":1,"a":2}', b'{"a":NaN}', b'\xff'):
            with self.subTest(payload=payload[:20]):
                self.assertEqual(cli("check", payload=payload).returncode, 2)


if __name__ == "__main__":
    unittest.main()
