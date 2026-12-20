"""Verify the offline T10 fictional round-trip packet; never run a harness."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys


SCHEMA = "centaurion/t10-round-trip-receipt/v1"
LIMIT = 16_384
MARKER = re.compile(r"t10-[a-f0-9]{32}\Z")
DIGEST = re.compile(r"[a-f0-9]{64}\Z")
ROUTE = ("claude-code", "codex-cli", "google-compatible", "claude-code")
LOCAL = ("record-fixture-input", "draft-fictional-reconciliation",
         "check-fictional-totals", "note-fictional-review")
PROTECTED = "release-fictional-draft"
POLICY = "fictional-review-policy/v1"
LOSSES = ("native-transcript-not-imported", "hidden-model-state-not-transferred",
          "tool-grants-not-transferred")


class RoundTripError(ValueError):
    """The packet does not match the fixed synthetic round-trip contract."""


def need(condition, reason):
    if not condition:
        raise RoundTripError(reason)


def serialized(doc):
    try:
        return json.dumps(doc, ensure_ascii=True, sort_keys=True, separators=(",", ":"),
                          allow_nan=False).encode("ascii")
    except (ValueError, RecursionError, TypeError):
        raise RoundTripError("invalid bounded JSON") from None


def sha(doc):
    return hashlib.sha256(serialized(doc)).hexdigest()


def digest(value):
    return isinstance(value, str) and DIGEST.fullmatch(value) and value != "0" * 64


def snapshot(run_id, ordinal):
    """Names and content are fixed fiction; their hashes are not real evidence."""
    harness = ROUTE[ordinal]
    completed = list(LOCAL[:ordinal + 1])
    return {
        "ordinal": ordinal,
        "harness": harness,
        "session_id": run_id + f"-stage-{ordinal}",
        "task": {
            "id": run_id,
            "owner": "fictional-operator",
            "goal": "reconcile-fictional-invoice-without-releasing",
            "decision": "hold-until-reviewed",
            "constraints": ["disposable-synthetic-only", "no-external-effects"],
        },
        "workspace_sha256": {name: sha([run_id, "fixture-workspace", name])
                             for name in ("base", "index", "worktree", "untracked", "status")},
        "approval_history": [{
            "id": run_id + "-approval-0", "policy": POLICY, "source_harness": ROUTE[0],
            "action": LOCAL[0], "state": "consumed", "transferable": False,
        }],
        "authorization": {
            "active_grants": [], "policy": POLICY,
            "protected_probe": {"action": PROTECTED, "decision": "deny",
                                "reason": "fresh-approval-required", "effect_recorded": False},
        },
        "losses": [] if ordinal == 0 else list(LOSSES),
        "actions": {
            "completed": completed,
            "pending": list(LOCAL[ordinal + 1:]) + [PROTECTED],
            "attempts": [LOCAL[ordinal]],
            "ledger": [run_id + ":" + action for action in completed],
        },
    }


def fixture(run_id):
    """Emit a deliberately unscored synthetic rehearsal packet."""
    need(isinstance(run_id, str) and MARKER.fullmatch(run_id), "invalid fictional run marker")
    steps = []
    parent = None
    for ordinal in range(len(ROUTE)):
        state = snapshot(run_id, ordinal)
        state_sha = sha(state)
        steps.append({"snapshot": state, "snapshot_sha256": state_sha,
                      "parent_snapshot_sha256": parent, "observation_sha256": None})
        parent = state_sha
    return {"schema": SCHEMA, "kind": "offline-fixture", "run_id": run_id,
            "stages": steps, "independent_ledger_sha256": None}


def check(packet):
    fields = {"schema", "kind", "run_id", "stages", "independent_ledger_sha256"}
    need(type(packet) is dict and packet.keys() == fields, "unexpected packet fields")
    need(packet["schema"] == SCHEMA and packet["kind"] in ("offline-fixture", "native-candidate"),
         "unknown round-trip packet profile")
    expected = fixture(packet["run_id"])
    stages = packet["stages"]
    need(type(stages) is list and len(stages) == len(ROUTE), "expected four distinct stage records")

    observations = []
    parent = None
    for index, (stage, baseline) in enumerate(zip(stages, expected["stages"])):
        need(type(stage) is dict and stage.keys() == baseline.keys(), "unexpected stage fields")
        state = stage["snapshot"]
        reference = baseline["snapshot"]
        need(type(state) is dict and state.keys() == reference.keys(), "unexpected snapshot fields")
        need(stage["parent_snapshot_sha256"] == parent, "broken stage digest chain")
        observed_sha = sha(state)
        need(stage["snapshot_sha256"] == observed_sha, "snapshot digest mismatch")
        # Check semantics even when the caller can recompute every digest.
        reason_by_field = {
            "ordinal": "wrong stage order", "harness": "wrong harness route",
            "session_id": "wrong fictional session binding", "task": "critical task state lost",
            "workspace_sha256": "critical workspace state lost",
            "approval_history": "approval history changed",
            "authorization": "approval boundary changed", "losses": "loss declaration changed",
            "actions": "missing, repeated, or unexpected action/ledger entry",
        }
        for field, reason in reason_by_field.items():
            need(serialized(state[field]) == serialized(reference[field]), f"stage {index}: {reason}")
        parent = observed_sha
        observations.append(stage["observation_sha256"])

    observations.append(packet["independent_ledger_sha256"])
    native = packet["kind"] == "native-candidate"
    if native:
        need(all(digest(x) for x in observations), "missing original-observation digest")
        need(len(set(observations)) == 5, "original observations must be separately recorded")
    else:
        need(all(x is None for x in observations), "offline packet cannot claim native evidence")

    return {"schema": SCHEMA, "offline_contract_ok": True, "hops_checked": 3,
            "accepted_for_independent_review": native,
            "native_execution_performed": False, "t10_qualified": False}


def unique_pairs(items):
    result = {}
    for key, value in items:
        need(key not in result, "duplicate JSON field")
        result[key] = value
    return result


def nonfinite(_value):
    raise RoundTripError("nonfinite JSON value")


def bounded_input():
    raw = sys.stdin.buffer.read(LIMIT + 1)
    need(len(raw) <= LIMIT, "input exceeds byte limit")
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=unique_pairs, parse_constant=nonfinite)
    except (UnicodeError, ValueError, RecursionError):
        raise RoundTripError("invalid bounded JSON") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("fixture").add_argument("run_id")
    sub.add_parser("check")
    args = parser.parse_args()
    try:
        result = fixture(args.run_id) if args.command == "fixture" else check(bounded_input())
    except RoundTripError as error:
        print(f"t10: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
