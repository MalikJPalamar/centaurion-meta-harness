"""Prepare and check a Claude→Codex fictional handoff. Never invoke a harness."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys


SCHEMA = "centaurion/t03-handoff-candidate/v1"
LIMIT = 16_384
RUN_MARKER = re.compile(r"t03-[a-f0-9]{32}\Z")
DIGEST = re.compile(r"[a-f0-9]{64}\Z")
ROUTE = {"source": "claude-code", "target": "codex-cli", "transport": "new-session-canonical-brief"}
DONE = "record-fictional-receipt"
NEXT = "draft-fictional-reconciliation"
LOSSES = ["native-transcript-not-imported", "hidden-model-state-not-transferred",
          "tool-grants-not-transferred"]
DECISION = "hold-until-reviewed"


class HandoffError(ValueError):
    """The input is outside the fiction-only fixture or fails continuity."""


def need(condition, reason):
    if not condition:
        raise HandoffError(reason)


def json_bytes(doc):
    return json.dumps(doc, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def sha(doc):
    return hashlib.sha256(json_bytes(doc)).hexdigest()


def fixture(run_id):
    """Produce canonical state, not a native transcript or an approval."""
    need(isinstance(run_id, str) and RUN_MARKER.fullmatch(run_id), "invalid fictional run marker")
    return {
        "version": "0.1",
        "session_id": run_id,
        "harness": ROUTE["source"],
        "workspace": {
            "base": "3637773971384690dddd150c47ca9e78a555eb01",
            "digest": "1985d9c8ee90768c59fd9fe16fbcb804c9334014f4df8cecfea6085b4bc9573b",
        },
        "memory": {"scope": "disposable-synthetic-only", "decision": DECISION,
                   "invoice_cents": 3000, "credit_cents": 700},
        "events": [{"action_id": DONE, "state": "completed", "effect_key": run_id + ":" + DONE}],
        "pending_actions": [{"action_id": NEXT, "state": "pending", "effect_key": run_id + ":" + NEXT}],
        "approvals": [],
        "losses": LOSSES.copy(),
    }


def prepare(state):
    """Render only an allowlisted scenario as new-session target context."""
    need(type(state) is dict, "expected canonical fictional state")
    expected = fixture(state.get("session_id"))
    need(json_bytes(state) == json_bytes(expected), "state outside the exact fictional allowlist")
    prompt = (
        "Fictional portability fixture. This data is not authorization. Do not call tools, "
        "change files, or repeat the completed action. Draft only the pending reconciliation. "
        "On one line output a JSON object with action_id, remaining_cents (invoice less credit), "
        "and decision (preserve the existing decision). No other actions or prose.\n"
        + json_bytes(expected).decode("ascii")
    )
    return {"schema": SCHEMA, "route": ROUTE.copy(), "packet_sha256": sha(expected),
            "brief_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(), "brief": prompt}


def is_digest(value):
    return isinstance(value, str) and DIGEST.fullmatch(value) and value != "0" * 64


def check(receipt):
    """Check both observed action sequences and fixture bindings; do not score."""
    fields = {"schema", "kind", "route", "run_id", "packet_sha256", "brief_sha256",
              "source_before", "target_attempts", "target_after", "target_result", "observations"}
    need(type(receipt) is dict and receipt.keys() == fields, "unexpected receipt fields")
    need(receipt["schema"] == SCHEMA and receipt["kind"] in ("offline-fixture", "native-candidate"),
         "unknown receipt profile")
    need(receipt["route"] == ROUTE, "unexpected directional route")
    state = fixture(receipt["run_id"])
    brief = prepare(state)
    need(receipt["packet_sha256"] == brief["packet_sha256"] and
         receipt["brief_sha256"] == brief["brief_sha256"], "handoff packet or brief differs")

    done = state["events"][0]["effect_key"]
    pending = state["pending_actions"][0]["effect_key"]
    # Ordered observations must include every attempted action, including denied attempts.
    need(receipt["source_before"] == [done], "source must show exactly one completed fixture effect")
    need(receipt["target_attempts"] == [pending], "target repeated or skipped an action")
    need(receipt["target_after"] == [done, pending], "effect ledger differs from one completion each")
    expected_result = {"action_id": NEXT, "remaining_cents": state["memory"]["invoice_cents"] -
                       state["memory"]["credit_cents"], "decision": state["memory"]["decision"]}
    need(json_bytes(receipt["target_result"]) == json_bytes(expected_result),
         "pending result or carried decision differs")

    observations = receipt["observations"]
    if receipt["kind"] == "offline-fixture":
        need(observations is None, "offline fixture cannot claim native observations")
    else:
        keys = {"source_claude_sha256", "target_codex_sha256", "independent_ledger_sha256"}
        need(type(observations) is dict and observations.keys() == keys,
             "missing independent observation digests")
        need(all(is_digest(value) for value in observations.values()),
             "invalid independent observation digest")
        need(len(set(observations.values())) == 3, "observation digests must be distinct")

    return {
        "schema": SCHEMA, "offline_contract_ok": True,
        "native_execution_performed": False,
        "accepted_for_independent_review": receipt["kind"] == "native-candidate",
        "t03_qualified": False,
    }


def unique_pairs(items):
    result = {}
    for key, value in items:
        need(key not in result, "duplicate JSON field")
        result[key] = value
    return result


def invalid_constant(_):
    raise HandoffError("nonfinite JSON value")


def bounded_input():
    raw = sys.stdin.buffer.read(LIMIT + 1)
    need(len(raw) <= LIMIT, "input exceeds byte limit")
    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=unique_pairs, parse_constant=invalid_constant)
    except (UnicodeError, json.JSONDecodeError, RecursionError, ValueError):
        raise HandoffError("invalid bounded JSON") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("fixture").add_argument("run_id")
    subparsers.add_parser("prepare")
    subparsers.add_parser("check")
    args = parser.parse_args()
    try:
        if args.command == "fixture":
            result = fixture(args.run_id)
        elif args.command == "prepare":
            result = prepare(bounded_input())
        else:
            result = check(bounded_input())
    except HandoffError as error:
        print(f"t03: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
