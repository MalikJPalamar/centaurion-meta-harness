from pathlib import Path
import tempfile
import unittest

from centaurion.prototype import RehearsalError, _restore_memory, _seed_document, main, safe_output


class OperatorRehearsalTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def options(self, output):
        return [
            "rehearse", "--cosign", str(self.root / "cosign"), "--cedar", str(self.root / "cedar"),
            "--opa", str(self.root / "opa"), "--output", str(output),
        ]

    def test_existing_destination_unchanged(self):
        destination = self.root / "occupied"
        destination.mkdir()
        original = destination / "keep"
        original.write_bytes(b"keep")
        self.assertEqual(main(self.options(destination)), 2)
        self.assertEqual(list(destination.iterdir()), [original])
        self.assertEqual(original.read_bytes(), b"keep")

    def test_dangling_output_symlink_refused(self):
        destination = self.root / "dangling"
        target = self.root / "unused"
        destination.symlink_to(target)
        with self.assertRaises(RehearsalError):
            safe_output(destination)
        self.assertFalse(target.exists())

    def test_writable_by_others_parent_refused(self):
        permissive = self.root / "permissive"
        permissive.mkdir()
        permissive.chmod(0o777)
        with self.assertRaises(RehearsalError):
            safe_output(permissive / "fresh")

    def test_missing_engine_does_not_create_destination(self):
        destination = self.root / "fresh"
        self.assertEqual(main(self.options(destination)), 2)
        self.assertFalse(destination.exists())

    def test_built_in_memory_readback_is_complete(self):
        report = _restore_memory(self.root, _seed_document())
        self.assertEqual(report["records"], 9)
        self.assertTrue(report["source_removed_before_import"])
        self.assertTrue(report["exact_readback"])
        self.assertEqual([p.name for p in self.root.iterdir()], ["memory.jsonl"])


if __name__ == "__main__":
    unittest.main()
