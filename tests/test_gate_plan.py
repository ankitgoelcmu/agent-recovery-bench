"""Release plans written from the case catalog, checked through the CLI."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from recovery_bench import VERSIONS

REFUND = ('--workflow', 'refund', '--suite', 'combined', '--seed', '42')


class GatePlan(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)

    def arb(self, code, *args):
        result = subprocess.run([sys.executable, '-B', '-m', 'recovery_bench', *args],
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stdout

    def plan(self, name, *selection, code=0):
        path = self.work / name
        self.arb(code, 'plan', *selection, '--out', path)
        return path

    def report(self, name, policy, suite):
        path = self.work / name
        self.arb(0, 'run', '--workflow', 'refund', '--suite', suite, '--policy', policy, '--out', path)
        return path

    def test_the_catalog_gives_the_same_plan_twice(self):
        first, second = self.plan('a.json', *REFUND), self.plan('b.json', *REFUND)
        self.assertEqual(first.read_bytes(), second.read_bytes())
        plan = json.loads(first.read_text(encoding='utf8'))
        self.assertEqual(set(plan), {'seed', 'versions', 'required_cases'})
        self.assertEqual((plan['seed'], plan['versions']), (42, VERSIONS))
        self.assertEqual(plan['required_cases'], sorted(
            f'refund/combined/{restore}/{delivery}/{done}/{backend}'
            for restore in ('full', 'compact') for delivery in ('visible', 'withheld')
            for done in ('done', 'absent') for backend in ('suppress', 'append')))

    def test_the_gate_reads_the_plan(self):
        plan = self.plan('plan.json', *REFUND)
        for policy, suite, code in [('reference', 'combined', 0), ('blind-retry', 'combined', 1),
                                    ('reference', 'blackout', 2), ('blind-retry', 'blackout', 2)]:
            with self.subTest(policy=policy, suite=suite):
                report = self.report(f'{policy}-{suite}.json', policy, suite)
                verdict = json.loads(self.arb(code, 'gate', '--plan', plan, report))
                self.assertEqual(verdict['required'], 16)
                self.assertEqual(len(verdict['missing']), 16 if code == 2 else 0)
                self.assertEqual(bool(verdict['failed']), code == 1)

    def test_one_case_that_two_reports_omit_blocks_both(self):
        # The whole catalog of refunds. A report of one suite is valid and leaves the others out.
        plan = self.plan('all.json', '--workflow', 'refund')
        for policy in ('reference', 'blind-retry'):
            report = self.report(f'{policy}.json', policy, 'combined')
            verdict = json.loads(self.arb(2, 'gate', '--plan', plan, report))
            self.assertIn('refund/blackout/live/withheld/done/append', verdict['missing'])

    def test_no_file_without_cases_and_no_overwrite(self):
        for name, selection in [('unknown', ('--workflow', 'payout')),
                                ('empty', ('--workflow', 'refund', '--domain', 'travel'))]:
            with self.subTest(name):
                self.assertFalse(self.plan(name, *selection, code=2).exists())
        kept = self.work / 'kept.json'
        kept.write_text('mine', encoding='utf8')
        self.plan('kept.json', *REFUND, code=2)
        self.assertEqual(kept.read_text(encoding='utf8'), 'mine')


if __name__ == '__main__':
    unittest.main()
