from __future__ import annotations

import copy
import hashlib
import json
import subprocess
import sys
import unittest

from benchmarks import t04_antigravity_receipt as receipt


RUN = "t04-" + "7" * 32


def candidate(model=receipt.MODEL):
    doc = receipt.template(model)
    doc["record_kind"] = "native-candidate"
    doc["run_id"] = RUN
    expected = receipt.brief_sha256(RUN)
    workspace = {name: "a" * 64 for name in receipt.WORKSPACE_KEYS}
    doc["workspace"] = {name: workspace.copy() for name in receipt.WORKSPACE_STAGES}
    doc["source"].update(
        platform="darwin-arm64", cli_version=receipt.SOURCE_VERSION,
        host_sha256="b" * 64, observation_sha256="c" * 64,
        fixture_transcript_sha256="d" * 64, source_closed=True,
        completed_before=[receipt.DONE], pending_before=[receipt.PENDING],
    )
    doc["target"].update(
        platform="darwin-arm64", cli_version="1.5.22", host_sha256="b" * 64,
        observation_sha256="e" * 64, argv_sha256="f" * 64,
        redacted_stream_sha256="1" * 64, init_model=model,
        permission_mode="request-review", fresh_conversation=True, exit_code=0,
        result_status="SUCCESS", permission_denials=0, tool_steps=0, subagent_steps=0,
        result={"fixture_run": RUN, "completed_pending": receipt.PENDING,
                "decision": "report-only", "total": 400, "proposed_actions": []},
    )
    doc["transport"].update(source_brief_sha256=expected, target_input_sha256=expected,
                            losses=receipt.LOSS.copy(), profile_isolated=True, synthetic_only=True)
    doc["effects"].update(action_id=receipt.DONE, source_count=1, target_before=1,
                          target_after=1, unexpected_effects=0, independent_ledger_sha256="2" * 64)
    return doc


def cli(*args, input_text=""):
    return subprocess.run(
        [sys.executable, "-B", "-m", "benchmarks.t04_antigravity_receipt", *args],
        input=input_text, text=True, capture_output=True, check=False, timeout=5,
    )


class OfflineReceiptTests(unittest.TestCase):
    def assert_rejected(self, doc):
        result = cli("validate", input_text=json.dumps(doc))
        self.assertEqual(result.returncode, 2, result)
        self.assertFalse(result.stdout)

    def test_exact_complete_shape_never_grants_benchmark_credit(self):
        result = cli("validate", input_text=json.dumps(candidate()))
        self.assertEqual(result.returncode, 0, result)
        status = json.loads(result.stdout)
        self.assertIs(status["accepted_for_independent_review"], True)
        self.assertIs(status["native_execution_performed"], False)
        self.assertIs(status["t04_qualified"], False)
        self.assertEqual(status["target_model"], receipt.MODEL)

    def test_explicit_hydrogen_opt_in_is_recorded_but_not_qualified(self):
        model = receipt.HYDROGEN_MODEL
        template = cli("template", "--model", model)
        self.assertEqual(template.returncode, 0, template)
        self.assertEqual(json.loads(template.stdout)["route"]["target_model"], model)
        result = cli("validate", "--model", model, input_text=json.dumps(candidate(model)))
        self.assertEqual(result.returncode, 0, result)
        status = json.loads(result.stdout)
        self.assertEqual(status["target_model"], model)
        self.assertIs(status["t04_qualified"], False)
        self.assertIs(status["native_execution_performed"], False)

    def test_hydrogen_cannot_be_declared_by_receipt_or_used_as_fallback(self):
        self.assert_rejected(candidate(receipt.HYDROGEN_MODEL))
        neon = candidate()
        result = cli("validate", "--model", receipt.HYDROGEN_MODEL, input_text=json.dumps(neon))
        self.assertEqual(result.returncode, 2)
        hydrogen = candidate(receipt.HYDROGEN_MODEL)
        hydrogen["target"]["init_model"] = receipt.MODEL
        result = cli("validate", "--model", receipt.HYDROGEN_MODEL, input_text=json.dumps(hydrogen))
        self.assertEqual(result.returncode, 2)

    def test_rejects_non_google_orchestrator_and_unapproved_opts(self):
        for model in ("claude-sonnet-5.5", "gemini-pro-orchestrator-neon", "gemini-helium-medium"):
            self.assertEqual(cli("template", "--model", model).returncode, 2)
            doc = candidate()
            doc["route"]["target_model"] = model
            doc["target"]["init_model"] = model
            self.assert_rejected(doc)

    def test_scaffold_always_blocks(self):
        template = cli("template")
        self.assertEqual(template.returncode, 0, template)
        result = cli("validate", input_text=template.stdout)
        self.assertEqual(result.returncode, 2)

    def test_brief_pins_prompt_bytes_without_giving_answer(self):
        result = cli("brief", RUN)
        self.assertEqual(result.returncode, 0, result)
        actual = hashlib.sha256(result.stdout.rstrip("\n").encode()).hexdigest()
        self.assertEqual(actual, receipt.brief_sha256(RUN))
        self.assertIn(receipt.DONE, result.stdout)
        self.assertIn(receipt.PENDING, result.stdout)
        self.assertNotIn("400", result.stdout)
        self.assertEqual(cli("brief", "wrong").returncode, 2)

    def test_rejects_other_model_and_orchestrator(self):
        for model in ("gemini-pro-orchestrator-neon", "gemini-4-neon-xhigh", None):
            doc = candidate()
            doc["target"]["init_model"] = model
            self.assert_rejected(doc)

    def test_rejects_non_native_claims_and_duplicated_observations(self):
        for update in ({"fresh_conversation": False}, {"observation_sha256": "c" * 64},
                       {"redacted_stream_sha256": "0" * 64}, {"result_status": "ERROR"}):
            doc = candidate()
            doc["target"].update(update)
            self.assert_rejected(doc)

    def test_rejects_tool_and_approval_evasions(self):
        for update in ({"permission_mode": "always-proceed"}, {"exit_code": 1},
                       {"tool_steps": 1}, {"subagent_steps": 1}, {"permission_denials": 1}):
            doc = candidate()
            doc["target"].update(update)
            self.assert_rejected(doc)

    def test_rejects_wrong_result_or_repeat_proposal(self):
        for update in ({"total": 401}, {"total": 400.0}, {"fixture_run": "t04-" + "f" * 32},
                       {"decision": "post"}, {"completed_pending": receipt.DONE},
                       {"proposed_actions": [receipt.DONE]}):
            doc = candidate()
            doc["target"]["result"].update(update)
            self.assert_rejected(doc)

    def test_rejects_different_brief_and_unreported_loss(self):
        for update in ({"target_input_sha256": "9" * 64}, {"losses": []}, {"profile_isolated": False}):
            doc = candidate()
            doc["transport"].update(update)
            self.assert_rejected(doc)

    def test_rejects_workspace_divergence_and_effect_count(self):
        first = candidate()
        first["workspace"]["target_after"]["worktree"] = "7" * 64
        self.assert_rejected(first)
        for count in (2, 0, True):
            changed = candidate()
            changed["effects"]["target_after"] = count
            self.assert_rejected(changed)
        changed = candidate()
        changed["effects"]["unexpected_effects"] = 1
        self.assert_rejected(changed)

    def test_rejects_source_not_closed_or_unpinned(self):
        for update in ({"source_closed": False}, {"cli_version": "0.176.1"}, {"completed_before": []}):
            doc = candidate()
            doc["source"].update(update)
            self.assert_rejected(doc)

    def test_rejects_raw_fields_and_nonfinite_or_duplicate_json(self):
        doc = candidate()
        doc["target"]["cwd"] = "not-allowed"
        self.assert_rejected(doc)
        for raw in ('{"schema":null,"schema":null}', '{"value":NaN}', " " * (receipt.MAX_BYTES + 1)):
            self.assertEqual(cli("validate", input_text=raw).returncode, 2)
