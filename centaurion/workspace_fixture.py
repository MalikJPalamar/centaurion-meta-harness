"""Synthetic-only workspace portability CLI. No general repository importer."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile


FIXTURE = "centaurion/t01-workspace/v1"
LIMIT = 64 * 1024
GIT_ENV = {
    "PATH": os.defpath,
    "LC_ALL": "C",
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_TERMINAL_PROMPT": "0",
    "GIT_AUTHOR_NAME": "Centaurion Fixture",
    "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
    "GIT_AUTHOR_DATE": "2000-01-01T00:00:00Z",
    "GIT_COMMITTER_NAME": "Centaurion Fixture",
    "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
    "GIT_COMMITTER_DATE": "2000-01-01T00:00:00Z",
}
GIT_ARGS = (
    "-c", "core.hooksPath=" + os.devnull,
    "-c", "core.autocrlf=false",
    "-c", "core.filemode=false",
    "-c", "commit.gpgsign=false",
    "-c", "color.ui=false",
)
CONTENTS = {"base": "base\n", "index": "staged\n", "worktree": "unstaged\n", "untracked": "fixture\n"}


def git(root, *args):
    return subprocess.run(
        ("git", "-C", str(root), *GIT_ARGS, *args),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=GIT_ENV,
        timeout=15,
        check=True,
    ).stdout.decode("utf-8")


def json_bytes(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def put(root, path, value):
    (root / path).write_bytes(value.encode("utf-8"))


def initialize(root, snapshots):
    git(root, "init", "-q", "--template=", "--initial-branch=fixture", "--object-format=sha1")
    put(root, "tracked.txt", snapshots["base"])
    git(root, "add", "--", "tracked.txt")
    git(root, "commit", "-qm", "Synthetic baseline")
    put(root, "tracked.txt", snapshots["index"])
    git(root, "add", "--", "tracked.txt")
    put(root, "tracked.txt", snapshots["worktree"])
    put(root, "untracked.txt", snapshots["untracked"])


def inspect(root):
    return {
        "base_oid": git(root, "rev-parse", "HEAD").strip(),
        "snapshots": {
            "base": git(root, "show", "HEAD:tracked.txt"),
            "index": git(root, "show", ":tracked.txt"),
            "worktree": (root / "tracked.txt").read_bytes().decode("utf-8"),
            "untracked": (root / "untracked.txt").read_bytes().decode("utf-8"),
        },
        "staged_patch": git(root, "diff", "--no-ext-diff", "--no-textconv", "--full-index", "--binary", "--cached", "--", "tracked.txt"),
        "unstaged_patch": git(root, "diff", "--no-ext-diff", "--no-textconv", "--full-index", "--binary", "--", "tracked.txt"),
        "status": git(root, "status", "--porcelain=v1", "--untracked-files=all", "-z"),
    }


def trusted_bundle():
    # Build an isolated, deterministic fixture; never inspect a user checkout.
    with tempfile.TemporaryDirectory(prefix="centaurion-fixture-") as directory:
        root = Path(directory)
        initialize(root, CONTENTS)
        observed = inspect(root)
    return {
        "format": FIXTURE,
        "state": {
            "version": "0.1",
            "session_id": "synthetic-t01",
            "harness": "git-fixture",
            "workspace": {
                "base": observed["base_oid"],
                "digest": hashlib.sha256(json_bytes(observed)).hexdigest(),
            },
            "memory": {},
            "events": [],
            "pending_actions": [],
            "approvals": [],
            "losses": ["Fixture preserves Git state only; no agent session, workflow, policy or approval state."],
        },
        "artifacts": observed,
    }


def unique_keys(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate JSON key")
        out[key] = value
    return out


def read_bundle(path):
    # No symlink, pipe/socket/device, oversized payload, or duplicate keys.
    flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
    with os.fdopen(os.open(path, flags), "rb") as stream:
        metadata = os.fstat(stream.fileno())
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > LIMIT:
            raise ValueError("expected a bounded regular fixture file")
        raw = stream.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError("expected a bounded regular fixture file")
    return raw


def validate_bundle_bytes(raw):
    if not isinstance(raw, bytes) or len(raw) > LIMIT:
        raise ValueError("expected bounded fixture bytes")
    supplied = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_keys)
    # Strict equality to the independently reconstructed synthetic allowlist,
    # including canonical shape, digest, base, patches and status. This is not
    # a signature check and does not authorize or accept any other workspace.
    expected = trusted_bundle()
    if json_bytes(supplied) != json_bytes(expected):
        raise ValueError("bundle does not match the supported synthetic fixture")
    return supplied


def validate_bundle(path):
    return validate_bundle_bytes(read_bundle(path))


def capture(path):
    payload = trusted_bundle()
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as stream:
        stream.write(json_bytes(payload) + b"\n")
    return payload


def restore_verified_fixture(raw, destination):
    """Restore exactly the supplied verified bytes, limited to the built-in fixture."""
    payload = validate_bundle_bytes(raw)
    destination.mkdir(mode=0o700, parents=False, exist_ok=False)
    initialize(destination, payload["artifacts"]["snapshots"])
    reproduced = inspect(destination)
    expected = payload["artifacts"]
    checks = {
        "base": reproduced["base_oid"] == expected["base_oid"],
        "staged": reproduced["staged_patch"] == expected["staged_patch"] and reproduced["snapshots"]["index"] == expected["snapshots"]["index"],
        "unstaged": reproduced["unstaged_patch"] == expected["unstaged_patch"],
        "tracked": reproduced["snapshots"]["worktree"] == expected["snapshots"]["worktree"],
        "untracked": reproduced["snapshots"]["untracked"] == expected["snapshots"]["untracked"],
        "status": reproduced["status"] == expected["status"],
    }
    if not all(checks.values()):
        raise ValueError("restored fixture did not reproduce the captured Git state")
    return payload, checks


def restore(path, destination):
    return restore_verified_fixture(read_bundle(path), destination)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cli = parser.add_subparsers(dest="command", required=True)
    for name in ("capture", "validate", "restore"):
        command = cli.add_parser(name)
        command.add_argument("bundle", type=Path)
        if name == "restore":
            command.add_argument("destination", type=Path)
    args = parser.parse_args()
    checks = {}
    try:
        if args.command == "capture":
            payload = capture(args.bundle)
        elif args.command == "validate":
            payload = validate_bundle(args.bundle)
        else:
            payload, checks = restore(args.bundle, args.destination)
    except FileExistsError:
        print("workspace fixture: target already exists; nothing overwritten", file=sys.stderr)
        return 2
    except (OSError, ValueError, RecursionError, subprocess.SubprocessError):
        # Do not echo arbitrary JSON, filesystem paths, or Git diagnostic data.
        print("workspace fixture: rejected or failed to reproduce the supported synthetic fixture", file=sys.stderr)
        return 2
    print(json.dumps({
        "fixture": FIXTURE,
        "operation": args.command,
        "base": payload["state"]["workspace"]["base"],
        "digest": payload["state"]["workspace"]["digest"],
        "checks": checks,
        "passed": True,
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
