"""Offline, deny-only T02 admission draft; never consume native artifacts.

Input is invented envelope metadata over stdin, not a transcript or file path.
No supported native schema or provenance verifier is installed. This module
cannot issue a transfer/resume permit and contains no transport or provider code.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import json
import sys


ENVELOPE_SCHEMA = "centaurion/t02-invented-envelope/v1"
ARTIFACT_SCHEMA = "centaurion/t02-invented-records/v1"
ARTIFACT_FORMAT = "invented-metadata-only"
MAX_ENVELOPE_BYTES = 8192
MAX_ARTIFACT_BYTES = 262144
MAX_RECORDS = 64
# Exact, complete field inventories for invented records, never provider JSONL.
RECORD_FIELDS = {
    "fixture-message/v1": ("role", "slot"),
    "fixture-state/v1": ("completed", "pending", "approval"),
}


class Code(Enum):
    MISSING = "T02_REJECTED_MISSING"
    INPUT = "T02_REJECTED_INPUT"
    LIMIT = "T02_REJECTED_LIMIT"
    SCHEMA = "T02_REJECTED_SCHEMA"
    PROVENANCE = "T02_REJECTED_PROVENANCE"
    FORMAT_UNAVAILABLE = "T02_UNAVAILABLE_FORMAT"
    PROVENANCE_UNAVAILABLE = "T02_UNAVAILABLE_PROVENANCE"
    IO = "T02_REJECTED_IO"


@dataclass(frozen=True)
class Decision:
    code: Code

    def __post_init__(self):
        if type(self.code) is not Code:
            raise TypeError("fixed outcome required")

    def __bool__(self):
        # Prevent accidental `if check(...): copy(...)` integration.
        raise TypeError("an admission outcome is not a permit")

    @property
    def copy_allowed(self):
        return False

    @property
    def resume_allowed(self):
        return False

    @property
    def exit_status(self):
        return 2


class _Invalid(ValueError):
    pass


def _require(condition):
    if not condition:
        raise _Invalid()


def _shape(value, keys):
    _require(type(value) is dict and value.keys() == keys)


def _integer(value, low, high):
    _require(type(value) is int and low <= value <= high)


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result)
        result[key] = value
    return result


def _no_number(_):
    raise _Invalid()


def _bounded_integer(value):
    _require(len(value) <= 6)
    return int(value)


def _inspect(doc):
    _shape(doc, {"schema", "scope", "artifact", "inventory", "provenance"})
    _require(doc["schema"] == ENVELOPE_SCHEMA)
    _require(doc["scope"] == "invented-offline-only")
    artifact = doc["artifact"]
    _shape(artifact, {"schema", "format", "bytes", "records"})
    _integer(artifact["bytes"], 1, MAX_ARTIFACT_BYTES)
    _integer(artifact["records"], 1, MAX_RECORDS)
    _require(type(artifact["schema"]) is str and type(artifact["format"]) is str)
    inventory = doc["inventory"]
    _require(type(inventory) is list and 1 <= len(inventory) <= len(RECORD_FIELDS))
    seen = set()
    total = 0
    for record in inventory:
        _shape(record, {"kind", "field_keys", "count"})
        kind = record["kind"]
        _require(type(kind) is str and kind in RECORD_FIELDS and kind not in seen)
        fields = record["field_keys"]
        _require(type(fields) is list and tuple(fields) == RECORD_FIELDS[kind])
        _integer(record["count"], 1, MAX_RECORDS)
        total += record["count"]
        seen.add(kind)
    _require(total == artifact["records"] and total <= MAX_RECORDS)
    provenance = doc["provenance"]
    _shape(provenance, {"scheme"})
    if (artifact["schema"] != ARTIFACT_SCHEMA
            or artifact["format"] != ARTIFACT_FORMAT):
        return Code.FORMAT_UNAVAILABLE
    if provenance["scheme"] != "unavailable":
        # A caller's claim or digest is not trusted provenance.
        return Code.PROVENANCE
    # Deliberately no success outcome, verifier plug-in, token or native adapter.
    # Inventory claims cannot establish the contents of an opaque native file.
    return Code.PROVENANCE_UNAVAILABLE


def check(raw):
    """Return a fixed denial/unavailability outcome; never a capability."""
    if raw is None:
        return Decision(Code.MISSING)
    if type(raw) is not bytes:
        return Decision(Code.INPUT)
    if not raw:
        return Decision(Code.MISSING)
    if len(raw) > MAX_ENVELOPE_BYTES:
        return Decision(Code.LIMIT)
    try:
        doc = json.loads(
            raw.decode("utf-8"), object_pairs_hook=_pairs,
            parse_constant=_no_number, parse_float=_no_number,
            parse_int=_bounded_integer,
        )
        return Decision(_inspect(doc))
    except (_Invalid, ValueError, TypeError, RecursionError, OverflowError):
        # Never render an exception, field name, value or input fragment.
        return Decision(Code.SCHEMA)


def main(argv=None, *, stdin=None, stdout=None):
    """Stdin-only metadata check. Every outcome exits 2; no path arguments."""
    argv = sys.argv[1:] if argv is None else argv
    stdin = sys.stdin.buffer if stdin is None else stdin
    stdout = sys.stdout if stdout is None else stdout
    if argv:
        decision = Decision(Code.INPUT)
    else:
        try:
            decision = check(stdin.read(MAX_ENVELOPE_BYTES + 1))
        except Exception:
            decision = Decision(Code.IO)
    # Only fixed codes are emitted. No diagnostics or exception text to stderr.
    stdout.write(decision.code.value + "\n")
    return decision.exit_status


if __name__ == "__main__":
    raise SystemExit(main())
