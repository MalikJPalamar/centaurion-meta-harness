"""T07 end-to-end CLI benchmark: preserve all fixture memory in fresh processes."""

from __future__ import annotations

import hashlib
import json
import platform
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_SEED = _ROOT / "benchmarks" / "fixtures" / "t07-memory.json"


def _invoke(*args, expected=0):
    result = subprocess.run(
        [sys.executable, "-B", "-m", "centaurion.memory_fixture", *map(str, args)],
        cwd=_ROOT, check=False, capture_output=True, encoding="utf-8", timeout=15,
    )
    if result.returncode != expected:
        # Keep child output out of an automated receipt.
        raise RuntimeError(f"T07 phase {args[0]} returned {result.returncode} (expected {expected})")
    if expected != 0:
        return not result.stdout and result.stderr == "T07 fixture operation refused\n"
    if result.stderr:
        raise RuntimeError("unexpected T07 child diagnostic")
    return json.loads(result.stdout)


def _encode(data):
    return (json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
            + "\n").encode("utf-8")


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def run():
    expected = json.loads(_SEED.read_text(encoding="utf-8"))
    intended = {
        "decision": {"dataset": "synthetic-v1", "method": "local-review"},
        "constraint": {"network": "disabled", "write_scope": "temporary-only",
                       "sharing": "no-external-send", "max_items": "3"},
        "fact": {"cohort": "winter-fixture", "origin": "release-fixture"},
    }
    checks = {}
    with tempfile.TemporaryDirectory(prefix="centaurion-t07-") as directory:
        root = Path(directory)
        source, target = root / "machine-source-fixture", root / "machine-target-fixture"
        source.mkdir()
        target.mkdir()
        database = source / "native.sqlite"
        exported = source / "memory.json"
        transferred = target / "transferred.json"
        store = target / "destination.jsonl"
        sender = _invoke("export", "--source", database, "--seed", _SEED, "--snapshot", exported)
        checks["sqlite_representation"] = database.read_bytes().startswith(b"SQLite format 3\x00")
        expected_bytes = _encode(expected)
        expected_hash = _sha(expected_bytes)
        checks["canonical_export_exact"] = (exported.read_bytes() == expected_bytes
                                            and sender["sha256"] == expected_hash)
        shutil.copyfile(exported, transferred)
        checks["independent_copy_exact"] = _sha(transferred.read_bytes()) == expected_hash
        database.unlink()
        exported.unlink()
        source.rmdir()
        checks["source_removed_before_import"] = not source.exists()
        importer = _invoke("import", "--snapshot", transferred, "--expected-sha256", expected_hash,
                           "--destination", store)
        original = store.read_bytes()
        checks["distinct_storage_adapters"] = (sender["adapter"] == "sqlite-fixture"
                                               and importer["adapter"] == "jsonl-fixture"
                                               and importer["sha256"] == expected_hash
                                               and len(original.splitlines()) == 10)
        collision_refused = _invoke("import", "--snapshot", transferred, "--expected-sha256", expected_hash,
                                    "--destination", store, expected=2)
        checks["existing_destination_unchanged"] = collision_refused and store.read_bytes() == original
        transferred.unlink()
        checks["transport_removed_before_reopen"] = not transferred.exists()
        reopened = _invoke("resume", "--destination", store, "--session", expected["session_id"])
        checks["three_distinct_processes"] = len({sender["pid"], importer["pid"], reopened["pid"]}) == 3
        checks["all_nine_memory_records_exact"] = reopened["memory"] == expected and len(expected["records"]) == 9
        checks["effective_decisions_constraints_and_facts_exact"] = reopened["active_context"] == intended
        checks["superseded_decision_and_lineage_preserved"] = (
            reopened["memory"]["records"][0]["id"] == "decision-v0"
            and reopened["memory"]["records"][3]["supersedes"] == "decision-v0"
            and reopened["active_context"]["decision"]["dataset"] == "synthetic-v1"
        )
        checks["wrong_session_refused"] = _invoke("resume", "--destination", store, "--session",
                                                  "fixture-wrong", expected=2)

        rejected = target / "should-not-exist.jsonl"
        changed = target / "corrupt.json"
        changed.write_bytes(expected_bytes.replace(b"no-external-send", b"now-external-send"))
        checks["digest_mismatch_no_destination"] = _invoke(
            "import", "--snapshot", changed, "--expected-sha256", expected_hash,
            "--destination", rejected, expected=2
        ) and not rejected.exists()

        bad_lineage = json.loads(expected_bytes)
        bad_lineage["records"][3]["supersedes"] = "constraint-network"
        malformed = _encode(bad_lineage)
        changed.write_bytes(malformed)
        checks["rehashed_bad_lineage_no_destination"] = _invoke(
            "import", "--snapshot", changed, "--expected-sha256", _sha(malformed),
            "--destination", rejected, expected=2
        ) and not rejected.exists()

        malformed = b'{"version":"0.1",' + expected_bytes[1:]
        changed.write_bytes(malformed)
        checks["duplicate_fields_no_destination"] = _invoke(
            "import", "--snapshot", changed, "--expected-sha256", _sha(malformed),
            "--destination", rejected, expected=2
        ) and not rejected.exists()

        store.write_bytes(original.replace(b"temporary-only", b"tempered-only"))
        checks["corrupt_destination_refused"] = _invoke(
            "resume", "--destination", store, "--session", expected["session_id"], expected=2
        )

    print(json.dumps({
        "scenario": "T07",
        "scope": "same machine, separate processes and synthetic SQLite/JSONL adapters",
        "command": "python3 benchmarks/t07_memory_continuity.py",
        "environment": {"system": platform.system(), "machine": platform.machine(),
                        "python": platform.python_version(), "sqlite": sqlite3.sqlite_version},
        "source_fixture_sha256": _sha(_SEED.read_bytes()),
        "canonical_transfer_sha256": expected_hash,
        "expected_records": len(expected["records"]),
        "actual_records": len(reopened["memory"]["records"]),
        "source_process": sender["pid"], "import_process": importer["pid"], "reopen_process": reopened["pid"],
        "checks": checks,
        "passed": all(checks.values()),
    }, indent=2, sort_keys=True))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(run())
