import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


REPO = Path(__file__).resolve().parents[1]


class WorkspaceFixtureTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.bundle = self.root / "fixture.json"
        self.destination = self.root / "restore"
        self.invoke("capture", self.bundle, ok=True)

    def invoke(self, *args, ok, env=None):
        proc = subprocess.run(
            [sys.executable, "-m", "centaurion.workspace_fixture", *map(str, args)],
            cwd=REPO, env=env, encoding="utf-8", capture_output=True, timeout=30,
        )
        self.assertEqual(proc.returncode, 0 if ok else 2, proc.stderr)
        if ok:
            return json.loads(proc.stdout)
        self.assertFalse(proc.stdout)

    def tamper(self, mutate):
        doc = json.loads(self.bundle.read_bytes())
        mutate(doc)
        artifact_bytes = json.dumps(doc["artifacts"], sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
        # Even with a correct recomputed digest, a changed fixture is rejected.
        doc["state"]["workspace"]["digest"] = hashlib.sha256(artifact_bytes).hexdigest()
        self.bundle.write_text(json.dumps(doc), encoding="utf-8")

    def test_round_trip(self):
        checked = self.invoke("validate", self.bundle, ok=True)
        finished = self.invoke("restore", self.bundle, self.destination, ok=True)
        self.assertEqual(checked["digest"], finished["digest"])
        self.assertEqual(checked["base"], finished["base"])
        self.assertEqual(finished["checks"], dict.fromkeys(["base", "staged", "unstaged", "tracked", "untracked", "status"], True))
        self.assertEqual((self.destination / "tracked.txt").read_bytes(), b"unstaged\n")
        self.assertEqual((self.destination / "untracked.txt").read_bytes(), b"fixture\n")

    def test_verified_byte_restore_does_not_reread_path(self):
        from centaurion.workspace_fixture import restore_verified_fixture, validate_bundle_bytes

        exact = self.bundle.read_bytes()
        manifest = validate_bundle_bytes(exact)
        self.bundle.write_bytes(b"{}")
        restored, checks = restore_verified_fixture(exact, self.destination)
        self.assertEqual(restored, manifest)
        self.assertTrue(all(checks.values()))

    def test_mutated_fixture_with_recomputed_hash_is_rejected(self):
        self.tamper(lambda x: x["artifacts"]["snapshots"].__setitem__("worktree", "changed\n"))
        self.invoke("validate", self.bundle, ok=False)
        self.invoke("restore", self.bundle, self.destination, ok=False)
        self.assertFalse(self.destination.exists())

    def test_unrecognized_fields_or_approvals_denied(self):
        self.tamper(lambda x: x["state"]["approvals"].append({"approve": True}))
        self.invoke("validate", self.bundle, ok=False)
        self.invoke("restore", self.bundle, self.destination, ok=False)
        self.assertFalse(self.destination.exists())

    def test_duplicate_keys_are_rejected(self):
        self.bundle.write_bytes(b'{"format":"unexpected",' + self.bundle.read_bytes()[1:])
        self.invoke("validate", self.bundle, ok=False)

    def test_oversized_bundle_is_rejected(self):
        self.bundle.write_bytes(b" " * (64 * 1024 + 1))
        self.invoke("validate", self.bundle, ok=False)

    def test_existing_targets_are_unchanged(self):
        original = self.bundle.read_bytes()
        self.invoke("capture", self.bundle, ok=False)
        self.assertEqual(self.bundle.read_bytes(), original)
        self.destination.mkdir()
        (self.destination / "keep").write_text("unchanged", encoding="utf-8")
        self.invoke("restore", self.bundle, self.destination, ok=False)
        self.assertEqual(list(self.destination.iterdir()), [self.destination / "keep"])
        self.assertEqual((self.destination / "keep").read_text(encoding="utf-8"), "unchanged")

    def test_symlink_bundle_denied(self):
        alias = self.root / "alias"
        alias.symlink_to(self.bundle)
        self.invoke("validate", alias, ok=False)
        self.invoke("capture", alias, ok=False)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "requires POSIX FIFOs")
    def test_non_regular_bundle_rejected_without_blocking(self):
        fifo = self.root / "fifo"
        os.mkfifo(fifo)
        self.invoke("validate", fifo, ok=False)

    def test_git_environment_does_not_change_base_or_status(self):
        env = dict(os.environ, GIT_AUTHOR_DATE="2002-01-01T00:00:00Z", GIT_DIR=str(self.root / "wrong"))
        other = self.root / "repeat.json"
        self.invoke("capture", other, ok=True, env=env)
        self.assertEqual(other.read_bytes(), self.bundle.read_bytes())


if __name__ == "__main__":
    unittest.main()
