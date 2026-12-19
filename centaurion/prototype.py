"""Local operator rehearsal for the built-in synthetic workspace and memory fixtures only."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import sqlite3
import stat
import subprocess
import sys
import tempfile
from uuid import uuid4

from .memory_fixture import JsonLinesFixtureMemory, SqliteFixtureMemory, active_context, portable_bytes
from .policy_gate import CEDAR_VERSION, OPA_VERSION, PolicyGate, RestoreApproval, RestoreRequest, policy_version
from .provenance import COSIGN_VERSION, HandoffContext, statement_for
from .replay_journal import JournalDenied, initialize_journal, read_audit
from .restore_gate import RestoreDenied, restore_handoff
from .workspace_fixture import capture, inspect


PROFILE = "synthetic-operator-rehearsal/v1"
CHECKOUT = Path(__file__).resolve().parents[1]
SEED = CHECKOUT / "benchmarks" / "fixtures" / "t07-memory.json"
SEED_SHA256 = "f0856b0b7998682a98a89ff740ebcd49f6dd1864d138adb0b3aa4404c1ece16b"
_GIT_CHECKS = {"base", "staged", "unstaged", "tracked", "untracked", "status"}


class RehearsalError(RuntimeError):
    """The local synthetic rehearsal was refused or failed."""


def require(condition, explanation):
    if not condition:
        raise RehearsalError(explanation)


def safe_output(path):
    parent = path.parent.resolve(strict=True)
    metadata = parent.stat()
    require(stat.S_ISDIR(metadata.st_mode) and metadata.st_uid == os.getuid(),
            "choose an existing destination parent owned by your account")
    require(metadata.st_mode & 0o022 == 0, "destination parent must not be writable by other users")
    result = parent / path.name
    require(bool(path.name) and not result.exists() and not result.is_symlink(),
            "destination already exists or is not a fresh path")
    return result


def trusted_binary(path):
    require(path.is_absolute(), "provide absolute paths to locally trusted engine binaries")
    absolute = path.resolve(strict=True)
    metadata = absolute.stat()
    require(stat.S_ISREG(metadata.st_mode) and metadata.st_mode & 0o022 == 0 and os.access(absolute, os.X_OK),
            "engine must be an executable regular file not writable by other users")
    return absolute


def _command(binary, cwd, *args, signing=False):
    env = {"HOME": str(cwd), "PATH": os.defpath, "LC_ALL": "C"}
    if signing:
        # This is a throwaway fixture-only key, never a deployment signer.
        env["COSIGN_PASSWORD"] = ""
    output = subprocess.run(
        [str(binary), *map(str, args)], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
        capture_output=True, check=True, timeout=60, encoding="utf-8",
    )
    return output.stdout


def preflight(cosign, cedar, opa):
    require(os.name == "posix" and os.geteuid() != 0, "use a non-root POSIX account")
    require(sys.version_info >= (3, 11), "Python 3.11 or later is required")
    cosign, cedar, opa = (trusted_binary(p) for p in (cosign, cedar, opa))
    with tempfile.TemporaryDirectory(prefix="centaurion-run-doctor-") as directory:
        root = Path(directory)
        cv = json.loads(_command(cosign, root, "version", "--json"))
        require(isinstance(cv, dict) and cv.get("gitVersion") == COSIGN_VERSION, "unsupported Cosign version")
        require(_command(cedar, root, "--version").strip() in
                {f"cedar {CEDAR_VERSION}", f"cedar-policy-cli {CEDAR_VERSION}"}, "unsupported Cedar version")
        require(_command(opa, root, "version").splitlines()[:1] == [f"Version: {OPA_VERSION}"],
                "unsupported OPA version")
        git = _command("git", root, "--version").strip()
        match = re.fullmatch(r"git version (\d+)\.(\d+)(?:\.[\d.]+)?(?: [^\r\n]+)?", git)
        require(match is not None and tuple(map(int, match.groups())) >= (2, 29), "Git 2.29 or later is required")
    return (cosign, cedar, opa), {
        "os": platform.system(), "machine": platform.machine(), "python": platform.python_version(),
        "git": git, "sqlite": sqlite3.sqlite_version, "cosign": COSIGN_VERSION, "cedar": CEDAR_VERSION,
        "opa": OPA_VERSION,
    }


def _write_new(path, data):
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as stream:
        stream.write(data)


def _encode(value):
    return (json.dumps(value, allow_nan=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def _hash(data):
    return sha256(data).hexdigest()


def _seed_document():
    flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
    with os.fdopen(os.open(SEED, flags), "rb") as stream:
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_size <= 16_384, "unexpected built-in memory fixture")
        raw = stream.read(16_385)
    require(_hash(raw) == SEED_SHA256, "built-in memory fixture does not match its pin")
    return json.loads(raw)


def _restore_workspace(root, cosign, cedar, opa):
    inputs, host = root / "input", root / "host"
    inputs.mkdir(mode=0o700)
    host.mkdir(mode=0o700)
    artifact, statement, bundle = (inputs / name for name in ("fixture.json", "statement.json", "bundle.json"))
    journal, key = host / "audit.sqlite", host / "rehearsal-signer.pub"
    capture(artifact)
    raw = artifact.read_bytes()
    version = policy_version()
    run_id = uuid4().hex
    request = RestoreRequest("fixture", "restore", "synthetic", _hash(raw), "run-" + run_id)
    approval = RestoreApproval(request, datetime.now(timezone.utc) + timedelta(minutes=5), "approval-" + run_id)
    context = HandoffContext(request.nonce, request.workspace, approval.approval_id, version)
    written = _encode(statement_for(raw, context))
    _write_new(statement, written)
    # No generated signing key is retained or placed in the output tree.
    with tempfile.TemporaryDirectory(prefix="centaurion-run-signer-") as directory:
        signer = Path(directory)
        _command(cosign, signer, "generate-key-pair", signing=True)
        _command(cosign, signer, "sign-blob", "--key", "cosign.key", "--use-signing-config=false",
                 "--tlog-upload=false", "--bundle", bundle, statement, signing=True)
        pinned = (signer / "cosign.pub").read_bytes()
    _write_new(key, pinned)
    signer_sha256 = _hash(pinned)
    initialize_journal(journal)

    destination = root / "restored"
    arguments = dict(
        artifact=artifact, statement=statement, signature_bundle=bundle, destination=destination,
        journal=journal, cosign=cosign, trusted_key=key, trusted_key_sha256=signer_sha256,
        policy_gate=PolicyGate(cedar=cedar, opa=opa), approval=approval, expected_policy_version=version,
        parent_statement_sha256=None,
    )
    data, checks = restore_handoff(**arguments)
    require(set(checks) == _GIT_CHECKS and all(v is True for v in checks.values()), "workspace fidelity failed")
    require(inspect(destination) == data["artifacts"], "workspace readback failed")

    denied = root / "must-not-exist"
    try:
        restore_handoff(**dict(arguments, destination=denied))
    except JournalDenied as exc:
        require(isinstance(exc.__cause__, sqlite3.IntegrityError)
                and getattr(exc.__cause__, "sqlite_errorname", "") in {
                    "SQLITE_CONSTRAINT_PRIMARYKEY", "SQLITE_CONSTRAINT_UNIQUE",
                } and not denied.exists(), "atomic replay denial was not established")
    else:
        raise RehearsalError("unexpected replay acceptance")

    audit = read_audit(journal)
    stages = [row["stage"] for row in audit]
    require(stages == ["authorized_dispatch", "restore_verified", "reservation_denied"], "audit stages failed")
    dispatch = audit[0]
    proof = dispatch["authorization"] or {}
    statement_sha256 = _hash(written)
    require(
        dispatch["approval_id"] == approval.approval_id
        and dispatch["event_id"] == request.nonce
        and dispatch["artifact_sha256"] == request.artifact_sha256
        and proof.get("statement_sha256") == statement_sha256
        and proof.get("signer_key_sha256") == signer_sha256
        and proof.get("policy_version") == version
        and proof.get("cedar") == proof.get("opa") == "allow",
        "audit proof does not match host-pinned approval and provenance",
    )
    return {
        "base_oid": data["artifacts"]["base_oid"], "artifact_sha256": request.artifact_sha256,
        "statement_sha256": statement_sha256, "policy_version": version, "signer_sha256": signer_sha256,
        "checks": checks, "workspace_readback": True, "replay_denied_no_destination": True,
        "audit_stages": stages, "audit_bound_to_approval": True,
    }


def _restore_memory(root, expected):
    target = root / "memory.jsonl"
    with tempfile.TemporaryDirectory(dir=root, prefix=".memory-source-") as directory:
        db = Path(directory) / "fixture.sqlite"
        SqliteFixtureMemory.seed(db, expected)
        raw = portable_bytes(SqliteFixtureMemory.recover(db))
    # No source memory DB exists by the time the target adapter imports and rereads.
    approved = _hash(portable_bytes(expected))
    JsonLinesFixtureMemory.restore(target, raw, approved)
    actual = JsonLinesFixtureMemory.recover(target, expected["session_id"])
    require(actual == expected and len(actual["records"]) == 9, "memory records did not recover")
    require(active_context(actual) == active_context(expected), "active context did not recover")
    return {
        "scope": "separate unsigned synthetic memory fixture; checksum only",
        "records": len(actual["records"]), "canonical_sha256": approved,
        "source_removed_before_import": not db.exists(), "exact_readback": True,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("doctor", "rehearse"):
        child = sub.add_parser(name)
        for engine in ("cosign", "cedar", "opa"):
            child.add_argument("--" + engine, required=True, type=Path)
        if name == "rehearse":
            child.add_argument("--output", required=True, type=Path, help="fresh owner-controlled directory")
    args = parser.parse_args(argv)
    try:
        output = safe_output(args.output) if args.command == "rehearse" else None
        bins, tools = preflight(args.cosign, args.cedar, args.opa)
        report = {"profile": PROFILE, "command": args.command, "environment": tools,
                  "synthetic_only": True, "benchmark_credit_added": False}
        if output is not None:
            seed = _seed_document()
            output.mkdir(mode=0o700, exist_ok=False)
            report["workspace"] = _restore_workspace(output, *bins)
            report["memory"] = _restore_memory(output, seed)
        report["passed"] = True
        receipt = _encode(report)
        if output is not None:
            _write_new(output / "receipt.json", receipt)
        sys.stdout.write(receipt.decode("utf-8"))
        return 0
    except RehearsalError as exc:
        print(f"Prototype rehearsal refused: {exc}", file=sys.stderr)
        return 2
    except (OSError, ValueError, RestoreDenied, JournalDenied, sqlite3.Error, subprocess.SubprocessError) as exc:
        print(f"Prototype rehearsal refused: {type(exc).__name__}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
