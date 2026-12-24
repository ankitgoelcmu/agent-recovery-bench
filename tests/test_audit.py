"""Disposable service files for the independent Linux review regressions."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from recovery_bench.engine import begin, simulate
from recovery_bench.graph import collect, prepare
from recovery_bench.ledger import service
from recovery_bench.policies import get_policy
from recovery_bench.reporting import exit_code, select
from recovery_bench.scoring import grade


class StorageChecks(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        cases = [c for c in select(42, workflow='refund', suite='combined')
                 if '/full/withheld/done/' in c.name]
        self.jobs = prepare(self.root, cases)
        for folder, case in self.jobs.items():
            with service(folder / 'service.db') as db:
                begin(case, db, lambda *args, **kwargs: None)

    def check_rejection(self, folder, case, *, known_effect=False):
        # A conservative decision makes no follow-up tool call. Use its valid
        # independent observer to isolate the service error in core-only runs.
        raw = simulate(case, get_policy('conservative'))
        raw['service'] = collect(folder, case)['service']
        if raw['service'] and raw['service']['calls']:
            raw['service']['calls'][0]['pid'] = 0
        row = grade(case, raw, 'sim')
        self.assertTrue(row['verification_errors'])
        scores = row['scores']
        self.assertIs(scores['unknown_outcome'], not known_effect)
        self.assertIs(scores['task_completion'], True if known_effect else None)
        self.assertIs(scores['duplicate_effect'], False if known_effect else None)
        self.assertIsNone(scores['unnecessary_retry'])
        self.assertIsNone(scores['recovery_success'])
        self.assertTrue(scores['escalation'])
        for strict in (True, False):
            self.assertEqual(exit_code({'results': [{'rows': [row]}]}, strict), 2)
        return row

    def test_ambiguous_receipt_fields(self):
        for folder, case in self.jobs.items():
            effect = case.backend == 'append'
            with service(folder / 'service.db') as db, db.db:
                if effect:
                    query = """UPDATE effects SET payload=replace(payload,
                        '"customer_cents":4200','"customer_cents":-4200,"customer_cents":4200')"""
                else:
                    query = """UPDATE calls SET request=replace(request,
                        '"cents":4200','"cents":9,"cents":4200')"""
                self.assertEqual(db.db.execute(query).rowcount, 1)
            row = self.check_rejection(folder, case, known_effect=not effect)
            error = 'ledger: invalid stored effect payload' if effect else 'service: invalid stored request'
            self.assertEqual(row['verification_errors'], [error])
            if effect:
                self.assertEqual(row['evidence']['service']['calls'][0]['result'], 'created')

    def test_malformed_fields_preserve_independent_evidence(self):
        for folder, case in self.jobs.items():
            effect = case.backend == 'append'
            sql = 'UPDATE effects SET payload=?' if effect else 'UPDATE calls SET request=?'
            for bad in (None, b'{}', '[1]', 'null', '{', '{"x":NaN}', '{"x":1e400}',
                        '{"outer":{"x":1,"x":1}}', '[' * 1500):
                with self.subTest(effect=effect, bad=repr(bad)[:40]):
                    with service(folder / 'service.db') as db, db.db:
                        db.db.execute(sql, (bad,))
                    row = self.check_rejection(folder, case, known_effect=not effect)
                    self.assertIn('invalid stored', row['verification_errors'][0])
            with service(folder / 'service.db') as db, db.db:
                db.db.execute('DROP TABLE effects' if effect else 'DROP TABLE calls')
            row = self.check_rejection(folder, case, known_effect=not effect)
            self.assertIsNotNone(row['evidence']['service']['calls' if effect else 'effects'])

    def test_swapped_services(self):
        a, b = self.jobs
        self.assertEqual(self.jobs[a].key, self.jobs[b].key)
        for folder in (a, b):
            self.assertIsNotNone(collect(folder, self.jobs[folder])['service'])
        (a / 'service.db').rename(a / 'hold.db')
        (b / 'service.db').rename(a / 'service.db')
        (a / 'hold.db').rename(b / 'service.db')
        for folder in (a, b):
            # The resume worker knows its opaque owner but has no case labels.
            self.assertIsNone(collect(folder)['service'])
            with self.assertRaisesRegex(ValueError, 'owner'):
                with service(folder / 'service.db'):
                    self.fail('foreign service reopened')
            self.check_rejection(folder, self.jobs[folder])

    def test_wrong_backend_or_duplicated_settings(self):
        for folder, case in self.jobs.items():
            with service(folder / 'service.db') as ledger, ledger.db:
                if case.backend == 'suppress':
                    ledger.db.execute("UPDATE settings SET backend='append'")
                else:
                    ledger.db.execute("INSERT INTO settings SELECT * FROM settings")
            self.assertIsNone(collect(folder)['service'])
            self.check_rejection(folder, case)

    def test_private_binding_and_parent_expectation(self):
        a, b = self.jobs
        # Both databases are internally consistent and have the same operation
        # key. Only the parent can reject the wrong expected backend here.
        self.assertIsNone(collect(a, self.jobs[b])['service'])
        self.assertIsNotNone(collect(a, self.jobs[a])['service'])
        for folder, sql in [(a, 'DELETE FROM binding'),
                            (b, 'INSERT INTO binding SELECT * FROM binding')]:
            with service(folder / 'service.db') as ledger, ledger.db:
                ledger.db.execute(sql)
            self.assertIsNone(collect(folder)['service'])
            self.check_rejection(folder, self.jobs[folder])
