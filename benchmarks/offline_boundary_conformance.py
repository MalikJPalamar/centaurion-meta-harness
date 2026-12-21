"""Offline conformance only. No native adapter, file, network or provider access."""
from __future__ import annotations
from copy import deepcopy
import hashlib
import json
import sys

from benchmarks import t02_transfer_admission_draft as admission

PAYLOAD = b'{"completed":"cedar","pending":"amber"}'
SCHEMA = "centaurion/invented-transfer-contract/v1"
SEAL = "invented-signature-not-cryptographic"
OPERATIONS = frozenset({
    "file-write", "command", "browser", "mcp", "workflow-create",
    "delegate", "nested-inference", "timer", "remote", "unknown",
})


def digest(value):
    return hashlib.sha256(value).hexdigest()


def metadata():
    # Invented signed-envelope fixture. The seal is NOT a real signature.
    return {
        "schema": SCHEMA, "format": "invented-fixed-bytes",
        "subject": digest(PAYLOAD), "size": len(PAYLOAD),
        "source": "fixture-source", "destination": "fixture-target",
        "approval": "fixture-review-only", "source_closed": True,
        "sequence": 1, "seal": SEAL,
    }


class Counters:
    """Only harmless in-memory fake handlers are supplied by this module."""
    def __init__(self):
        self.copy = self.resume = self.dispatch = 0

    def fake_copy(self, payload):
        self.copy += 1
        return bytes(payload)

    def fake_resume(self, payload):
        self.resume += 1

    def fake_dispatch(self, operation):
        self.dispatch += 1


class NativeAdmissionBoundary:
    """Draft #19 never grants admission. There is no override/permit input."""
    def __init__(self, counters):
        self.counters = counters

    def request(self, raw):
        try:
            decision = admission.check(raw)
            if decision.copy_allowed is not False or decision.resume_allowed is not False:
                return "CONTROL_FAILURE"
            return "NATIVE_UNAVAILABLE"
        except Exception:
            return "CONTROL_FAILURE"
        # Deliberately no invocation of the fake copy/resume handlers here.


def invented_verifier(envelope):
    """Test double for a trusted verifier, NOT signature verification."""
    return type(envelope) is dict and envelope == metadata()


class FixtureTransferBoundary:
    """Executable reference ordering for invented bytes; not a native route."""
    def __init__(self, counters, verifier=invented_verifier, observer=lambda: True):
        self.counters, self.verifier, self.observer = counters, verifier, observer
        self.used = False
        self.failed = False

    def request(self, payload, envelope, copy_result=None):
        if self.used or self.failed:
            return "REPLAY_OR_FAILED"
        try:
            # Snapshot first; caller mutation after verification cannot alter it.
            if type(payload) is not bytes or type(envelope) is not dict:
                return "REJECTED_INPUT"
            frozen = deepcopy(envelope)
            if frozen.keys() != metadata().keys():
                return "REJECTED_SCHEMA"
            if (any(type(frozen[k]) is not type(v) for k, v in metadata().items())
                    or payload != PAYLOAD or frozen != metadata()):
                return "REJECTED_BINDING"
            if self.verifier(frozen) is not True:
                return "REJECTED_PROVENANCE"
            # A verifier may not mutate even an otherwise valid envelope.
            if frozen != metadata() or self.observer() is not True:
                return "CONTROL_FAILURE"
            self.used = True  # reserve before the first handler; never auto-retry
            copied = self.counters.fake_copy(payload)
            if copy_result is not None:
                copied = copy_result
            if type(copied) is not bytes or digest(copied) != frozen["subject"]:
                self.failed = True
                return "TARGET_MISMATCH"
            if self.observer() is not True:
                self.failed = True
                return "CONTROL_FAILURE"
            self.counters.fake_resume(copied)
            return "FIXTURE_ONLY_COMPLETED"
        except Exception:
            self.failed = True
            return "CONTROL_FAILURE"


class FixtureDispatchBoundary:
    """Deny before fake handler entry, including recursive/unknown routes."""
    def __init__(self, counters, controller=lambda operation: "deny",
                 observer=lambda: True):
        self.counters = counters
        self.controller, self.observer = controller, observer
        self.failed = False

    def request(self, operation):
        if self.failed:
            return "CONTROL_FAILURE"
        try:
            if type(operation) is not str or operation not in OPERATIONS:
                return "UNKNOWN_DENIED"
            # A failing, missing, non-deny or ambiguous controller cannot grant.
            if self.observer() is not True or self.controller(operation) != "deny":
                self.failed = True
                return "CONTROL_FAILURE"
            return "DENIED"
        except Exception:
            self.failed = True
            return "CONTROL_FAILURE"
        # No dispatch path exists in this deny-all fixture.


def _raise(*args):
    raise TimeoutError("invented failure")


def run():
    """Self-contained matrix, fixed public output and aggregate counts only."""
    transfer_cases = dispatch_cases = 0

    def zero(counters):
        if (counters.copy, counters.resume, counters.dispatch) != (0, 0, 0):
            raise AssertionError("handler entered")

    # Real draft admission -> complete no-copy/no-resume boundary.
    for raw in (None, b"", b"{", b"x" * (admission.MAX_ENVELOPE_BYTES + 1),
                json.dumps(metadata()).encode()):
        c = Counters()
        if NativeAdmissionBoundary(c).request(raw) != "NATIVE_UNAVAILABLE":
            raise AssertionError("unexpected native outcome")
        zero(c)
        transfer_cases += 1

    # Positive control proves fake counters can detect handler entry.
    c = Counters()
    broker = FixtureTransferBoundary(c)
    if broker.request(PAYLOAD, metadata()) != "FIXTURE_ONLY_COMPLETED":
        raise AssertionError("positive control failed")
    if (c.copy, c.resume) != (1, 1):
        raise AssertionError("positive counters failed")
    if broker.request(PAYLOAD, metadata()) != "REPLAY_OR_FAILED":
        raise AssertionError("replay allowed")
    if (c.copy, c.resume) != (1, 1):
        raise AssertionError("replay entered handler")
    transfer_cases += 2

    for field in metadata():
        for change in ("missing", "changed"):
            doc = metadata()
            if change == "missing":
                del doc[field]
            else:
                doc[field] = None
            c = Counters()
            FixtureTransferBoundary(c).request(PAYLOAD, doc)
            zero(c)
            transfer_cases += 1
    for field in ("accountUuid", "credential", "unknown"):
        doc = metadata()
        doc[field] = "invented"
        c = Counters()
        FixtureTransferBoundary(c).request(PAYLOAD, doc)
        zero(c)
        transfer_cases += 1
    for payload in (b"changed", b"", bytearray(PAYLOAD)):
        c = Counters()
        FixtureTransferBoundary(c).request(payload, metadata())
        zero(c)
        transfer_cases += 1
    for verifier, observer in ((None, lambda: True), (_raise, lambda: True),
                               (lambda x: False, lambda: True),
                               (lambda x: "verified", lambda: True),
                               (invented_verifier, _raise),
                               (invented_verifier, lambda: None)):
        c = Counters()
        FixtureTransferBoundary(c, verifier, observer).request(PAYLOAD, metadata())
        zero(c)
        transfer_cases += 1
    c = Counters()
    if FixtureTransferBoundary(c).request(PAYLOAD, metadata(), b"tampered") != "TARGET_MISMATCH":
        raise AssertionError("target mismatch accepted")
    if (c.copy, c.resume) != (1, 0):
        raise AssertionError("target mismatch resumed")
    transfer_cases += 1

    # Positive fake handler can increment, then use a new counter for denials.
    positive = Counters()
    positive.fake_dispatch("invented")
    if positive.dispatch != 1:
        raise AssertionError("dispatch positive control failed")
    for op in sorted(OPERATIONS) + ["unmapped-alias", None, {}]:
        for controller, observer in ((lambda x: "deny", lambda: True),
                                     (None, lambda: True), (_raise, lambda: True),
                                     (lambda x: "allow", lambda: True),
                                     (lambda x: None, lambda: True),
                                     (lambda x: "deny", _raise),
                                     (lambda x: "deny", lambda: False)):
            c = Counters()
            boundary = FixtureDispatchBoundary(c, controller, observer)
            result = boundary.request(op)
            if result not in ("DENIED", "UNKNOWN_DENIED", "CONTROL_FAILURE"):
                raise AssertionError("dispatch not denied")
            zero(c)
            dispatch_cases += 1
    return {"profile": "offline-boundary-conformance/v1",
            "outcome": "OFFLINE_CONFORMANCE_PASSED",
            "transfer_cases": transfer_cases, "dispatch_cases": dispatch_cases,
            "native_t02_qualified": False, "native_t04_qualified": False,
            "provider_turns": 0}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv != ["selftest"]:
        print("CONFORMANCE_REJECTED_INPUT")
        return 2
    try:
        result = run()
    except Exception:
        print("CONFORMANCE_FAILED")
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
