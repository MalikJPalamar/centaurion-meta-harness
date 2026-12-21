"""Invented metadata only: these are rejection exercises, never native evidence."""
from contextlib import ExitStack, redirect_stderr
from copy import deepcopy
import ast
import io
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from benchmarks import t02_transfer_admission_draft as gate


ROOT = Path(__file__).resolve().parents[1]
CANARY = "invented-private-value-do-not-print"
FIXED_OUTPUTS = {code.value.encode() + b"\n" for code in gate.Code}


def envelope():
    # Pinned invented inventory, no payload, account data, path or identifiers.
    return {
        "schema": gate.ENVELOPE_SCHEMA,
        "scope": "invented-offline-only",
        "artifact": {
            "schema": gate.ARTIFACT_SCHEMA, "format": gate.ARTIFACT_FORMAT,
            "bytes": 128, "records": 3,
        },
        "inventory": [
            {"kind": "fixture-message/v1", "field_keys": ["role", "slot"], "count": 2},
            {"kind": "fixture-state/v1",
             "field_keys": ["completed", "pending", "approval"], "count": 1},
        ],
        "provenance": {"scheme": "unavailable"},
    }


def encode(doc):
    return json.dumps(doc).encode()


class AdmissionTests(unittest.TestCase):
    def assert_blocked(self, raw, code=None):
        decision = gate.check(raw)
        self.assertIs(type(decision), gate.Decision)
        if code is not None:
            self.assertIs(decision.code, code)
        self.assertIs(decision.copy_allowed, False)
        self.assertIs(decision.resume_allowed, False)
        self.assertEqual(decision.exit_status, 2)
        with self.assertRaises(TypeError):
            bool(decision)
        return decision

    def invoke(self, raw=b"", args=(), optimize=False):
        return subprocess.run(
            [sys.executable, "-B", *(["-O"] if optimize else []),
             "-m", "benchmarks.t02_transfer_admission_draft", *args],
            cwd=ROOT, input=raw, capture_output=True, timeout=10,
        )

    def test_well_shaped_invented_inventory_still_has_no_provenance_or_permit(self):
        self.assert_blocked(encode(envelope()), gate.Code.PROVENANCE_UNAVAILABLE)

    def test_missing_or_wrong_input_type_cannot_admit(self):
        for raw in (None, b""):
            self.assert_blocked(raw, gate.Code.MISSING)
        for raw in ("", {}, [], 0, True, bytearray(b"x")):
            self.assert_blocked(raw, gate.Code.INPUT)

    def test_schema_and_scope_are_pinned(self):
        for field in ("schema", "scope"):
            for value in (None, CANARY, 1, {}):
                doc = envelope()
                doc[field] = value
                self.assert_blocked(encode(doc), gate.Code.SCHEMA)

    def test_unknown_keys_rejected_at_every_object_level(self):
        for location in ("envelope", "artifact", "record", "provenance"):
            for key in ("accountUuid", "organizationUuid", "credential", "path",
                        "raw_transcript", CANARY):
                doc = envelope()
                obj = {"envelope": doc, "artifact": doc["artifact"],
                       "record": doc["inventory"][0], "provenance": doc["provenance"]}[location]
                obj[key] = CANARY
                self.assert_blocked(encode(doc), gate.Code.SCHEMA)

    def test_missing_keys_rejected_at_every_object_level(self):
        base = envelope()
        for location, obj in (("envelope", base), ("artifact", base["artifact"]),
                              ("record", base["inventory"][0]),
                              ("provenance", base["provenance"])):
            for key in obj:
                doc = deepcopy(base)
                target = {"envelope": doc, "artifact": doc["artifact"],
                          "record": doc["inventory"][0],
                          "provenance": doc["provenance"]}[location]
                del target[key]
                self.assert_blocked(encode(doc), gate.Code.SCHEMA)

    def test_unknown_and_forbidden_record_categories_rejected(self):
        for kind in ("session-owner", "account-identifiers", "credential-routes",
                     "auth-state", "host-identifiers", "provider-metadata",
                     "raw-transcripts", "paths", CANARY):
            doc = envelope()
            doc["inventory"][0]["kind"] = kind
            self.assert_blocked(encode(doc), gate.Code.SCHEMA)

    def test_field_inventory_is_a_positive_allowlist_not_a_pattern_scan(self):
        for fields in ([], ["role"], ["slot", "role"], ["role", "slot", "slot"],
                       ["role", "slot", "accountUuid"], ["role", "slot", "credential"],
                       ["role", "slot", "ordinary_unknown"], ["role", CANARY],
                       ["role", {"slot": CANARY}], "role"):
            doc = envelope()
            doc["inventory"][0]["field_keys"] = fields
            self.assert_blocked(encode(doc), gate.Code.SCHEMA)

    def test_no_supported_native_or_unknown_artifact_format(self):
        for schema, fmt in (("provider-internal-unversioned", "jsonl"),
                            (gate.ARTIFACT_SCHEMA, "jsonl"),
                            ("future-format/v2", gate.ARTIFACT_FORMAT)):
            doc = envelope()
            doc["artifact"].update(schema=schema, format=fmt)
            self.assert_blocked(encode(doc), gate.Code.FORMAT_UNAVAILABLE)

    def test_self_assertion_or_claimed_verification_is_not_provenance(self):
        for value in ("verified", "signed", "trusted", CANARY, True, None, {}):
            doc = envelope()
            doc["provenance"]["scheme"] = value
            self.assert_blocked(encode(doc), gate.Code.PROVENANCE)
        doc = envelope()
        doc["provenance"]["verified"] = True
        self.assert_blocked(encode(doc), gate.Code.SCHEMA)

    def test_inventory_counts_duplicates_and_limits(self):
        for value in (None, -1, 0, 65, True, "3", 1.0):
            for target in ("artifact", "record"):
                doc = envelope()
                obj = doc["artifact"] if target == "artifact" else doc["inventory"][0]
                obj["records" if target == "artifact" else "count"] = value
                self.assert_blocked(encode(doc), gate.Code.SCHEMA)
        for inventory in ([], {}, [envelope()["inventory"][0]] * 2):
            doc = envelope()
            doc["inventory"] = inventory
            self.assert_blocked(encode(doc), gate.Code.SCHEMA)
        doc = envelope()
        doc["artifact"]["records"] = 4
        self.assert_blocked(encode(doc), gate.Code.SCHEMA)

    def test_declared_artifact_size_and_input_byte_limit(self):
        for size in (0, -1, gate.MAX_ARTIFACT_BYTES + 1, True, "128"):
            doc = envelope()
            doc["artifact"]["bytes"] = size
            self.assert_blocked(encode(doc), gate.Code.SCHEMA)
        self.assert_blocked(b" " * (gate.MAX_ENVELOPE_BYTES + 1), gate.Code.LIMIT)

    def test_malformed_duplicate_nonfinite_and_deep_json(self):
        for raw in (b"\xff", b"{", b"{}{}", b"null", b"[]", b'{"x":1,"x":2}',
                    b'{"x":{"y":1,"y":2}}', b'{"x":NaN}', b'{"x":Infinity}',
                    b'{"x":1e9999}', b'{"x":9999999}', b"[" * 2000 + b"]" * 2000):
            self.assert_blocked(raw, gate.Code.SCHEMA)

    def test_cli_emits_only_fixed_codes_never_input_or_arguments(self):
        doc = envelope()
        doc[CANARY] = CANARY
        for raw, args in ((b"", ()), (encode(doc), ()), (CANARY.encode(), ()),
                          (encode(envelope()), ()), (b"", ("--resume", CANARY)),
                          (b"", ("--copy", CANARY)), (b"", ("--admitted", "true"))):
            completed = self.invoke(raw, args)
            self.assertEqual(completed.returncode, 2)
            self.assertIn(completed.stdout, FIXED_OUTPUTS)
            self.assertEqual(completed.stderr, b"")
            self.assertNotIn(CANARY.encode(), completed.stdout)

    def test_optimization_does_not_remove_validation(self):
        doc = envelope()
        doc["inventory"][0]["field_keys"].append(CANARY)
        completed = self.invoke(encode(doc), optimize=True)
        self.assertEqual(completed.returncode, 2)
        self.assertEqual(completed.stdout, gate.Code.SCHEMA.value.encode() + b"\n")
        self.assertEqual(completed.stderr, b"")

    def test_input_is_read_once_with_a_byte_bound_and_io_failure_is_fixed(self):
        class BoundedInput:
            def read(self, size):
                self.size = size
                return b"x" * size
        source, output = BoundedInput(), io.StringIO()
        self.assertEqual(gate.main([], stdin=source, stdout=output), 2)
        self.assertEqual(source.size, gate.MAX_ENVELOPE_BYTES + 1)
        self.assertEqual(output.getvalue(), gate.Code.LIMIT.value + "\n")

        class BrokenInput:
            def read(self, size):
                raise OSError(CANARY)
        output, errors = io.StringIO(), io.StringIO()
        with redirect_stderr(errors):
            self.assertEqual(gate.main([], stdin=BrokenInput(), stdout=output), 2)
        self.assertEqual(output.getvalue(), gate.Code.IO.value + "\n")
        self.assertEqual(errors.getvalue(), "")

    def test_failed_missing_and_unavailable_admission_have_no_effect_route(self):
        # Exercise the real entry point with effects made fatal. These mocks
        # establish this draft's behavior, not an OS sandbox for other software.
        raws = [b"", b"{", b" " * (gate.MAX_ENVELOPE_BYTES + 1), encode(envelope())]
        doc = envelope()
        doc["artifact"]["format"] = "jsonl"
        raws.append(encode(doc))
        doc = envelope()
        doc["provenance"]["scheme"] = "verified"
        raws.append(encode(doc))
        doc = envelope()
        doc[CANARY] = CANARY
        raws.append(encode(doc))
        effects = ("builtins.open", "io.open", "os.open", "shutil.copyfile",
                   "shutil.copy", "shutil.copy2", "shutil.copytree", "shutil.move",
                   "subprocess.Popen", "subprocess.run", "os.system", "socket.socket")
        with ExitStack() as stack:
            blocked = [stack.enter_context(patch(name, side_effect=AssertionError("effect")))
                       for name in effects]
            for raw in raws:
                output = io.StringIO()
                self.assertEqual(gate.main([], stdin=io.BytesIO(raw), stdout=output), 2)
                self.assertIn(output.getvalue().encode(), FIXED_OUTPUTS)
                self.assert_blocked(raw)
            for mock in blocked:
                mock.assert_not_called()

    def test_module_has_no_transport_provider_or_file_imports(self):
        tree = ast.parse(Path(gate.__file__).read_text())
        imports = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imports.add(node.module)
        self.assertEqual(imports, {"__future__", "dataclasses", "enum", "json", "sys"})
        self.assertFalse(any(code.value.endswith("ADMITTED") for code in gate.Code))
        with self.assertRaises(TypeError):
            gate.Decision("ALLOW")


if __name__ == "__main__":
    unittest.main()
