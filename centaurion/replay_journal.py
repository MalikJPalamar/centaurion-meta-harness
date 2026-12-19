"""Owner-private replay reservations and bounded operational restore audit."""

import json
import os
import re
import sqlite3
import stat
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path


class JournalDenied(RuntimeError):
    """The journal did not durably record this request; do not dispatch."""


_SCHEMA = """
CREATE TABLE approval_reservations (
    approval_id TEXT PRIMARY KEY NOT NULL,
    event_id TEXT UNIQUE NOT NULL,
    artifact_sha256 TEXT NOT NULL,
    reserved_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE restore_audit (
    sequence INTEGER PRIMARY KEY,
    observed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    stage TEXT NOT NULL,
    approval_id TEXT REFERENCES approval_reservations(approval_id),
    authorization_metadata TEXT,
    CHECK (
        (stage = 'authorized_dispatch' AND approval_id IS NOT NULL AND authorization_metadata IS NOT NULL)
        OR (stage IN ('restore_verified','restore_failed','expired_before_dispatch')
          AND approval_id IS NOT NULL AND authorization_metadata IS NULL)
        OR (stage IN ('host_request_denied','signature_or_binding_denied','fixture_schema_denied',
                      'policy_denied','reservation_denied')
          AND approval_id IS NULL AND authorization_metadata IS NULL)
    )
);
CREATE UNIQUE INDEX one_dispatch ON restore_audit (approval_id) WHERE stage = 'authorized_dispatch';
CREATE UNIQUE INDEX one_terminal ON restore_audit (approval_id)
    WHERE stage IN ('restore_verified','restore_failed','expired_before_dispatch');
"""
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}\Z")
_DIGEST = re.compile(r"[0-9a-f]{64}\Z")
_DENIALS = frozenset({"host_request_denied", "signature_or_binding_denied",
                      "fixture_schema_denied", "policy_denied", "reservation_denied"})
_OUTCOMES = frozenset({"restore_verified", "restore_failed", "expired_before_dispatch"})


@dataclass(frozen=True)
class AuthorizationReceipt:
    """Verified host metadata, never a caller-provided request or raw payload."""

    principal: str
    action: str
    workspace: str
    expires_at: str
    policy_version: str
    statement_sha256: str
    parent_statement_sha256: str | None
    signer_key_sha256: str
    cedar: str
    opa: str


def _receipt_json(receipt: AuthorizationReceipt) -> str:
    def valid(pattern, value):
        return type(value) is str and pattern.fullmatch(value) is not None

    if type(receipt) is not AuthorizationReceipt:
        raise JournalDenied("Expected a bounded host authorization receipt")
    if (
        not all(valid(_ID, v) for v in (receipt.principal, receipt.action, receipt.workspace))
        or receipt.action != "restore"
        or not all(valid(_DIGEST, v) for v in (
            receipt.policy_version, receipt.statement_sha256, receipt.signer_key_sha256))
        or (receipt.parent_statement_sha256 is not None
            and not valid(_DIGEST, receipt.parent_statement_sha256))
        or receipt.cedar != "allow" or receipt.opa != "allow"
        or type(receipt.expires_at) is not str or len(receipt.expires_at) > 40
    ):
        raise JournalDenied("Invalid authorization receipt")
    try:
        if datetime.fromisoformat(receipt.expires_at).utcoffset() is None:
            raise ValueError("Naive expiry")
    except ValueError as exc:
        raise JournalDenied("Invalid approval expiry") from exc
    return json.dumps(asdict(receipt), sort_keys=True, separators=(",", ":"))


def initialize_journal(path: Path) -> None:
    """Provision a new fixture journal explicitly; never reset an older one."""
    path = Path(path)
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    with closing(_connect_existing(path)) as db:
        with db:
            db.executescript("BEGIN IMMEDIATE;" + _SCHEMA + "COMMIT;")


def _connect_existing(path: Path, *, read_only: bool = False):
    path = Path(path)
    metadata = path.lstat()
    if not stat.S_ISREG(metadata.st_mode) or metadata.st_mode & 0o077:
        raise JournalDenied("Journal must be a private regular file")
    if hasattr(os, "geteuid") and metadata.st_uid != os.geteuid():
        raise JournalDenied("Journal must belong to the trusted host user")
    mode = "ro" if read_only else "rw"
    db = sqlite3.connect(path.resolve(strict=True).as_uri() + "?mode=" + mode, uri=True, timeout=3)
    try:
        db.execute("PRAGMA foreign_keys = ON")
        if not read_only:
            db.execute("PRAGMA synchronous = FULL")
    except sqlite3.Error:
        db.close()
        raise
    return db


def reserve(path: Path, *, approval_id: str, event_id: str, artifact_sha256: str,
            receipt: AuthorizationReceipt | None = None) -> None:
    """Atomically consume both IDs and persist the dispatch receipt if supplied."""
    values = (approval_id, event_id)
    if any(not isinstance(value, str) or not value or len(value) > 160 for value in values):
        raise JournalDenied("Invalid approval or event identity")
    if not isinstance(artifact_sha256, str) or not _DIGEST.fullmatch(artifact_sha256):
        raise JournalDenied("Invalid artifact digest")
    metadata = None if receipt is None else _receipt_json(receipt)
    try:
        with closing(_connect_existing(path)) as db:
            with db:
                db.execute(
                    "INSERT INTO approval_reservations (approval_id, event_id, artifact_sha256) VALUES (?, ?, ?)",
                    (approval_id, event_id, artifact_sha256),
                )
                if metadata is not None:
                    db.execute(
                        "INSERT INTO restore_audit (stage, approval_id, authorization_metadata) "
                        "VALUES ('authorized_dispatch', ?, ?)", (approval_id, metadata),
                    )
    except sqlite3.IntegrityError as exc:
        raise JournalDenied("Approval/event already consumed or receipt rejected") from exc
    except (OSError, sqlite3.Error) as exc:
        raise JournalDenied("Replay/audit journal unavailable") from exc


def record_denial(path: Path, stage: str) -> None:
    """Append a fixed reason code without storing untrusted identifiers."""
    if stage not in _DENIALS:
        raise JournalDenied("Unexpected denial stage")
    try:
        with closing(_connect_existing(path)) as db:
            with db:
                db.execute("INSERT INTO restore_audit (stage) VALUES (?)", (stage,))
    except (OSError, sqlite3.Error) as exc:
        raise JournalDenied("Denial audit unavailable; no dispatch") from exc


def record_outcome(path: Path, stage: str, *, approval_id: str) -> None:
    """Append one known result; missing terminal row means outcome unknown."""
    if stage not in _OUTCOMES or type(approval_id) is not str or not _ID.fullmatch(approval_id):
        raise JournalDenied("Unexpected outcome metadata")
    try:
        with closing(_connect_existing(path)) as db:
            with db:
                written = db.execute(
                    "INSERT INTO restore_audit (stage, approval_id) SELECT ?, approval_id "
                    "FROM restore_audit WHERE stage = 'authorized_dispatch' AND approval_id = ?",
                    (stage, approval_id),
                ).rowcount
                if written != 1:
                    raise JournalDenied("No prior authorized dispatch")
    except (OSError, sqlite3.Error) as exc:
        raise JournalDenied("Could not record outcome; do not infer success or retry") from exc


def read_audit(path: Path, *, after: int = 0, limit: int = 100) -> list[dict]:
    """Trusted-host, read-only view of bounded metadata; never exposes artifacts."""
    if type(after) is not int or not 0 <= after < 2**63 or type(limit) is not int or not 1 <= limit <= 100:
        raise JournalDenied("Invalid audit page")
    try:
        with closing(_connect_existing(path, read_only=True)) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(
                "SELECT a.sequence, a.observed_at, a.stage, a.approval_id, r.event_id, "
                "r.artifact_sha256, a.authorization_metadata FROM restore_audit a "
                "LEFT JOIN approval_reservations r ON a.approval_id = r.approval_id "
                "WHERE a.sequence > ? ORDER BY a.sequence LIMIT ?", (after, limit),
            ).fetchall()
        output = [dict(row) for row in rows]
        for row in output:
            metadata = row.pop("authorization_metadata")
            row["authorization"] = None if metadata is None else json.loads(metadata)
        return output
    except (OSError, sqlite3.Error, ValueError) as exc:
        raise JournalDenied("Could not read restore audit") from exc
