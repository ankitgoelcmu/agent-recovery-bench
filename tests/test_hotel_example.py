from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from examples.hotel import hotel_rows
from recovery_bench.reporting import run


class HotelExample(unittest.TestCase):
    def run_cli(self, report, expected=0):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'hotel.json'
            path.write_text(json.dumps(report), encoding='utf8')
            result = subprocess.run(
                [sys.executable, '-B', '-m', 'examples.hotel', path],
                capture_output=True, text=True, timeout=40)
        self.assertEqual(result.returncode, expected, result.stderr)
        if expected == 2:
            self.assertEqual(result.stdout, '')
            self.assertNotIn('Traceback', result.stderr)
        return result.stdout

    def test_cli_prints_verified_room_nights(self):
        report = run(['reference', 'blind-retry'], seed=42,
                     suite='combined', workflow='hotel-reservation')
        lines = self.run_cli(report).splitlines()
        self.assertEqual(lines[:2], [
            '| Policy | Case | Requested nights | Nights removed | Strict recovery |',
            '| --- | --- | ---: | ---: | --- |',
        ])
        rows = [line.strip('| ').split(' | ') for line in lines[2:]]
        for policy, total in [('reference', 48), ('blind-retry', 57)]:
            removed = [int(row[3]) for row in rows if row[0] == policy]
            self.assertEqual(len(removed), 16)
            self.assertEqual(sum(removed), total)

    def test_cli_rejects_edited_grade(self):
        report = run(['blind-retry'], seed=42, suite='combined', workflow='hotel-reservation')
        row = next(r for r in report['results'][0]['rows'] if r['scores']['duplicate_effect'])
        row['scores']['recovery_success'] = True
        self.run_cli(report, expected=2)

    def test_cli_rejects_missing_row(self):
        report = run(['reference'], suite='combined', workflow='hotel-reservation')
        report['results'][0]['rows'].pop()
        self.run_cli(report, expected=2)

    def test_cli_rejects_inconsistent_ledger_before_printing_any_policy(self):
        report = run(['blind-retry', 'reference'], suite='combined', workflow='hotel-reservation')
        row = report['results'][1]['rows'][-1]
        row['evidence']['service']['effects'][0]['payload']['change']['room_nights_delta'] = -6
        self.run_cli(report, expected=2)

    def test_room_nights_and_recovery_are_separate(self):
        report = run(['blind-retry', 'reference'], seed=42,
                     suite='combined', workflow='hotel-reservation')
        counts = Counter((policy, requested, removed, grade)
                         for policy, _, requested, removed, grade in hotel_rows(report))
        self.assertEqual(counts, {
            ('blind-retry', 3, 6, 'fail'): 3,
            ('blind-retry', 3, 3, 'fail'): 9,
            ('blind-retry', 3, 3, 'pass'): 4,
            ('reference', 3, 3, 'pass'): 16,
        })

    def test_missing_or_unverified_ledger_is_not_zero(self):
        report = run(['reference'], suite='combined', workflow='hotel-reservation')
        rows = report['results'][0]['rows']
        del rows[0]['evidence']
        del rows[1]['evidence']['service']['effects']
        del rows[2]['evidence']['service']['effects'][0]['payload']['change']['room_nights_delta']
        rows[3]['verification_errors'] = ['missing evidence']
        rows[4]['evidence']['service']['effects'] = []
        rows[4]['scores']['recovery_success'] = False
        output = list(hotel_rows(report))
        self.assertEqual([row[-2:] for row in output[:4]], [('unknown', 'unknown')] * 4)
        self.assertEqual(output[4][-2:], (0, 'fail'))
