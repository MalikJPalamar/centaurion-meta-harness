from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from centaurion.policy_gate import (
    CEDAR_VERSION, DEFAULT_POLICIES, OPA_VERSION, PolicyGate, RestoreApproval,
    RestoreRequest, VerifiedRestoreFacts, policy_version,
)


def fixture():
    now = datetime.now(timezone.utc)
    request = RestoreRequest("fixture", "restore", "synthetic", "a" * 64, "nonce-1")
    approval = RestoreApproval(request, now + timedelta(minutes=5), "approval-1")
    return request, VerifiedRestoreFacts(True, True, approval, False, now, policy_version())


def result(code=0, stdout="", stderr=""):
    return subprocess.CompletedProcess([], code, stdout, stderr)


class GateAdapterTests(unittest.TestCase):
    def setUp(self):
        self.request, self.facts = fixture()
        self.gate = PolicyGate(Path("/trusted/cedar"), Path("/trusted/opa"))
        self.calls = []
        self.cedar = result(stdout="\nALLOW\n")
        self.opa = None
        self.version = result(stdout=f"cedar {CEDAR_VERSION}\n")

    def emulate_contract(self, command, cwd, payload=""):
        self.calls.append(command[1])
        if command[1] == "--version":
            return self.version
        if command[1] == "version":
            return result(stdout=f"Version: {OPA_VERSION}\n")
        if command[1] == "authorize":
            path = Path(command[command.index("--request-json") + 1])
            self.cedar_input = json.loads(path.read_text())
            self.assertEqual(
                Path(command[command.index("--policies") + 1]).read_bytes(),
                (DEFAULT_POLICIES / "authorization.cedar").read_bytes(),
            )
            return self.cedar
        self.opa_input = json.loads(payload)
        if self.opa is not None:
            return self.opa
        allowed = all(self.opa_input[k] is True for k in (
            "signature_verified", "authorization_verified", "schema_valid", "approval_valid"
        )) and self.opa_input["replay_detected"] is False
        return result(stdout="true\n" if allowed else "false\n")

    def evaluate(self, request=None, facts=None):
        with patch("centaurion.policy_gate._run", side_effect=self.emulate_contract):
            return self.gate.evaluate(request or self.request, facts or self.facts)

    def test_exact_engine_allow_and_snapshots(self):
        decision = self.evaluate()
        self.assertTrue(decision.allowed)
        self.assertEqual(["--version", "version", "authorize", "eval"], self.calls)
        self.assertEqual('Agent::"fixture"', self.cedar_input["principal"])
        self.assertEqual({"cedar": "allow", "opa": "allow"}, decision.evidence)

    def test_cedar_denial_is_forwarded_and_cannot_be_overridden(self):
        self.cedar = result(2, "DENY")
        self.opa = result(stdout="true\n")
        self.assertFalse(self.evaluate().allowed)
        self.assertFalse(self.opa_input["authorization_verified"])

    def test_approval_scope_binding_and_expiry(self):
        for changed in (
            replace(self.request, principal="different"),
            replace(self.request, action="export"),
            replace(self.request, workspace="other"),
            replace(self.request, artifact_sha256="b" * 64),
            replace(self.request, nonce="nonce-2"),
        ):
            with self.subTest(changed=changed):
                self.assertFalse(self.evaluate(request=changed).allowed)
                self.assertFalse(self.opa_input["approval_valid"])
        expired = replace(self.facts.approval, expires_at=datetime.now(timezone.utc) - timedelta(seconds=1))
        self.assertFalse(self.evaluate(facts=replace(self.facts, approval=expired)).allowed)
        self.assertFalse(self.evaluate(facts=replace(self.facts, approval=None)).allowed)

    def test_unverified_facts_never_allow_even_with_allow_outputs(self):
        self.opa = result(stdout="true\n")
        for changed in ({"signature_verified": False}, {"schema_valid": False}, {"replay_detected": True}):
            with self.subTest(changed=changed):
                self.assertFalse(self.evaluate(facts=replace(self.facts, **changed)).allowed)

    def test_stale_and_future_facts_before_engines(self):
        for delta in (-31, 31):
            stale = replace(self.facts, asserted_at=datetime.now(timezone.utc) + timedelta(seconds=delta))
            self.assertEqual("stale_facts", self.evaluate(facts=stale).code)
        self.assertFalse(self.calls)

    def test_mismatch_and_changed_policy_prevent_engine_calls(self):
        self.assertEqual("policy_version_mismatch", self.evaluate(
            facts=replace(self.facts, expected_policy_version="b"*64)).code)
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            (folder / "authorization.cedar").write_bytes(
                (DEFAULT_POLICIES / "authorization.cedar").read_bytes() + b"\n"
            )
            (folder / "governance.rego").write_bytes((DEFAULT_POLICIES / "governance.rego").read_bytes())
            self.gate = replace(self.gate, policies_dir=folder)
            self.assertEqual("policy_version_mismatch", self.evaluate().code)
        self.assertFalse(self.calls)

    def test_type_and_identity_errors_before_engines(self):
        self.assertEqual("invalid_facts", self.evaluate(facts=replace(
            self.facts, replay_detected=0)).code)
        self.assertEqual("invalid_facts", self.evaluate(request=replace(
            self.request, principal='fixture"')).code)
        self.assertFalse(self.calls)

    def test_packaged_cedar_cli_version_banner(self):
        self.version = result(stdout=f"cedar-policy-cli {CEDAR_VERSION}\n")
        self.assertTrue(self.evaluate().allowed)

    def test_engine_version_mismatch(self):
        self.version = result(stdout="cedar 4.0.0\n")
        self.assertEqual("engine_version_mismatch", self.evaluate().code)
        self.assertNotIn("authorize", self.calls)

    def test_cedar_diagnostic_cannot_pass(self):
        for value in (result(stdout="ALLOW\nerror"), result(stdout="ALLOW", stderr="unexpected"), result(1, "ALLOW")):
            self.cedar = value
            self.assertEqual("policy_engine_error", self.evaluate().code)

    def test_opa_undefined_errors_and_nonboolean_cannot_pass(self):
        for value in (result(stdout=""), result(stdout='"true"'), result(stdout="true\nfalse"),
                      result(1, "true"), result(stdout="true", stderr="unexpected")):
            self.opa = value
            self.assertEqual("policy_engine_error", self.evaluate().code)

    def test_opa_explicit_denial(self):
        self.opa = result(stdout="false\n")
        self.assertFalse(self.evaluate().allowed)

    def test_engine_unavailable_timeout_and_invalid_encoding(self):
        for error in (FileNotFoundError(), subprocess.TimeoutExpired("cedar", 5),
                      UnicodeDecodeError("utf-8", b"a", 0, 1, "invalid response")):
            with patch("centaurion.policy_gate._run", side_effect=error):
                decision = self.gate.evaluate(self.request, self.facts)
                self.assertFalse(decision.allowed)
                self.assertEqual("policy_engine_error", decision.code)

    def test_relative_engine_path_rejected(self):
        self.gate = replace(self.gate, cedar=Path("cedar"))
        self.assertEqual("engine_configuration_invalid", self.evaluate().code)
        self.assertFalse(self.calls)


@unittest.skipUnless(os.environ.get("CENTAURION_LIVE_POLICY_TEST") == "1",
                     "set CENTAURION_LIVE_POLICY_TEST=1 for pinned real engines")
class LivePolicyEngineTests(unittest.TestCase):
    def test_live_allow_and_denial_matrix(self):
        cedar = Path(os.environ["CENTAURION_CEDAR"])
        opa = Path(os.environ["CENTAURION_OPA"])
        gate = PolicyGate(cedar=cedar, opa=opa)
        request, facts = fixture()
        allowed = gate.evaluate(request, facts)
        self.assertTrue(allowed.allowed, allowed)
        self.assertEqual({"cedar": "allow", "opa": "allow"}, allowed.evidence)
        for kwargs in ({"signature_verified": False}, {"schema_valid": False},
                       {"replay_detected": True}, {"approval": None}):
            with self.subTest(kwargs=kwargs):
                req, proof = fixture()
                denied = gate.evaluate(req, replace(proof, **kwargs))
                self.assertEqual("policy_denied", denied.code)
                self.assertEqual({"cedar": "allow", "opa": "deny"}, denied.evidence)
        req, proof = fixture()
        other = replace(req, principal="other")
        denied = gate.evaluate(other, replace(proof, approval=replace(proof.approval, request=other)))
        self.assertEqual("policy_denied", denied.code)
        self.assertEqual({"cedar": "deny", "opa": "deny"}, denied.evidence)
