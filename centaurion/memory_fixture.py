"""T07 fixture-only memory adapters and versioned portable memory document."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import stat
import tempfile
from pathlib import Path

_LIMIT = 128 * 1024
_HASH = re.compile(r"[a-f0-9]{64}\Z")
_ID = re.compile(r"[a-z][a-z0-9_-]{0,63}\Z")
_ENVELOPE = {"version", "session_id", "records"}
_RECORD = {"seq", "id", "kind", "key", "value", "event_id", "supersedes"}
_FIELDS = ("seq", "id", "kind", "key", "value", "event_id", "supersedes")
_KINDS = ("decision", "constraint", "fact")


def _identifier(value):
    return type(value) is str and _ID.fullmatch(value) is not None


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON field")
        result[key] = value
    return result


def _read_file(path):
    flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
    with os.fdopen(os.open(path, flags), "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise ValueError("not a regular fixture file")
        data = handle.read(_LIMIT + 1)
    if len(data) > _LIMIT:
        raise ValueError("fixture file too large")
    return data


def _parse(data):
    return json.loads(data.decode("utf-8"), object_pairs_hook=_unique_pairs)


def validate_memory(document):
    """Validate a small T07 document before consulting or writing an adapter."""
    if type(document) is not dict or set(document) != _ENVELOPE or document["version"] != "0.1":
        raise ValueError("unsupported memory document")
    session = document["session_id"]
    if not _identifier(session) or not session.startswith("fixture-"):
        raise ValueError("fixture session required")
    records = document["records"]
    if type(records) is not list or not 1 <= len(records) <= 64:
        raise ValueError("unexpected record count")
    ids, events, active = set(), set(), {}
    for seq, row in enumerate(records, 1):
        if type(row) is not dict or set(row) != _RECORD:
            raise ValueError("invalid record fields")
        if type(row["seq"]) is not int or row["seq"] != seq or row["kind"] not in _KINDS:
            raise ValueError("invalid record sequence or kind")
        if not all(_identifier(row[k]) for k in ("id", "key", "event_id")):
            raise ValueError("invalid memory identifier")
        if row["id"] in ids or row["event_id"] in events:
            raise ValueError("duplicate memory id or source event")
        value = row["value"]
        if type(value) is not str or not value or len(value.encode("utf-8")) > 256:
            raise ValueError("invalid memory value")
        ids.add(row["id"])
        events.add(row["event_id"])
        pair = (row["kind"], row["key"])
        previous = active.get(pair)
        # Revisions may supersede only the still-active predecessor for that key.
        if row["supersedes"] != previous:
            raise ValueError("invalid supersession lineage")
        active[pair] = row["id"]
    if not set(_KINDS).issubset({row["kind"] for row in records}):
        raise ValueError("fixture must include all memory kinds")
    return document


def _json_bytes(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            + "\n").encode("utf-8")


def portable_bytes(document):
    return _json_bytes(validate_memory(document))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def _publish_new(path, data):
    # Publish a complete file exclusively; never overwrite another session.
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".t07-", delete=False) as handle:
        staged = Path(handle.name)
        try:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
            handle.close()
            os.link(staged, path, follow_symlinks=False)
        finally:
            staged.unlink(missing_ok=True)


class SqliteFixtureMemory:
    """Normalized table representation of the synthetic source adapter."""

    @staticmethod
    def seed(path, document):
        document = validate_memory(document)
        with tempfile.TemporaryDirectory(dir=path.parent, prefix=".t07-source-") as directory:
            database = Path(directory) / "memory.sqlite"
            conn = sqlite3.connect(database)
            try:
                with conn:
                    conn.execute("CREATE TABLE meta (session_id TEXT NOT NULL, version TEXT NOT NULL)")
                    conn.execute("CREATE TABLE memory (seq INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, "
                                 "kind TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, "
                                 "event_id TEXT NOT NULL UNIQUE, supersedes TEXT)")
                    conn.execute("INSERT INTO meta VALUES (?, ?)", (document["session_id"], document["version"]))
                    conn.executemany("INSERT INTO memory VALUES (?, ?, ?, ?, ?, ?, ?)",
                                     [tuple(row[k] for k in _FIELDS) for row in document["records"]])
            finally:
                conn.close()
            os.link(database, path, follow_symlinks=False)

    @staticmethod
    def recover(path):
        conn = sqlite3.connect(path.resolve(strict=True).as_uri() + "?mode=ro", uri=True)
        try:
            metadata = conn.execute("SELECT session_id, version FROM meta LIMIT 2").fetchall()
            if len(metadata) != 1:
                raise ValueError("invalid source session metadata")
            session, version = metadata[0]
            rows = conn.execute("SELECT seq, id, kind, key, value, event_id, supersedes "
                                "FROM memory ORDER BY seq LIMIT 65").fetchall()
        finally:
            conn.close()
        return validate_memory({"session_id": session, "version": version,
                                "records": [dict(zip(_FIELDS, row)) for row in rows]})


class JsonLinesFixtureMemory:
    """Different native representation: a header and one record per line."""

    @staticmethod
    def restore(path, snapshot, expected_sha256):
        if not _HASH.fullmatch(expected_sha256) or digest(snapshot) != expected_sha256:
            raise ValueError("fixture digest mismatch")
        document = validate_memory(_parse(snapshot))
        if portable_bytes(document) != snapshot:
            raise ValueError("noncanonical fixture document")
        header = {"version": document["version"], "session_id": document["session_id"],
                  "count": len(document["records"]), "portable_sha256": expected_sha256}
        _publish_new(path, _json_bytes(header) + b"".join(_json_bytes(row) for row in document["records"]))

    @staticmethod
    def recover(path, expected_session):
        lines = _read_file(path).splitlines()
        if not lines:
            raise ValueError("empty destination store")
        header = _parse(lines[0])
        if type(header) is not dict or set(header) != {"version", "session_id", "count", "portable_sha256"}:
            raise ValueError("invalid destination header")
        if (header["session_id"] != expected_session or type(header["count"]) is not int
            or header["count"] != len(lines) - 1):
            raise ValueError("destination session or count mismatch")
        document = validate_memory({"session_id": header["session_id"], "version": header["version"],
                                    "records": [_parse(line) for line in lines[1:]]})
        if digest(portable_bytes(document)) != header["portable_sha256"]:
            raise ValueError("damaged destination store")
        return document


def active_context(document):
    result = {kind: {} for kind in _KINDS}
    for row in validate_memory(document)["records"]:
        result[row["kind"]][row["key"]] = row["value"]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    export = commands.add_parser("export")
    export.add_argument("--seed", type=Path, required=True)
    export.add_argument("--source", type=Path, required=True)
    export.add_argument("--snapshot", type=Path, required=True)
    destination = commands.add_parser("import")
    destination.add_argument("--snapshot", type=Path, required=True)
    destination.add_argument("--expected-sha256", required=True)
    destination.add_argument("--destination", type=Path, required=True)
    resume = commands.add_parser("resume")
    resume.add_argument("--destination", type=Path, required=True)
    resume.add_argument("--session", required=True)
    args = parser.parse_args()
    try:
        if args.command == "export":
            SqliteFixtureMemory.seed(args.source, _parse(_read_file(args.seed)))
            snapshot = portable_bytes(SqliteFixtureMemory.recover(args.source))
            _publish_new(args.snapshot, snapshot)
            result = {"sha256": digest(snapshot), "adapter": "sqlite-fixture"}
        elif args.command == "import":
            JsonLinesFixtureMemory.restore(args.destination, _read_file(args.snapshot), args.expected_sha256)
            result = {"sha256": args.expected_sha256, "adapter": "jsonl-fixture"}
        else:
            document = JsonLinesFixtureMemory.recover(args.destination, args.session)
            result = {"adapter": "jsonl-fixture", "memory": document,
                      "active_context": active_context(document)}
    except (ValueError, RecursionError, OSError, sqlite3.Error):
        parser.exit(2, "T07 fixture operation refused\n")
    print(json.dumps({**result, "pid": os.getpid()}, sort_keys=True))


if __name__ == "__main__":
    main()
