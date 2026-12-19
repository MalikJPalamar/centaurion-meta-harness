"""Owner-controlled replay reservations for the synthetic P0 import gate."""

import os
import sqlite3
import stat
from contextlib import closing
from pathlib import Path


class JournalDenied(RuntimeError):
    """The journal did not durably reserve this request; do not restore."""


_SCHEMA = """
CREATE TABLE approval_reservations (
    approval_id TEXT PRIMARY KEY NOT NULL,
    event_id TEXT UNIQUE NOT NULL,
    artifact_sha256 TEXT NOT NULL,
    reserved_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
)
"""


def initialize_journal(path: Path) -> None:
    """Explicit test/host provisioning; never called as recovery on import."""
    path = Path(path)
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    with closing(sqlite3.connect(path.resolve(strict=True).as_uri() + "?mode=rw", uri=True)) as db:
        with db:
            db.execute(_SCHEMA)


def _connect_existing(path: Path):
    path = Path(path)
    metadata = path.lstat()
    if not stat.S_ISREG(metadata.st_mode) or metadata.st_mode & 0o077:
        raise JournalDenied("Journal must be a private regular file")
    if hasattr(os, "geteuid") and metadata.st_uid != os.geteuid():
        raise JournalDenied("Journal must belong to the trusted host user")
    return sqlite3.connect(path.resolve(strict=True).as_uri() + "?mode=rw", uri=True, timeout=3)


def reserve(path: Path, *, approval_id: str, event_id: str, artifact_sha256: str) -> None:
    """Atomically consume both IDs before any restore effect; never auto-release."""
    values = (approval_id, event_id)
    if any(not isinstance(value, str) or not value or len(value) > 160 for value in values):
        raise JournalDenied("Invalid approval or event identity")
    if (
        not isinstance(artifact_sha256, str) or len(artifact_sha256) != 64
        or any(char not in "0123456789abcdef" for char in artifact_sha256)
    ):
        raise JournalDenied("Invalid artifact digest")
    try:
        with closing(_connect_existing(path)) as db:
            with db:
                db.execute(
                    "INSERT INTO approval_reservations (approval_id, event_id, artifact_sha256) VALUES (?, ?, ?)",
                    (approval_id, event_id, artifact_sha256),
                )
    except sqlite3.IntegrityError as exc:
        raise JournalDenied("Approval or event already consumed") from exc
    except (OSError, sqlite3.Error) as exc:
        raise JournalDenied("Replay journal unavailable") from exc
