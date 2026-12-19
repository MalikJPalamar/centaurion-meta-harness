"""Contract tests; a separate live test runs production adapters and fixture engines."""
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from centaurion.policy_gate import PolicyDecision, RestoreApproval, RestoreRequest
from centaurion.replay_journal import JournalDenied, initialize_journal, read_audit
from centaurion.restore_gate import RestoreDenied, restore_handoff
from centaurion.workspace_fixture import capture


class RestoreGateContractTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        artifact = home / "fixture.json"
        capture(artifact)
        self.bytes = artifact.read_bytes()
        digest = sha256(self.bytes).hexdigest()
        req = RestoreRequest("fixture", "restore", "synthetic", digest, "fixture-event")
        self.gate = Mock()
        self.gate.evaluate.return_value = PolicyDecision(True, "allow", "c" * 64, {"cedar": "allow", "opa": "allow"})
        self.dest = home / "restored"
        self.journal = home / "private.sqlite"
        initialize_journal(self.journal)
        self.params = dict(
            artifact=artifact,
            statement=home / "statement.json",
            signature_bundle=home / "bundle.json",
            destination=self.dest,
            journal=self.journal,
            cosign=home / "cosign",
            trusted_key=home / "synthetic.pub",
            trusted_key_sha256="b" * 64,
            policy_gate=self.gate,
            approval=RestoreApproval(req, datetime.now(timezone.utc) + timedelta(minutes=5), "fixture-approval"),
            expected_policy_version="c" * 64,
            parent_statement_sha256=None,
        )

    def verify(self, *args, **kwargs):
        return SimpleNamespace(
            context=kwargs["expected"],
            artifact_bytes=self.bytes,
            artifact_sha256=sha256(self.bytes).hexdigest(),
            statement_sha256="d" * 64,
        )

    def test_allowed_then_replay_later_denied(self):
        with patch("centaurion.restore_gate.verify_handoff", side_effect=self.verify):
            _, checks = restore_handoff(**self.params)
            self.assertEqual(len(checks), 6)
            self.assertTrue(all(checks.values()))
            second = self.dest.with_name("second-dest")
            with self.assertRaises(JournalDenied):
                restore_handoff(**dict(self.params, destination=second))
            self.assertFalse(second.exists())
        history = read_audit(self.journal)
        self.assertEqual([x["stage"] for x in history],
                         ["authorized_dispatch", "restore_verified", "reservation_denied"])
        self.assertEqual(history[0]["approval_id"], "fixture-approval")
        self.assertEqual(history[0]["authorization"]["statement_sha256"], "d" * 64)
        self.assertEqual(read_audit(self.journal, after=1, limit=1), history[1:2])

    def test_denial_creates_no_workspace_and_consumes_nothing(self):
        with patch("centaurion.restore_gate.verify_handoff", side_effect=self.verify):
            self.gate.evaluate.return_value = PolicyDecision(False, "policy_denied")
            with self.assertRaises(RestoreDenied):
                restore_handoff(**self.params)
            self.assertFalse(self.dest.exists())
            self.gate.evaluate.return_value = PolicyDecision(True, "allow", "c" * 64, {"cedar": "allow", "opa": "allow"})
            restore_handoff(**self.params)

    def test_signature_failure_reaches_neither_policy_nor_restore(self):
        with patch("centaurion.restore_gate.verify_handoff", side_effect=ValueError("test denial")):
            with self.assertRaises(ValueError):
                restore_handoff(**self.params)
        self.gate.evaluate.assert_not_called()
        self.assertFalse(self.dest.exists())

    def test_wrong_approved_digest_reaches_neither_policy_nor_restore(self):
        approval = self.params["approval"]
        mismatched = replace(approval, request=replace(approval.request, artifact_sha256="0" * 64))
        with patch("centaurion.restore_gate.verify_handoff", side_effect=self.verify):
            with self.assertRaises(RestoreDenied):
                restore_handoff(**dict(self.params, approval=mismatched))
        self.gate.evaluate.assert_not_called()
        self.assertFalse(self.dest.exists())

    def test_restore_failure_does_not_release_used_approval(self):
        with patch("centaurion.restore_gate.verify_handoff", side_effect=self.verify):
            with patch("centaurion.restore_gate.restore_verified_fixture", side_effect=OSError("test stop")):
                with self.assertRaises(OSError):
                    restore_handoff(**self.params)
            with self.assertRaises(JournalDenied):
                restore_handoff(**self.params)
        self.assertFalse(self.dest.exists())

    def test_incomplete_engine_evidence_never_dispatches(self):
        with patch("centaurion.restore_gate.verify_handoff", side_effect=self.verify):
            self.gate.evaluate.return_value = PolicyDecision(True, "allow", "c" * 64)
            with self.assertRaises(RestoreDenied):
                restore_handoff(**self.params)
        self.assertFalse(self.dest.exists())
        self.assertEqual([r["stage"] for r in read_audit(self.journal)], ["policy_denied"])

    def test_no_audit_database_fails_closed_before_dispatch(self):
        with patch("centaurion.restore_gate.verify_handoff", side_effect=self.verify):
            with self.assertRaises(JournalDenied):
                restore_handoff(**dict(self.params, journal=self.journal.with_name("missing.sqlite")))
        self.assertFalse(self.dest.exists())

    def test_missed_terminal_write_is_unknown_and_cannot_replay(self):
        with patch("centaurion.restore_gate.verify_handoff", side_effect=self.verify):
            with patch("centaurion.restore_gate.record_outcome", side_effect=JournalDenied("test stop")):
                with self.assertRaises(JournalDenied):
                    restore_handoff(**self.params)
            self.assertTrue(self.dest.exists())
            self.assertEqual([x["stage"] for x in read_audit(self.journal)], ["authorized_dispatch"])
            with self.assertRaises(JournalDenied):
                restore_handoff(**dict(self.params, destination=self.dest.with_name("retry")))
        self.assertFalse(self.dest.with_name("retry").exists())


if __name__ == "__main__":
    unittest.main()
