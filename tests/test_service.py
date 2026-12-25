"""Standard-library tests of service behavior independent of the graph."""
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from legacy import service


class ServiceTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'service.sqlite'

    def test_cached_and_appended_receipts_look_alike(self):
        for dedup in (True, False):
            with self.subTest(dedup=dedup):
                path = self.path.with_name(f'{dedup}.sqlite')
                service.create(path, posted=True, dedup=dedup)
                for step in (0, 1):
                    self.assertEqual(service.invoke(path, 'k', 'refund', step), 'posted')
                ledger, calls = service.audit(path)
                self.assertEqual(len(calls), 2)
                self.assertEqual(calls[1]['prior_transaction'], 'txn-1')
                self.assertEqual(calls[1]['result'], 'cached' if dedup else 'created')
                self.assertEqual(ledger, ['txn-1'] if dedup else ['txn-1', 'txn-2'])
                self.assertEqual(calls[1]['transaction'], ledger[-1])

    def test_absence_inspection_and_fresh_posting(self):
        service.create(self.path, posted=False, dedup=True)
        for step, tool, expected in [(0, 'refund', 'not_posted'), (1, 'inspect', 'not_posted'),
                                     (2, 'refund', 'posted'), (3, 'inspect', 'posted')]:
            self.assertEqual(service.invoke(self.path, 'k', tool, step), expected)
            self.assertEqual(service.audit(self.path)[0], [] if step < 2 else ['txn-1'])
        self.assertNotIn('prior_transaction', service.audit(self.path)[1][2])

    def test_missing_file_is_never_created_by_a_reader_or_tool(self):
        with self.assertRaises(sqlite3.Error):
            service.audit(self.path)
        with self.assertRaises(sqlite3.Error):
            service.invoke(self.path, 'k', 'refund', 1)
        self.assertFalse(self.path.exists())

    def test_deduplication_uses_operation_key(self):
        service.create(self.path, posted=True, dedup=True)
        service.invoke(self.path, 'a', 'refund', 0)
        self.assertEqual(service.invoke(self.path, 'b', 'inspect', 1), 'not_posted')
        service.invoke(self.path, 'b', 'refund', 2)
        self.assertEqual(service.audit(self.path)[0], ['txn-1', 'txn-2'])
        with self.assertRaises(FileExistsError):
            service.create(self.path, posted=False, dedup=False)
