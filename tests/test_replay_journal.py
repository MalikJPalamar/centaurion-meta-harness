import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from centaurion.replay_journal import JournalDenied, initialize_journal, reserve


class ReplayJournalTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "host.sqlite"

    def reserve(self, approval="approval-one", event="event-one", digest="a" * 64):
        reserve(self.path, approval_id=approval, event_id=event, artifact_sha256=digest)

    def test_missing_not_initialized_implicitly(self):
        with self.assertRaises(JournalDenied):
            self.reserve()
        self.assertFalse(self.path.exists())

    def test_never_replace_existing(self):
        initialize_journal(self.path)
        self.reserve()
        with self.assertRaises(FileExistsError):
            initialize_journal(self.path)
        with self.assertRaises(JournalDenied):
            self.reserve()

    def test_one_claim_for_each_id(self):
        initialize_journal(self.path)
        self.reserve()
        for approval, event in (("approval-one", "event-two"), ("approval-two", "event-one")):
            with self.assertRaises(JournalDenied):
                self.reserve(approval, event, "b" * 64)
        self.reserve("approval-two", "event-two")

    def test_concurrent_replay_has_exactly_one_success(self):
        initialize_journal(self.path)

        def attempt(_):
            try:
                self.reserve()
                return True
            except JournalDenied:
                return False

        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(list(pool.map(attempt, range(16))).count(True), 1)

    def test_shared_or_redirected_journal_denied(self):
        initialize_journal(self.path)
        os.chmod(self.path, 0o644)
        with self.assertRaises(JournalDenied):
            self.reserve()
        os.chmod(self.path, 0o600)
        target = self.path
        self.path = target.with_name("link.sqlite")
        self.path.symlink_to(target)
        with self.assertRaises(JournalDenied):
            self.reserve()

    def test_invalid_digest_denied_without_consuming(self):
        initialize_journal(self.path)
        with self.assertRaises(JournalDenied):
            self.reserve(digest="A" * 64)
        self.reserve()


if __name__ == "__main__":
    unittest.main()
