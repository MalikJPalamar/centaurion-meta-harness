"""Evaluate a restore request under both pinned Cedar and OPA/Rego policies.

This module evaluates trusted caller facts. It neither verifies the signature,
claims an approval nonce, nor performs a restore.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

CEDAR_VERSION = "4.14.1"
OPA_VERSION = "1.11.0"
DEFAULT_POLICIES = Path(__file__).resolve().parents[1] / "policies"
_FACT_FRESHNESS = timedelta(seconds=30)
_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}\Z")
_DIGEST = re.compile(r"[a-f0-9]{64}\Z")
_MAX_POLICY_BYTES = 1 << 20


@dataclass(frozen=True)
class RestoreRequest:
    principal: str
    action: str
    workspace: str
    artifact_sha256: str
    nonce: str


@dataclass(frozen=True)
class RestoreApproval:
    request: RestoreRequest
    expires_at: datetime
    approval_id: str


@dataclass(frozen=True)
class VerifiedRestoreFacts:
    signature_verified: bool
    schema_valid: bool
    approval: RestoreApproval | None
    replay_detected: bool
    asserted_at: datetime
    expected_policy_version: str


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    code: str
    policy_version: str | None = None
    evidence: dict[str, str] = field(default_factory=dict)


def _token(value: object) -> bool:
    return type(value) is str and _TOKEN.fullmatch(value) is not None


def _digest(value: object) -> bool:
    return type(value) is str and _DIGEST.fullmatch(value) is not None


def _utc(value: object) -> datetime | None:
    if type(value) is not datetime or value.tzinfo is None or value.utcoffset() is None:
        return None
    return value.astimezone(timezone.utc)


def _policy_snapshot(directory: Path) -> tuple[bytes, bytes, str]:
    def read(name: str) -> bytes:
        with (directory / name).open("rb") as handle:
            value = handle.read(_MAX_POLICY_BYTES + 1)
        if not value or len(value) > _MAX_POLICY_BYTES:
            raise ValueError("Missing or oversized policy")
        return value

    cedar, rego = read("authorization.cedar"), read("governance.rego")
    digest = hashlib.sha256()
    for part in (b"centaurion-restore-policy-v1", CEDAR_VERSION.encode(),
                 OPA_VERSION.encode(), cedar, rego):
        digest.update(len(part).to_bytes(8, "big"))
        digest.update(part)
    return cedar, rego, digest.hexdigest()


def policy_version(policies_dir: Path = DEFAULT_POLICIES) -> str:
    """Fingerprint a trusted deployment's exact paired policy bytes and versions.

    Only owner-controlled setup should learn the expected policy version this
    way; importers must never learn their expected version from a bundle.
    """
    return _policy_snapshot(policies_dir)[2]


def _run(arguments: list[str], cwd: Path, input_text: str = "") -> subprocess.CompletedProcess:
    return subprocess.run(
        arguments, cwd=cwd, input=input_text, capture_output=True,
        encoding="utf-8", errors="strict", timeout=5, check=False,
        env={"PATH": os.defpath, "LANG": "C", "LC_ALL": "C", "HOME": str(cwd)},
    )


def _allow_cedar(result: subprocess.CompletedProcess) -> bool:
    # Cedar CLI 4.14.1 prints policy evaluation errors after the decision.
    # An ALLOW followed by a diagnostic is therefore not a usable allow.
    if result.returncode == 0 and not result.stderr.strip() and result.stdout.strip() == "ALLOW":
        return True
    if result.returncode == 2 and not result.stderr.strip() and result.stdout.strip() == "DENY":
        return False
    raise ValueError("Unexpected Cedar output")


def _allow_opa(result: subprocess.CompletedProcess) -> bool:
    if result.returncode != 0 or result.stderr.strip():
        raise ValueError("OPA evaluation failure")
    decision = result.stdout.strip()
    if decision not in ("true", "false"):
        raise ValueError("OPA returned no exact boolean")
    return decision == "true"


@dataclass(frozen=True)
class PolicyGate:
    # Executables and policy directory are trusted deployment configuration,
    # never selected by a restore request or serialized portable state.
    cedar: Path
    opa: Path
    policies_dir: Path = DEFAULT_POLICIES

    def evaluate(self, request: RestoreRequest, facts: VerifiedRestoreFacts) -> PolicyDecision:
        version = None
        try:
            if type(request) is not RestoreRequest or type(facts) is not VerifiedRestoreFacts:
                return PolicyDecision(False, "invalid_facts")
            if (
                not all(_token(value) for value in (request.principal, request.action,
                                                   request.workspace, request.nonce))
                or not _digest(request.artifact_sha256)
                or not _digest(facts.expected_policy_version)
                or any(type(value) is not bool for value in (facts.signature_verified,
                       facts.schema_valid, facts.replay_detected))
            ):
                return PolicyDecision(False, "invalid_facts")
            now = datetime.now(timezone.utc)
            asserted = _utc(facts.asserted_at)
            if asserted is None or not timedelta(0) <= now - asserted <= _FACT_FRESHNESS:
                return PolicyDecision(False, "stale_facts")
            approval = facts.approval
            expiry = _utc(approval.expires_at) if type(approval) is RestoreApproval else None
            approval_valid = (
                type(approval) is RestoreApproval
                and type(approval.request) is RestoreRequest
                and _token(approval.approval_id)
                and approval.request == request
                and expiry is not None
                and now < expiry
            )
            cedar_bytes, rego_bytes, version = _policy_snapshot(self.policies_dir)
            if version != facts.expected_policy_version:
                return PolicyDecision(False, "policy_version_mismatch", version)
            if not self.cedar.is_absolute() or not self.opa.is_absolute():
                return PolicyDecision(False, "engine_configuration_invalid", version)
            with tempfile.TemporaryDirectory(prefix="centaurion-policy-") as work:
                tmp = Path(work)
                cedar_policy, rego_policy = tmp / "authorization.cedar", tmp / "governance.rego"
                cedar_policy.write_bytes(cedar_bytes)
                rego_policy.write_bytes(rego_bytes)
                cedar_request = tmp / "request.json"
                cedar_request.write_text(json.dumps({
                    "principal": 'Agent::"' + request.principal + '"',
                    "action": 'Action::"' + request.action + '"',
                    "resource": 'Workspace::"' + request.workspace + '"',
                    "context": {},
                }), encoding="utf-8")
                entities = tmp / "entities.json"
                entities.write_text("[]", encoding="utf-8")
                cedar, opa = str(self.cedar), str(self.opa)
                versions = (_run([cedar, "--version"], tmp), _run([opa, "version"], tmp))
                if any(r.returncode != 0 or r.stderr.strip() for r in versions):
                    return PolicyDecision(False, "engine_version_unavailable", version)
                if (versions[0].stdout.strip() not in (
                        f"cedar {CEDAR_VERSION}", f"cedar-policy-cli {CEDAR_VERSION}")
                    or versions[1].stdout.splitlines()[:1] != [f"Version: {OPA_VERSION}"]):
                    return PolicyDecision(False, "engine_version_mismatch", version)
                cedar_allowed = _allow_cedar(_run([
                    cedar, "authorize", "--policies", str(cedar_policy),
                    "--entities", str(entities), "--request-json", str(cedar_request),
                ], tmp))
                opa_input = json.dumps({
                    "signature_verified": facts.signature_verified,
                    "authorization_verified": cedar_allowed,
                    "schema_valid": facts.schema_valid,
                    "approval_valid": approval_valid,
                    "replay_detected": facts.replay_detected,
                })
                opa_allowed = _allow_opa(_run([
                    opa, "eval", "--format", "raw", "--stdin-input", "--fail",
                    "--strict-builtin-errors", "--data", str(rego_policy),
                    "data.centaurion.restore.allow",
                ], tmp, opa_input))
                evidence = {"cedar": "allow" if cedar_allowed else "deny",
                            "opa": "allow" if opa_allowed else "deny"}
                # Keep the requirements explicit at the boundary as well:
                # changing a policy cannot make an unverified fact well-formed.
                allowed = (cedar_allowed and opa_allowed and facts.signature_verified
                           and facts.schema_valid and approval_valid and not facts.replay_detected)
                # Refuse stale facts even when the subprocesses just finished.
                if (datetime.now(timezone.utc) - asserted > _FACT_FRESHNESS
                    or (allowed and datetime.now(timezone.utc) >= expiry)):
                    return PolicyDecision(False, "stale_facts", version, evidence)
                return PolicyDecision(allowed, "allow" if allowed else "policy_denied", version, evidence)
        except (OSError, ValueError, UnicodeError, subprocess.SubprocessError):
            return PolicyDecision(False, "policy_engine_error", version)
