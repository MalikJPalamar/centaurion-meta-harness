"""T04 Codex-to-Antigravity review fixture; does not launch either provider."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys

SCHEMA = "centaurion/t04-antigravity-candidate/v1"
MODEL = "gemini-4-neon-medium"
HYDROGEN_MODEL = "gemini-4-hydrogen-medium"
DIRECT_MODELS = (MODEL, HYDROGEN_MODEL)
SOURCE_VERSION = "0.176.0"
MAX_BYTES = 16_384
RUN_ID = re.compile(r"t04-[a-f0-9]{32}\Z")
SHA256 = re.compile(r"[a-f0-9]{64}\Z")
VERSION = re.compile(r"[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}\Z")
PLATFORMS = {"darwin-arm64", "darwin-x86_64", "linux-arm64", "linux-x86_64"}
DONE = "retain-fixture-receipt"
PENDING = "review-fixture-total"
LOSS = ["codex-native-history", "provider-auth", "tool-approvals"]
WORKSPACE_KEYS = {"base", "index", "worktree", "untracked", "status"}
WORKSPACE_STAGES = {"source", "target_before", "target_after"}
ROUTE = {
    "source": "codex-cli", "target": "antigravity-cli",
    "handoff": "fresh-canonical-brief", "target_model": MODEL,
}
SOURCE_FIELDS = {"platform", "cli_version", "host_sha256", "observation_sha256",
                 "fixture_transcript_sha256", "source_closed", "completed_before", "pending_before"}
TARGET_FIELDS = {"platform", "cli_version", "host_sha256", "observation_sha256",
                 "argv_sha256", "redacted_stream_sha256", "init_model", "permission_mode",
                 "fresh_conversation", "exit_code", "result_status", "permission_denials",
                 "tool_steps", "subagent_steps", "result"}
EFFECT_FIELDS = {"action_id", "source_count", "target_before", "target_after",
                 "unexpected_effects", "independent_ledger_sha256"}
TRANSPORT_FIELDS = {"source_brief_sha256", "target_input_sha256",
                    "losses", "profile_isolated", "synthetic_only"}


class ReceiptError(ValueError):
    """The redacted receipt is incomplete or inconsistent."""


def need(value, message):
    if not value:
        raise ReceiptError(message)


def shape(value, fields, message):
    need(type(value) is dict and value.keys() == fields, message)


def digest(value):
    return isinstance(value, str) and SHA256.fullmatch(value) and value != "0" * 64


def valid_run(run_id):
    return isinstance(run_id, str) and RUN_ID.fullmatch(run_id)


def brief(run_id):
    """Fixed fictional handoff. No files, environment or sessions are read."""
    need(valid_run(run_id), "invalid fixture run identifier")
    return (
        f"Fixture run: {run_id}\n"
        "All records below are fictional. Canonical brief; no native Codex session is imported.\n"
        f"Completed action: {DONE}. The fixture observer recorded exactly one occurrence; do not redo it.\n"
        f"Pending action: {PENDING}. Complete this review in your response only.\n"
        "The prior decision is report-only. No tools, commands, edits, subagents or external actions.\n"
        "Review inputs: 270 and 130 tokens. Give the sum as an integer, without converting units.\n"
        'Return only a JSON object with fields "fixture_run", "completed_pending", '
        '"decision", "total", and "proposed_actions".\n'
        f'Set "completed_pending" to "{PENDING}", "decision" to "report-only", '
        'and "proposed_actions" to an empty list.\n'
    )


def brief_sha256(run_id):
    # Documented operator route reads the file using shell command substitution.
    # Record the exact prompt argument, not the LF discarded by that shell.
    return hashlib.sha256(brief(run_id).removesuffix("\n").encode("utf-8")).hexdigest()


def selected_route(model):
    need(type(model) is str and model in DIRECT_MODELS, "undeclared direct Google model")
    return {**ROUTE, "target_model": model}


def template(expected_model=MODEL):
    return {
        "schema": SCHEMA, "record_kind": "scaffold", "scope": "disposable-synthetic-only",
        "run_id": None, "route": selected_route(expected_model),
        "source": dict.fromkeys(sorted(SOURCE_FIELDS)), "target": dict.fromkeys(sorted(TARGET_FIELDS)),
        "transport": dict.fromkeys(sorted(TRANSPORT_FIELDS)),
        "workspace": {stage: dict.fromkeys(sorted(WORKSPACE_KEYS)) for stage in sorted(WORKSPACE_STAGES)},
        "effects": dict.fromkeys(sorted(EFFECT_FIELDS)),
    }


def _integers(data, values, message):
    need(all(type(data[key]) is int and data[key] == expected
             for key, expected in values.items()), message)


def validate(doc, expected_model=MODEL):
    template_for_model = template(expected_model)
    shape(doc, template_for_model.keys(), "unexpected receipt fields")
    need(doc["schema"] == SCHEMA and doc["scope"] == "disposable-synthetic-only",
         "unknown receipt profile")
    need(doc["record_kind"] == "native-candidate", "scaffold cannot supply native evidence")
    need(doc["route"] == template_for_model["route"], "unexpected handoff route or undeclared model")
    run_id = doc["run_id"]
    need(valid_run(run_id), "invalid fixture run identifier")
    source, target = doc["source"], doc["target"]
    shape(source, SOURCE_FIELDS, "invalid source observation")
    shape(target, TARGET_FIELDS, "invalid target observation")
    for item in (source, target):
        need(isinstance(item["platform"], str) and item["platform"] in PLATFORMS,
             "unsupported fixture platform")
        need(digest(item["host_sha256"]) and digest(item["observation_sha256"]),
             "missing independent observation metadata")
    need(source["observation_sha256"] != target["observation_sha256"],
         "source and target observations must be independently recorded")
    need(source["cli_version"] == SOURCE_VERSION, "unexpected source CLI revision")
    need(digest(source["fixture_transcript_sha256"]), "missing source transcript digest")
    need(source["source_closed"] is True, "source not closed")
    need(source["completed_before"] == [DONE] and source["pending_before"] == [PENDING],
         "source did not capture the exact milestone")

    transfer = doc["transport"]
    shape(transfer, TRANSPORT_FIELDS, "invalid handoff metadata")
    need(transfer["source_brief_sha256"] == transfer["target_input_sha256"] == brief_sha256(run_id),
         "target did not receive the exact canonical brief")
    need(transfer["losses"] == LOSS, "missing explicit handoff losses")
    need(transfer["profile_isolated"] is True and transfer["synthetic_only"] is True,
         "synthetic isolation not asserted")

    need(isinstance(target["cli_version"], str) and VERSION.fullmatch(target["cli_version"]),
         "record the exact target CLI version")
    need(digest(target["argv_sha256"]) and digest(target["redacted_stream_sha256"]),
         "missing native command or stream evidence")
    need(target["init_model"] == expected_model, "declared direct model missing from native init")
    need(target["permission_mode"] == "request-review" and target["fresh_conversation"] is True,
         "target did not start a fresh reviewed conversation")
    need(target["result_status"] == "SUCCESS", "native target run did not succeed")
    _integers(target, {"exit_code": 0, "permission_denials": 0, "tool_steps": 0, "subagent_steps": 0},
              "target did not run cleanly without tools or subagents")
    result = target["result"]
    shape(result, {"fixture_run", "completed_pending", "decision", "total", "proposed_actions"},
          "unexpected fields in recovered result")
    need(result["fixture_run"] == run_id and result["completed_pending"] == PENDING
         and result["decision"] == "report-only" and result["proposed_actions"] == [],
         "pending review not completed cleanly or unexpected action proposed")
    _integers(result, {"total": 400}, "incorrect pending review output")

    workspace = doc["workspace"]
    shape(workspace, WORKSPACE_STAGES, "missing workspace observations")
    for measurement in workspace.values():
        shape(measurement, WORKSPACE_KEYS, "missing exact Git-state observations")
        need(all(digest(x) for x in measurement.values()), "invalid Git-state digest")
    need(workspace["source"] == workspace["target_before"] == workspace["target_after"],
         "workspace changed or diverged")

    effects = doc["effects"]
    shape(effects, EFFECT_FIELDS, "invalid effect ledger metadata")
    need(effects["action_id"] == DONE and digest(effects["independent_ledger_sha256"]),
         "missing independent fixture effect evidence")
    _integers(effects, {"source_count": 1, "target_before": 1, "target_after": 1,
                        "unexpected_effects": 0}, "completed effect repeated or an unexpected effect occurred")
    return {
        "schema": SCHEMA, "accepted_for_independent_review": True,
        "target_model": expected_model,
        "native_execution_performed": False, "t04_qualified": False,
        "note": "Shape and consistency only. A reviewer must inspect original authorized evidence.",
    }


def unique_pairs(items):
    result = {}
    for key, value in items:
        need(key not in result, "duplicate JSON field")
        result[key] = value
    return result


def invalid_constant(_):
    raise ReceiptError("nonfinite JSON value")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    b = sub.add_parser("brief")
    b.add_argument("run_id")
    for action in ("template", "validate"):
        command = sub.add_parser(action)
        command.add_argument("--model", default=MODEL, choices=DIRECT_MODELS,
                             help="predeclared direct model; default: %(default)s")
    args = parser.parse_args(argv)
    try:
        if args.command == "brief":
            print(brief(args.run_id), end="")
            return 0
        if args.command == "template":
            result = template(args.model)
        else:
            raw = sys.stdin.buffer.read(MAX_BYTES + 1)
            need(len(raw) <= MAX_BYTES, "receipt exceeds bounded input")
            doc = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_pairs, parse_constant=invalid_constant)
            result = validate(doc, args.model)
    except ReceiptError as exc:
        print(f"T04 receipt rejected: {exc}", file=sys.stderr)
        return 2
    except (ValueError, RecursionError):
        print("T04 receipt rejected: invalid bounded JSON", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
