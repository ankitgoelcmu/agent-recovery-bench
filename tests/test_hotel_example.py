from collections import Counter
import unittest

from examples.hotel import hotel_rows
from recovery_bench.reporting import run


class HotelExample(unittest.TestCase):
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
