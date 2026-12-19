"""Opt-in real P0 assembly test. Generates disposable local test keys only."""
import json
import os
import subprocess
import sys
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
            parent = "b" * 64
            context = HandoffContext(request.nonce, request.workspace, approval.approval_id, version, parent)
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
                approval=approval, expected_policy_version=version, parent_statement_sha256=parent,
            )
            artifact.write_bytes(original + b"\n")
            with self.assertRaises(VerificationError):
                restore_handoff(**params)
            self.assertFalse(params["destination"].exists())
            artifact.write_bytes(original)
            valid_bundle = bundle.read_bytes()
            altered_bundle = json.loads(valid_bundle)
            signature = altered_bundle["messageSignature"]["signature"]
            altered_bundle["messageSignature"]["signature"] = ("A" if signature[0] != "A" else "B") + signature[1:]
            bundle.write_text(json.dumps(altered_bundle), encoding="utf-8")
            with self.assertRaises(VerificationError):
                restore_handoff(**params)
            self.assertFalse(params["destination"].exists())
            bundle.write_bytes(valid_bundle)
            for changed in (
                {"approval": replace(approval, approval_id="other-approval")},
                {"expected_policy_version": "a" * 64},
            ):
                with self.assertRaises(VerificationError):
                    restore_handoff(**dict(params, **changed))
                self.assertFalse(params["destination"].exists())
            expired = replace(approval, expires_at=datetime.now(timezone.utc) - timedelta(seconds=1))
            with self.assertRaises(RestoreDenied):
                restore_handoff(**dict(params, approval=expired))
            self.assertFalse(params["destination"].exists())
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
            # A fresh host process reads persistent metadata without an artifact,
            # signing key, network, or policy runtime involved in this read.
            readback = subprocess.run(
                [sys.executable, "-c", (
                    "import json,sys; from pathlib import Path; "
                    "from centaurion.replay_journal import read_audit; "
                    "print(json.dumps(read_audit(Path(sys.argv[1]))))"
                ), str(journal)], capture_output=True, check=True, timeout=30,
            )
            history = json.loads(readback.stdout)
            self.assertEqual([x["stage"] for x in history], [
                *(["signature_or_binding_denied"] * 4),
                *(["policy_denied"] * 3),
                "authorized_dispatch", "restore_verified", "reservation_denied",
            ])
            [dispatch] = [row for row in history if row["stage"] == "authorized_dispatch"]
            [completed] = [row for row in history if row["stage"] == "restore_verified"]
            self.assertEqual(dispatch["approval_id"], approval.approval_id)
            self.assertEqual(dispatch["event_id"], request.nonce)
            self.assertEqual(dispatch["artifact_sha256"], request.artifact_sha256)
            for name in ("approval_id", "event_id", "artifact_sha256"):
                self.assertEqual(dispatch[name], completed[name])
            self.assertEqual(dispatch["authorization"], {
                "principal": request.principal, "action": request.action, "workspace": request.workspace,
                "expires_at": approval.expires_at.isoformat(), "policy_version": version,
                "statement_sha256": sha256(statement.read_bytes()).hexdigest(),
                "parent_statement_sha256": parent, "signer_key_sha256": params["trusted_key_sha256"],
                "cedar": "allow", "opa": "allow",
            })
            for denied in [x for x in history if x["stage"].endswith("_denied")]:
                self.assertIsNone(denied["approval_id"])
                self.assertIsNone(denied["authorization"])
            print(json.dumps({"scenario": "T09", "profile": "synthetic-guarded-restore/v1",
                              "artifact_sha256": dispatch["artifact_sha256"],
                              "statement_sha256": dispatch["authorization"]["statement_sha256"],
                              "policy_version": version, "restore_checks": checks,
                              "audit_stages": [row["stage"] for row in history]}, sort_keys=True))
            print("T09 fixture audit receipt: reload linked approval, signed statement and both policy decisions "
                  "after dispatch; deny bad signature, binding, policy failure and replay.")
            print("P0 synthetic guarded entry: verify + authorize + restore; deny tamper, policy, unavailable engine and replay.")


if __name__ == "__main__":
    unittest.main()
