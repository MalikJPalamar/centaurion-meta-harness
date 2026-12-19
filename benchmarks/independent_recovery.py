"""T08 synthetic provider-independent recovery on a fresh, network-isolated host."""

import argparse
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import socket
import sqlite3
import subprocess
import tempfile

from centaurion.policy_gate import PolicyGate, RestoreApproval, RestoreRequest, policy_version
from centaurion.provenance import HandoffContext, statement_for
from centaurion.replay_journal import JournalDenied, initialize_journal, read_audit
from centaurion.restore_gate import restore_handoff
from centaurion.workspace_fixture import capture, inspect

_NAMES = {"fixture.json", "statement.json", "bundle.json", "signer.pub"}
_EXPECTED_CHECKS = {"base", "staged", "unstaged", "tracked", "untracked", "status"}
_HEX = re.compile(r"[0-9a-f]{64}")
_FIXTURE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,80}")


def digest(value: bytes) -> str:
    return sha256(value).hexdigest()


def boot_digest() -> str:
    return digest(Path("/proc/sys/kernel/random/boot_id").read_bytes().strip())


def net_namespace_inode() -> int:
    return Path("/proc/self/ns/net").stat().st_ino


def checked_digest(value: str) -> str:
    if not _HEX.fullmatch(value):
        raise ValueError("invalid digest")
    return value


def context(fixture_id: str, approved_policy_version: str) -> HandoffContext:
    if not _FIXTURE_ID.fullmatch(fixture_id):
        raise ValueError("invalid synthetic fixture identifier")
    return HandoffContext("t08-event-" + fixture_id, "synthetic",
                          "t08-approval-" + fixture_id, approved_policy_version)


def capture_packet(cosign: Path, packet: Path, fixture_id: str) -> dict:
    version = policy_version()
    handoff = context(fixture_id, version)
    packet.mkdir(mode=0o700, parents=False, exist_ok=False)
    artifact = packet / "fixture.json"
    manifest = packet / "statement.json"
    signed = packet / "bundle.json"
    capture(artifact)
    raw = artifact.read_bytes()
    statement_bytes = json.dumps(statement_for(raw, handoff), sort_keys=True).encode("utf-8")
    manifest.write_bytes(statement_bytes)
    with tempfile.TemporaryDirectory(prefix="centaurion-t08-key-") as directory:
        signer = Path(directory)
        env = {"HOME": str(signer), "PATH": os.defpath, "COSIGN_PASSWORD": ""}
        for args in (
            ["generate-key-pair"],
            ["sign-blob", "--key", "cosign.key", "--use-signing-config=false",
             "--tlog-upload=false", "--bundle", str(signed.resolve()), str(manifest.resolve())],
        ):
            subprocess.run([str(cosign), *args], cwd=signer, env=env, stdin=subprocess.DEVNULL,
                           check=True, capture_output=True, timeout=60)
        public_key = (signer / "cosign.pub").read_bytes()
    (packet / "signer.pub").write_bytes(public_key)
    if {member.name for member in packet.iterdir()} != _NAMES:
        raise RuntimeError("unexpected material in portable packet")
    return {
        "scenario": "T08", "phase": "capture", "fixture_id": fixture_id,
        "source_boot_sha256": boot_digest(), "artifact_sha256": digest(raw),
        "statement_sha256": digest(statement_bytes), "signer_sha256": digest(public_key),
        "policy_version": version, "backup_members": sorted(_NAMES),
    }


def restore_packet(
    *, packet: Path, recovery: Path, fixture_id: str, source_boot_sha256: str,
    host_netns: int, approved_artifact_sha256: str, trusted_signer_sha256: str,
    approved_statement_sha256: str, approved_policy_version: str,
    cosign: Path, cedar: Path, opa: Path,
) -> dict:
    # Refuse to run if the required independent environment or isolation is absent.
    # Linux namespace and interface checks run before parsing or dispatching a packet.
    target_boot = boot_digest()
    independently_booted = target_boot != checked_digest(source_boot_sha256)
    outside_host_netns = net_namespace_inode() != host_netns and host_netns > 0
    interfaces = sorted(name for _, name in socket.if_nameindex())
    route_count = sum(1 for line in Path("/proc/self/net/route").read_text().splitlines()
                      if line.split() and line.split()[0] != "Iface")
    has_no_route = route_count == 0
    if not (independently_booted and outside_host_netns and interfaces == ["lo"] and has_no_route):
        diagnostic = {
            "distinct_boots": independently_booted,
            "isolated_network_namespace": outside_host_netns,
            "interfaces": interfaces,
            "ipv4_route_count": route_count,
        }
        raise RuntimeError("T08 requires an independent boot and a fresh loopback-only network namespace: "
                           + json.dumps(diagnostic, sort_keys=True))
    if os.geteuid() == 0:
        raise RuntimeError("T08 must restore under an unprivileged user")
    if {member.name for member in packet.iterdir()} != _NAMES:
        raise RuntimeError("unexpected material in portable packet")
    if any((packet / name).is_symlink() or not (packet / name).is_file() for name in _NAMES):
        raise RuntimeError("portable packet needs regular files")
    if policy_version() != checked_digest(approved_policy_version):
        raise RuntimeError("independently staged policy does not match the approval")
    # The source job's workflow outputs are anchored separately from the opaque backup.
    # The guarded entry point verifies exact signed statement/subject/context independently.
    statement = packet / "statement.json"
    with statement.open("rb") as f:
        if digest(f.read(64 * 1024 + 1)) != checked_digest(approved_statement_sha256):
            raise RuntimeError("statement backup does not match the capture receipt")
    handoff = context(fixture_id, approved_policy_version)
    request = RestoreRequest("fixture", "restore", handoff.workspace_id,
                             checked_digest(approved_artifact_sha256), handoff.event_id)
    approval = RestoreApproval(request, datetime.now(timezone.utc) + timedelta(minutes=5),
                              handoff.approval_id)
    recovery.mkdir(mode=0o700, parents=False, exist_ok=False)
    journal, destination = recovery / "target.sqlite", recovery / "restored"
    initialize_journal(journal)
    args = dict(
        artifact=packet / "fixture.json", statement=statement, signature_bundle=packet / "bundle.json",
        destination=destination, journal=journal, cosign=cosign, trusted_key=packet / "signer.pub",
        trusted_key_sha256=checked_digest(trusted_signer_sha256), policy_gate=PolicyGate(cedar=cedar, opa=opa),
        approval=approval, expected_policy_version=approved_policy_version, parent_statement_sha256=None,
    )
    payload, checks = restore_handoff(**args)
    if set(checks) != _EXPECTED_CHECKS or not all(v is True for v in checks.values()):
        raise RuntimeError("T08 did not establish the six Git workspace checks")
    replay = recovery / "replay-destination"
    try:
        restore_handoff(**dict(args, destination=replay))
    except JournalDenied as exc:
        conflict = exc.__cause__
        if (not isinstance(conflict, sqlite3.IntegrityError)
                or getattr(conflict, "sqlite_errorname", "") not in
                {"SQLITE_CONSTRAINT_PRIMARYKEY", "SQLITE_CONSTRAINT_UNIQUE"}
                or replay.exists()):
            raise RuntimeError("replay did not show atomic consumption") from exc
    else:
        raise RuntimeError("replay of approved backup was not denied")
    audit = read_audit(journal)
    stages = [row["stage"] for row in audit]
    expected_stages = ["authorized_dispatch", "restore_verified", "reservation_denied"]
    if stages != expected_stages:
        raise RuntimeError("T08 target audit did not record one restore and one denied replay")
    receipt = audit[0]
    authorized = receipt["authorization"] or {}
    if (receipt["approval_id"] != handoff.approval_id
            or receipt["event_id"] != handoff.event_id
            or receipt["artifact_sha256"] != approved_artifact_sha256
            or authorized.get("statement_sha256") != approved_statement_sha256
            or authorized.get("signer_key_sha256") != trusted_signer_sha256
            or authorized.get("policy_version") != approved_policy_version
            or authorized.get("cedar") != "allow" or authorized.get("opa") != "allow"):
        raise RuntimeError("T08 target audit does not match the capture and approval bindings")
    if inspect(destination) != payload["artifacts"]:
        raise RuntimeError("freshly restored workspace does not match the signed fixture")
    return {
        "scenario": "T08", "phase": "offline-recovery", "scope": "guarded synthetic Git workspace",
        "source_boot_sha256": source_boot_sha256, "target_boot_sha256": target_boot,
        "distinct_boots": independently_booted, "isolated_network_namespace": outside_host_netns,
        "interfaces": interfaces, "no_ipv4_routes": has_no_route, "unprivileged_restore": True,
        "artifact_sha256": request.artifact_sha256, "statement_sha256": approved_statement_sha256,
        "signer_sha256": trusted_signer_sha256, "policy_version": approved_policy_version,
        "base_oid": payload["artifacts"]["base_oid"], "checks": checks,
        "replay_denied_no_destination": True, "audit_stages": stages, "passed": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    capture_cmd = sub.add_parser("capture")
    recovery_cmd = sub.add_parser("recover")
    for command in capture_cmd, recovery_cmd:
        command.add_argument("--packet", type=Path, required=True)
        command.add_argument("--cosign", type=Path, required=True)
        command.add_argument("--fixture-id", required=True)
    for path in ("recovery", "cedar", "opa"):
        recovery_cmd.add_argument("--" + path, type=Path, required=True)
    recovery_cmd.add_argument("--host-netns", type=int, required=True)
    for fact in ("source-boot-sha256", "approved-artifact-sha256", "trusted-signer-sha256",
                 "approved-statement-sha256", "approved-policy-version"):
        recovery_cmd.add_argument("--" + fact, required=True)
    args = vars(parser.parse_args())
    command = args.pop("command")
    print(json.dumps((capture_packet if command == "capture" else restore_packet)(**args),
                     indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
