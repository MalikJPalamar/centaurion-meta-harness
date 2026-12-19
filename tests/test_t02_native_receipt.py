from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import unittest

from benchmarks import t02_native_receipt as receipt


ROOT = Path(__file__).resolve().parents[1]


def candidate():
    # Detector exercise only. These invented hashes are not native evidence.
    result = receipt.template()
    result["record_kind"] = "native-candidate"
    result["run_id"] = "t02-" + "0a" * 16
    for role, platform, host, observation in (
        ("source", "darwin-arm64", "a", "c"), ("target", "linux-x86_64", "b", "d"),
    ):
        result[role].update({
            "platform": platform, "harness_version": "2.1.346", "host_attestation_sha256": host * 64,
            "native_observation_sha256": observation * 64, "native_input_sha256": "e" * 64,
            "prior_events_sha256": "f" * 64, "prior_events_count": 4,
            "workspace": {name: "1" * 64 for name in receipt.WORKSPACE},
        })
    result["continuity"] = dict.fromkeys(receipt.CONTINUITY, True)
    result["effects"] = {"source_count": 1, "target_before": 1, "target_after": 1,
                         "independent_ledger_sha256": "2" * 64}
    return result


class ReceiptTests(unittest.TestCase):
    def invoke(self, command, value=b""):
        return subprocess.run(
            [sys.executable, "-B", "-m", "benchmarks.t02_native_receipt", command],
            cwd=ROOT, input=value, capture_output=True, timeout=10,
        )

    def test_candidate_shape_never_awards_credit(self):
        completed = self.invoke("validate", json.dumps(candidate()).encode())
        self.assertEqual(completed.returncode, 0, completed.stderr)
        outcome = json.loads(completed.stdout)
        self.assertTrue(outcome["accepted_for_independent_review"])
        self.assertFalse(outcome["native_execution_performed"])
        self.assertFalse(outcome["t02_qualified"])

    def test_template_is_not_accepted(self):
        template = self.invoke("template")
        self.assertEqual(template.returncode, 0)
        rejected = self.invoke("validate", template.stdout)
        self.assertEqual(rejected.returncode, 2)
        self.assertIn(b"scaffold", rejected.stderr)
        self.assertFalse(rejected.stdout)

    def test_wrong_version_and_route_refused(self):
        initial = candidate()
        changed = deepcopy(initial)
        changed["target"]["harness_version"] = "2.1.345"
        with self.assertRaises(receipt.ReceiptError):
            receipt.validate(changed)
        changed = deepcopy(initial)
        changed["route"]["method"] = "remote-attach"
        with self.assertRaises(receipt.ReceiptError):
            receipt.validate(changed)

    def test_same_host_or_reused_observation_refused(self):
        for name in ("host_attestation_sha256", "native_observation_sha256"):
            with self.subTest(name=name):
                changed = candidate()
                changed["target"][name] = changed["source"][name]
                with self.assertRaises(receipt.ReceiptError):
                    receipt.validate(changed)

    def test_missing_or_changed_artifacts_refused(self):
        for name in ("native_input_sha256", "prior_events_sha256", "prior_events_count", "workspace"):
            with self.subTest(name=name):
                changed = candidate()
                value = changed["target"][name]
                changed["target"][name] = (5 if type(value) is int else "3" * 64) if name != "workspace" else {}
                with self.assertRaises(receipt.ReceiptError):
                    receipt.validate(changed)
        changed = candidate()
        changed["target"]["workspace"]["index"] = "3" * 64
        with self.assertRaises(receipt.ReceiptError):
            receipt.validate(changed)

    def test_repeated_or_malformed_effect_refused(self):
        for value in (0, 2, True, "1"):
            with self.subTest(value=value):
                changed = candidate()
                changed["effects"]["target_after"] = value
                with self.assertRaises(receipt.ReceiptError):
                    receipt.validate(changed)

    def test_missing_continuity_refused(self):
        changed = candidate()
        changed["continuity"]["native_absolute_file_resume"] = False
        with self.assertRaises(receipt.ReceiptError):
            receipt.validate(changed)

    def test_duplicate_fields_and_excess_bytes_refused(self):
        for raw in (b'{"scope":"a","scope":"b"}', b" " * (receipt.MAX_BYTES + 1), b'{"a":NaN}'):
            with self.subTest(size=len(raw)):
                result = self.invoke("validate", raw)
                self.assertEqual(result.returncode, 2)
                self.assertFalse(result.stdout)

    def test_extra_content_field_refused_without_echo(self):
        raw = candidate()
        raw["source"]["transcript"] = "synthetic-field-should-not-be-echoed"
        result = self.invoke("validate", json.dumps(raw).encode())
        self.assertEqual(result.returncode, 2)
        self.assertNotIn(b"synthetic-field-should-not-be-echoed", result.stderr)
