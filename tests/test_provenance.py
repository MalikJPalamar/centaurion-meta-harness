from contextlib import redirect_stdout, redirect_stderr
from dataclasses import replace
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from centaurion.provenance import HandoffContext, VerificationError, main, statement_for, verify_handoff


class Fixture(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.d = Path(self._tmp.name)
        self.artifact = self.d / "workspace.bin"
        self.artifact.write_bytes(b"synthetic workspace\n")
        self.statement = self.d / "statement.json"
        self.bundle = self.d / "bundle.json"
        self.key = self.d / "trusted.pub"
        self.key.write_bytes(b"-----BEGIN PUBLIC KEY-----\nplaceholder not a key\n")
        self.binary = self.d / "cosign"
        self.expected = HandoffContext("event-01", "synthetic-01", "approval-01", "policy-01")
        self.write_statement()
        self.bundle.write_text(json.dumps({
            "mediaType": "application/vnd.dev.sigstore.bundle.v0.3+json",
            "verificationMaterial": {"publicKey": {"hint": "fixture-only"}},
            "messageSignature": {"signature": "ZmFrZQ=="},
        }), encoding="utf-8")

    def write_statement(self, ctx=None):
        self.statement.write_text(json.dumps(statement_for(self.artifact.read_bytes(), ctx or self.expected)),
                                  encoding="utf-8")

    def verify(self, **overrides):
        kwargs = dict(cosign=self.binary, trusted_key=self.key,
                      trusted_key_sha256=hashlib.sha256(self.key.read_bytes()).hexdigest(),
                      expected=self.expected)
        return verify_handoff(self.artifact, self.statement, self.bundle, **(kwargs | overrides))


class ValidationTests(Fixture):
    def test_verified_output_is_the_exact_snapshot(self):
        def fake_engine(_binary, cwd, *args):
            if args[0] == "version":
                return b'{"gitVersion":"v3.1.7"}'
            self.assertTupleEqual(args, ("verify-blob", "--key", "trusted.pub", "--bundle",
                                         "bundle.json", "--rekor-threshold=0",
                                         "--timestamp-threshold=0", "statement.json"))
            self.assertEqual((cwd / "statement.json").read_bytes(), self.statement.read_bytes())
            self.artifact.write_bytes(b"changed after capture")
            return b""
        with patch("centaurion.provenance._cosign", side_effect=fake_engine):
            self.assertEqual(self.verify().artifact_bytes, b"synthetic workspace\n")

    def test_wrong_trust_pin_is_denied(self):
        with self.assertRaisesRegex(VerificationError, "host pin"):
            self.verify(trusted_key_sha256="1" * 64)

    def test_each_context_mismatch_is_denied(self):
        for changed in (
            replace(self.expected, approval_id="approval-02"),
            replace(self.expected, event_id="event-02"),
            replace(self.expected, workspace_id="synthetic-02"),
            replace(self.expected, policy_version="policy-02"),
            replace(self.expected, parent_statement_sha256="a" * 64),
        ):
            with self.subTest(changed=changed), self.assertRaisesRegex(VerificationError, "bind"):
                self.verify(expected=changed)

    def test_changed_artifact_is_denied(self):
        self.artifact.write_bytes(b"changed\n")
        with self.assertRaisesRegex(VerificationError, "bind"):
            self.verify()

    def test_duplicate_json_keys_are_rejected(self):
        self.statement.write_bytes(b'{"subject":[],"subject":[]}')
        with self.assertRaisesRegex(VerificationError, "statement JSON"):
            self.verify()

    def test_wrong_predicate_type_is_denied(self):
        obj = json.loads(self.statement.read_text())
        obj["predicateType"] += "-different"
        self.statement.write_text(json.dumps(obj))
        with self.assertRaisesRegex(VerificationError, "bind"):
            self.verify()

    def test_packet_supplied_certification_is_denied(self):
        obj = json.loads(self.bundle.read_text())
        obj["verificationMaterial"]["certificate"] = {}
        self.bundle.write_text(json.dumps(obj))
        with self.assertRaisesRegex(VerificationError, "profile"):
            self.verify()

    def test_version_skew_is_denied(self):
        with patch("centaurion.provenance._cosign", return_value=b'{"gitVersion":"v0.0.0"}') as engine:
            with self.assertRaisesRegex(VerificationError, "required"):
                self.verify()
            engine.assert_called_once()

    def test_missing_engine_is_denied(self):
        with self.assertRaisesRegex(VerificationError, "verification did not succeed"):
            self.verify()

    def test_final_symlink_is_denied(self):
        self.artifact.rename(self.d / "other.bin")
        self.artifact.symlink_to(self.d / "other.bin")
        with self.assertRaisesRegex(VerificationError, "cannot read artifact"):
            self.verify()


@unittest.skipUnless(os.environ.get("CENTAURION_TEST_COSIGN"), "set COSIGN path for live offline tests")
class CosignTests(Fixture):
    def setUp(self):
        super().setUp()
        self.binary = Path(os.environ["CENTAURION_TEST_COSIGN"])
        self.signer = self.d / "fixture-signing"
        self.signer.mkdir()
        self.exec_cosign("generate-key-pair")
        self.key = self.signer / "cosign.pub"
        self.exec_cosign("sign-blob", "--key", "cosign.key", "--use-signing-config=false",
                         "--tlog-upload=false", "--bundle", str(self.bundle), str(self.statement))

    def exec_cosign(self, *args):
        return subprocess.run([str(self.binary), *args], cwd=self.signer,
                              env={"HOME": str(self.signer), "PATH": os.defpath, "COSIGN_PASSWORD": ""},
                              stdin=subprocess.DEVNULL, capture_output=True, timeout=30, check=True)

    def test_valid_signed_artifact(self):
        self.assertEqual(self.verify().artifact_sha256, hashlib.sha256(self.artifact.read_bytes()).hexdigest())

    def test_cli_valid_and_invalid_status(self):
        args = ["verify", "--artifact", str(self.artifact), "--statement", str(self.statement),
                "--bundle", str(self.bundle), "--cosign", str(self.binary), "--trusted-key",
                str(self.key), "--trusted-key-sha256", hashlib.sha256(self.key.read_bytes()).hexdigest(),
                "--event-id", self.expected.event_id, "--workspace-id", self.expected.workspace_id,
                "--approval-id", self.expected.approval_id, "--policy-version", self.expected.policy_version]
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(args), 0)
        data = json.loads(out.getvalue())
        self.assertEqual(set(data), {"verified", "artifact_sha256", "statement_sha256"})
        self.assertTrue(data["verified"])
        self.assertNotIn("synthetic workspace", out.getvalue())
        self.artifact.write_bytes(b"changed")
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(main(args), 1)
        self.assertIn("verification denied", err.getvalue())

    def test_tampered_signed_statement(self):
        # Semantics unchanged: JSON still binds the artifact. Only its signed bytes change.
        with self.statement.open("ab") as f:
            f.write(b"\n")
        with self.assertRaisesRegex(VerificationError, "Cosign verification"):
            self.verify()

    def test_wrong_signer(self):
        self.signer = self.d / "other-signing"
        self.signer.mkdir()
        self.exec_cosign("generate-key-pair")
        wrong = self.signer / "cosign.pub"
        with self.assertRaisesRegex(VerificationError, "Cosign verification"):
            self.verify(trusted_key=wrong, trusted_key_sha256=hashlib.sha256(wrong.read_bytes()).hexdigest())


if __name__ == "__main__":
    unittest.main()
