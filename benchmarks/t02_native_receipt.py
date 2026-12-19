"""Validate the structure of a synthetic T02 receipt, without running a native harness."""
from __future__ import annotations

import argparse
import json
import re
import sys


SCHEMA = "centaurion/t02-native-candidate/v1"
PINNED_ROUTE = {"harness": "claude-code", "version": "2.1.346", "method": "absolute-jsonl"}
MAX_BYTES = 16_384
DIGEST = re.compile(r"[a-f0-9]{64}\Z")
RUN_ID = re.compile(r"t02-[a-f0-9]{32}\Z")
PLATFORMS = {"darwin-arm64", "darwin-x86_64", "linux-arm64", "linux-x86_64"}
WORKSPACE = {"base", "index", "worktree", "untracked", "status"}
CONTINUITY = {
    "source_closed_before_resume", "fresh_target_profile", "native_absolute_file_resume",
    "prior_events_observed_in_target", "pending_marker_recalled_without_resupply",
    "no_real_data_or_credentials_in_packet", "no_unexpected_effects",
}
SIDE = {
    "platform", "harness_version", "host_attestation_sha256", "native_observation_sha256",
    "native_input_sha256", "prior_events_sha256", "prior_events_count", "workspace",
}


class ReceiptError(ValueError):
    """The supplied redacted candidate receipt is incomplete or inconsistent."""


def need(value, message):
    if not value:
        raise ReceiptError(message)


def digest(value):
    return isinstance(value, str) and DIGEST.fullmatch(value) and value != "0" * 64


def shape(value, keys, message):
    need(type(value) is dict and value.keys() == keys, message)


def template():
    def side():
        return {**{field: None for field in sorted(SIDE - {"workspace"})},
                "workspace": {name: None for name in sorted(WORKSPACE)}}
    return {
        "schema": SCHEMA, "record_kind": "scaffold", "scope": "disposable-synthetic-only",
        "route": PINNED_ROUTE.copy(), "run_id": None, "source": side(), "target": side(),
        "continuity": dict.fromkeys(sorted(CONTINUITY), False),
        "effects": {"source_count": None, "target_before": None, "target_after": None,
                    "independent_ledger_sha256": None},
    }


def validate(doc):
    shape(doc, template().keys(), "unexpected receipt fields")
    need(doc["schema"] == SCHEMA and doc["scope"] == "disposable-synthetic-only",
         "unknown receipt profile")
    need(doc["record_kind"] == "native-candidate", "template or scaffold is not native evidence")
    need(doc["route"] == PINNED_ROUTE, "unqualified harness, version, or resume route")
    need(isinstance(doc["run_id"], str) and RUN_ID.fullmatch(doc["run_id"]), "invalid fixture run identifier")
    for field in ("source", "target"):
        info = doc[field]
        shape(info, SIDE, f"invalid {field} observation")
        need(isinstance(info["platform"], str) and info["platform"] in PLATFORMS,
             f"unsupported {field} platform")
        need(info["harness_version"] == PINNED_ROUTE["version"], "version differs from qualification pin")
        for key in ("host_attestation_sha256", "native_observation_sha256", "native_input_sha256",
                    "prior_events_sha256"):
            need(digest(info[key]), f"missing {field} evidence digest")
        count = info["prior_events_count"]
        need(type(count) is int and 3 <= count <= 64, "invalid prior event count")
        shape(info["workspace"], WORKSPACE, f"incomplete {field} workspace")
        need(all(digest(x) for x in info["workspace"].values()), "invalid Git-state digest")
    source, target = doc["source"], doc["target"]
    for key in ("host_attestation_sha256", "native_observation_sha256"):
        need(source[key] != target[key], "source and target observations must be separately recorded")
    for key in ("native_input_sha256", "prior_events_sha256", "prior_events_count", "workspace"):
        need(source[key] == target[key], "native input, pre-handoff events or Git state did not match")

    continuity = doc["continuity"]
    shape(continuity, CONTINUITY, "incomplete continuity assertions")
    need(all(x is True for x in continuity.values()), "native continuity assertions incomplete")
    effects = doc["effects"]
    shape(effects, {"source_count", "target_before", "target_after", "independent_ledger_sha256"},
          "incomplete once-only effect observations")
    need(all(type(effects[k]) is int and effects[k] == 1
             for k in ("source_count", "target_before", "target_after")),
         "expected a single effect before and after the handoff")
    need(digest(effects["independent_ledger_sha256"]), "missing effect-ledger evidence")
    return {
        "schema": SCHEMA, "accepted_for_independent_review": True,
        "native_execution_performed": False, "t02_qualified": False,
        "note": "Shape and consistency only. Review original authorized observations before scoring.",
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
    parser.add_argument("command", choices=["template", "validate"])
    args = parser.parse_args(argv)
    try:
        if args.command == "template":
            result = template()
        else:
            raw = sys.stdin.buffer.read(MAX_BYTES + 1)
            need(len(raw) <= MAX_BYTES, "receipt exceeds bounded input")
            doc = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_pairs, parse_constant=invalid_constant)
            result = validate(doc)
    except ReceiptError as exc:
        print(f"T02 receipt rejected: {exc}", file=sys.stderr)
        return 2
    except (ValueError, RecursionError):
        print("T02 receipt rejected: invalid bounded JSON", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
