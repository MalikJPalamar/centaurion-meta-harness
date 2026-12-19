"""Opt-in real P0 assembly test. Generates disposable local test keys only."""
import json
import os
import subprocess
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path

from centaurion.policy_gate import PolicyGate, RestoreApproval, RestoreRequest, policy_version
from centaurion.provenance import HandoffContext, VerificationError, statement_for
from centaurion.replay_journal import JournalDenied, initialize_journal
from centaurion.restore_gate import RestoreDenied, restore_handoff
from centaurion.workspace_fixture import capture


@unittest.skipUnless(os.environ.get("CENTAURION_LIVE_RESTORE_TEST") == "1", "requires pinned external engines")
class LiveRestoreGateTest(unittest.TestCase):
    def test_signed_restore_and_denials(self):
        bins = [Path(os.environ[name]).resolve(strict=True) for name in (
            "CENTAURION_TEST_COSIGN", "CENTAURION_CEDAR", "CENTAURION_OPA",
        )]
        cosign, cedar, opa = bins
        with tempfile.TemporaryDirectory(prefix="centaurion-restore-smoke-") as tmp:
            root = Path(tmp)
            artifact, statement, bundle, journal = (
                root / name for name in ("fixture.json", "statement.json", "bundle.json", "host.sqlite")
            )
            version = policy_version()
            capture(artifact)
            original = artifact.read_bytes()
            request = RestoreRequest("fixture", "restore", "synthetic", sha256(original).hexdigest(), "fixture-event")
            approval = RestoreApproval(request, datetime.now(timezone.utc) + timedelta(minutes=5), "fixture-approval")
            context = HandoffContext(request.nonce, request.workspace, approval.approval_id, version)
            statement.write_text(json.dumps(statement_for(original, context), sort_keys=True), encoding="utf-8")
            env = {"HOME": str(root), "PATH": os.defpath, "COSIGN_PASSWORD": ""}
            for args in (
                ["generate-key-pair"],
                ["sign-blob", "--key", "cosign.key", "--use-signing-config=false", "--tlog-upload=false",
                 "--bundle", str(bundle), str(statement)],
            ):
                subprocess.run([str(cosign), *args], cwd=root, env=env, check=True, capture_output=True, timeout=60)
            initialize_journal(journal)
            key = root / "cosign.pub"
            params = dict(
                artifact=artifact, statement=statement, signature_bundle=bundle,
                destination=root / "restore", journal=journal, cosign=cosign,
                trusted_key=key, trusted_key_sha256=sha256(key.read_bytes()).hexdigest(),
                policy_gate=PolicyGate(cedar=cedar, opa=opa),
                approval=approval, expected_policy_version=version, parent_statement_sha256=None,
            )
            artifact.write_bytes(original + b"\n")
            with self.assertRaises(VerificationError):
                restore_handoff(**params)
            self.assertFalse(params["destination"].exists())
            artifact.write_bytes(original)
            forbidden = replace(approval, request=replace(request, principal="not-approved-fixture-actor"))
            with self.assertRaises(RestoreDenied):
                restore_handoff(**dict(params, approval=forbidden))
            self.assertFalse(params["destination"].exists())
            unavailable = PolicyGate(cedar=root / "no-engine", opa=opa)
            with self.assertRaises(RestoreDenied):
                restore_handoff(**dict(params, policy_gate=unavailable))
            self.assertFalse(params["destination"].exists())
            _, checks = restore_handoff(**params)
            self.assertEqual(len(checks), 6)
            self.assertTrue(all(checks.values()))
            second = root / "second"
            with self.assertRaises(JournalDenied):
                restore_handoff(**dict(params, destination=second))
            self.assertFalse(second.exists())
            print("P0 synthetic guarded entry: verify + authorize + restore; deny tamper, policy, unavailable engine and replay.")


if __name__ == "__main__":
    unittest.main()
