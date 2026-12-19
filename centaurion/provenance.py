"""Verify a private, key-pinned Sigstore bundle over an in-toto Statement.

No authorization or replay decisions belong to this signature-verification layer.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, field
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile

COSIGN_VERSION = "v3.1.7"
STATEMENT_TYPE = "https://in-toto.io/Statement/v1"
PREDICATE_TYPE = "https://centaurion.me/attestations/workspace-handoff/v1"
ARTIFACT_NAME = "workspace-artifact"
ARTIFACT_LIMIT = 32 * 1024 * 1024
_HEX = re.compile(r"[0-9a-f]{64}")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/@-]{0,255}")


class VerificationError(ValueError):
    """The input did not meet the host's trust or integrity expectations."""


@dataclass(frozen=True)
class HandoffContext:
    event_id: str
    workspace_id: str
    approval_id: str
    policy_version: str
    parent_statement_sha256: str | None = None

    def __post_init__(self):
        for name in ("event_id", "workspace_id", "approval_id", "policy_version"):
            value = getattr(self, name)
            if not isinstance(value, str) or not _ID.fullmatch(value):
                raise VerificationError(f"invalid {name}")
        parent = self.parent_statement_sha256
        if parent is not None and (not isinstance(parent, str) or not _HEX.fullmatch(parent)):
            raise VerificationError("invalid parent statement digest")


@dataclass(frozen=True)
class VerifiedHandoff:
    artifact_bytes: bytes = field(repr=False)
    artifact_sha256: str
    statement_sha256: str
    context: HandoffContext


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _snapshot(path: Path, limit: int, label: str) -> bytes:
    try:
        # Never follow a final-component symlink or block opening a FIFO.
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                raise VerificationError(f"{label} must be a regular file")
            data = f.read(limit + 1)
    except OSError as exc:
        raise VerificationError(f"cannot read {label}") from exc
    if not data or len(data) > limit:
        raise VerificationError(f"{label} is empty or exceeds its size limit")
    return data


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise VerificationError("duplicate key in JSON input")
        result[key] = value
    return result


def _object(data: bytes, label: str) -> dict:
    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=_unique_pairs)
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise VerificationError(f"invalid {label} JSON") from exc
    if type(value) is not dict:
        raise VerificationError(f"{label} must be a JSON object")
    return value


def statement_for(artifact_bytes: bytes, context: HandoffContext) -> dict:
    """Create the exact statement profile for an external trusted signer."""
    if type(context) is not HandoffContext:
        raise VerificationError("trusted handoff context is missing")
    if type(artifact_bytes) is not bytes or not 0 < len(artifact_bytes) <= ARTIFACT_LIMIT:
        raise VerificationError("artifact is empty or exceeds its size limit")
    return {
        "_type": STATEMENT_TYPE,
        "subject": [{"name": ARTIFACT_NAME, "digest": {"sha256": _digest(artifact_bytes)}}],
        "predicateType": PREDICATE_TYPE,
        "predicate": asdict(context),
    }


def _cosign(binary: Path, cwd: Path, *args: str) -> bytes:
    try:
        if not binary.is_absolute():
            raise VerificationError("Cosign executable must be an absolute trusted path")
        result = subprocess.run(
            [str(binary), *args],
            cwd=cwd,
            env={"HOME": str(cwd), "PATH": os.defpath, "LC_ALL": "C"},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=30,
            check=True,
        )
        return result.stdout
    except (OSError, subprocess.SubprocessError) as exc:
        # Engine diagnostics may reference input paths and are not an output contract.
        raise VerificationError("Cosign verification did not succeed") from exc


def verify_handoff(
    artifact: Path,
    statement: Path,
    bundle: Path,
    *,
    cosign: Path,
    trusted_key: Path,
    trusted_key_sha256: str,
    expected: HandoffContext,
) -> VerifiedHandoff:
    """Return only the exact verified artifact snapshot, or fail closed."""
    if not isinstance(trusted_key_sha256, str) or not _HEX.fullmatch(trusted_key_sha256):
        raise VerificationError("trusted public key fingerprint is required")
    if not cosign.is_absolute():
        raise VerificationError("Cosign executable must be an absolute trusted path")
    public_key = _snapshot(trusted_key, 16 * 1024, "trusted public key")
    if _digest(public_key) != trusted_key_sha256 or not public_key.startswith(b"-----BEGIN PUBLIC KEY-----"):
        raise VerificationError("trusted public key does not match the host pin")
    artifact_bytes = _snapshot(artifact, ARTIFACT_LIMIT, "artifact")
    statement_bytes = _snapshot(statement, 64 * 1024, "statement")
    bundle_bytes = _snapshot(bundle, 256 * 1024, "bundle")

    # The private profile does not accept packet-supplied certificate identities,
    # timestamps, or transparency-log material. The bundle hint is not a trust root.
    parsed_bundle = _object(bundle_bytes, "bundle")
    material = parsed_bundle.get("verificationMaterial")
    if (
        set(parsed_bundle) != {"mediaType", "verificationMaterial", "messageSignature"}
        or parsed_bundle["mediaType"] != "application/vnd.dev.sigstore.bundle.v0.3+json"
        or not isinstance(material, dict)
        or not isinstance(material.get("publicKey"), dict)
        or any(key != "publicKey" and (key not in {"tlogEntries", "timestampVerificationData"} or value not in ([], {})) for key, value in material.items())
    ):
        raise VerificationError("bundle does not match private key-pinned profile")

    parsed_statement = _object(statement_bytes, "statement")
    if parsed_statement != statement_for(artifact_bytes, expected):
        raise VerificationError("statement does not bind the exact artifact and expected context")

    try:
        with tempfile.TemporaryDirectory(prefix="centaurion-attest-") as directory:
            tmp = Path(directory)
            version = _object(_cosign(cosign, tmp, "version", "--json"), "Cosign version")
            if version.get("gitVersion") != COSIGN_VERSION:
                raise VerificationError(f"Cosign {COSIGN_VERSION} is required")
            (tmp / "trusted.pub").write_bytes(public_key)
            (tmp / "statement.json").write_bytes(statement_bytes)
            (tmp / "bundle.json").write_bytes(bundle_bytes)
            _cosign(cosign, tmp, "verify-blob", "--key", "trusted.pub",
                    "--bundle", "bundle.json", "--rekor-threshold=0",
                    "--timestamp-threshold=0", "statement.json")
    except OSError as exc:
        raise VerificationError("could not prepare an isolated verification snapshot") from exc
    return VerifiedHandoff(artifact_bytes, _digest(artifact_bytes), _digest(statement_bytes), expected)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    cli = parser.add_subparsers(dest="command", required=True)
    for command in ("statement", "verify"):
        sub = cli.add_parser(command)
        sub.add_argument("--artifact", type=Path, required=True)
        for option in ("event-id", "workspace-id", "approval-id", "policy-version"):
            sub.add_argument("--" + option, required=True)
        sub.add_argument("--parent-statement-sha256")
        if command == "verify":
            for option in ("statement", "bundle", "cosign", "trusted-key"):
                sub.add_argument("--" + option, type=Path, required=True)
            sub.add_argument("--trusted-key-sha256", required=True)
    args = parser.parse_args(argv)
    try:
        expected = HandoffContext(args.event_id, args.workspace_id, args.approval_id,
                                  args.policy_version, args.parent_statement_sha256)
        if args.command == "statement":
            artifact = _snapshot(args.artifact, ARTIFACT_LIMIT, "artifact")
            print(json.dumps(statement_for(artifact, expected), sort_keys=True))
        else:
            verified = verify_handoff(args.artifact, args.statement, args.bundle,
                                      cosign=args.cosign, trusted_key=args.trusted_key,
                                      trusted_key_sha256=args.trusted_key_sha256,
                                      expected=expected)
            print(json.dumps({"verified": True, "artifact_sha256": verified.artifact_sha256,
                              "statement_sha256": verified.statement_sha256}, sort_keys=True))
    except VerificationError as exc:
        print(f"verification denied: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
