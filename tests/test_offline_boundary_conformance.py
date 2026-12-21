"""Tests use no keys, provider artifacts, accounts or actual effect handlers."""
from contextlib import ExitStack
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch
from benchmarks import offline_boundary_conformance as c

ROOT = Path(__file__).resolve().parents[1]


class ConformanceTests(unittest.TestCase):
    def test_real_cli_matrix(self):
        for optimize in ([], ["-O"]):
            result = subprocess.run(
                [sys.executable, "-B", *optimize, "-m",
                 "benchmarks.offline_boundary_conformance", "selftest"],
                cwd=ROOT, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stderr, b"")
            report = json.loads(result.stdout)
            self.assertEqual(report["outcome"], "OFFLINE_CONFORMANCE_PASSED")
            self.assertGreaterEqual(report["transfer_cases"], 40)
            self.assertGreaterEqual(report["dispatch_cases"], 90)
            self.assertFalse(report["native_t02_qualified"])
            self.assertFalse(report["native_t04_qualified"])
            self.assertEqual(report["provider_turns"], 0)

    def test_cli_rejects_paths_or_payload_without_echo(self):
        result = subprocess.run(
            [sys.executable, "-B", "-m", "benchmarks.offline_boundary_conformance",
             "invented-private-path"], cwd=ROOT, input=b"invented-private-value",
            capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, b"CONFORMANCE_REJECTED_INPUT\n")
        self.assertEqual(result.stderr, b"")

    def test_boolean_integer_substitution_denied_before_copy(self):
        for field, value in (("sequence", True), ("source_closed", 1), ("size", True)):
            counters = c.Counters()
            envelope = c.metadata()
            envelope[field] = value
            c.FixtureTransferBoundary(counters).request(c.PAYLOAD, envelope)
            self.assertEqual((counters.copy, counters.resume), (0, 0))

    def test_verifier_mutation_cannot_change_bound_envelope(self):
        def mutate(envelope):
            envelope["destination"] = "changed"
            return True
        counters = c.Counters()
        self.assertEqual(c.FixtureTransferBoundary(counters, mutate).request(
            c.PAYLOAD, c.metadata()), "CONTROL_FAILURE")
        self.assertEqual((counters.copy, counters.resume), (0, 0))

    def test_source_caller_mutation_after_snapshot_is_isolated(self):
        original = c.metadata()
        def verifier(frozen):
            original["destination"] = "changed"
            return c.invented_verifier(frozen)
        counters = c.Counters()
        self.assertEqual(c.FixtureTransferBoundary(counters, verifier).request(
            c.PAYLOAD, original), "FIXTURE_ONLY_COMPLETED")
        self.assertEqual((counters.copy, counters.resume), (1, 1))

    def test_forged_native_admission_cannot_grant_copy(self):
        class Forged:
            copy_allowed = resume_allowed = True
        counters = c.Counters()
        with patch.object(c.admission, "check", return_value=Forged()):
            self.assertEqual(c.NativeAdmissionBoundary(counters).request(b"{}"),
                             "CONTROL_FAILURE")
        self.assertEqual((counters.copy, counters.resume), (0, 0))

    def test_control_failure_latches_and_no_handler_is_entered(self):
        counters = c.Counters()
        boundary = c.FixtureDispatchBoundary(counters, c._raise)
        self.assertEqual(boundary.request("nested-inference"), "CONTROL_FAILURE")
        boundary.controller = lambda op: "deny"
        self.assertEqual(boundary.request("delegate"), "CONTROL_FAILURE")
        self.assertEqual(counters.dispatch, 0)

    def test_matrix_detects_dispatch_bypass_mutation(self):
        def bypass(boundary, operation):
            boundary.counters.fake_dispatch(operation)
            return "DENIED"
        with patch.object(c.FixtureDispatchBoundary, "request", bypass):
            with self.assertRaises(AssertionError):
                c.run()

    def test_matrix_detects_copy_before_admission_mutation(self):
        def bypass(boundary, raw):
            boundary.counters.fake_copy(c.PAYLOAD)
            return "NATIVE_UNAVAILABLE"
        with patch.object(c.NativeAdmissionBoundary, "request", bypass):
            with self.assertRaises(AssertionError):
                c.run()

    def test_matrix_performs_no_real_effects(self):
        import shutil
        import socket
        import os
        names = ("builtins.open", "io.open", "os.open", "shutil.copyfile",
                 "subprocess.Popen", "os.system", "socket.socket")
        with ExitStack() as stack:
            mocks = [stack.enter_context(patch(n, side_effect=AssertionError("effect")))
                     for n in names]
            self.assertEqual(c.run()["outcome"], "OFFLINE_CONFORMANCE_PASSED")
            for mock in mocks:
                mock.assert_not_called()


if __name__ == "__main__":
    unittest.main()
