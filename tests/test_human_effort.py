"""Synthetic handoff evidence never substitutes agent time for human work."""

import json
from contextlib import redirect_stdout
from io import StringIO
import unittest

from examples.human_effort import Handoff, describe_handoffs, main


class HumanEffort(unittest.TestCase):
    def test_wait_and_handling_are_separate_from_agent_latency(self):
        row, = describe_handoffs([Handoff('first', queued_at_s=0,
                                           picked_up_at_s=12, finished_at_s=32,
                                           agent_latency_s=5)])
        self.assertEqual(row, {
            'handoff_id': 'first', 'queue_wait_s': 12,
            'human_handling_s': 20, 'agent_latency_s': 5,
            'measured_cost_usd': None,
        })

    def test_missing_timestamps_preserve_independent_known_intervals(self):
        rows = describe_handoffs([
            Handoff('no-finish', queued_at_s=0, picked_up_at_s=12),
            Handoff('no-pickup', queued_at_s=0, finished_at_s=32),
            Handoff('no-queue', picked_up_at_s=12, finished_at_s=32),
            Handoff('no-evidence'),
        ])
        self.assertEqual([(r['queue_wait_s'], r['human_handling_s']) for r in rows],
                         [(12, None), (None, None), (None, 20), (None, None)])
        self.assertTrue(all(r['agent_latency_s'] is None for r in rows))

    def test_repeated_handoffs_are_separate_ordered_rows(self):
        rows = describe_handoffs([
            Handoff('review-1', 0, 12, 32, 5, None),
            Handoff('review-2', 32, 32, 32, 0, 0),
        ])
        self.assertEqual([r['handoff_id'] for r in rows], ['review-1', 'review-2'])
        self.assertIsNone(rows[0]['measured_cost_usd'])
        self.assertEqual(rows[1]['measured_cost_usd'], 0)
        self.assertEqual(rows[1]['queue_wait_s'], 0)
        self.assertEqual(rows[1]['human_handling_s'], 0)
        self.assertEqual(rows[1]['agent_latency_s'], 0)

    def test_invalid_order_is_rejected_even_with_missing_middle(self):
        for handoff in [
            Handoff('bad', 12, 0, 32),
            Handoff('bad', 0, 32, 12),
            Handoff('bad', 32, None, 12),
        ]:
            with self.subTest(handoff=handoff), self.assertRaisesRegex(ValueError, 'order'):
                describe_handoffs([handoff])

    def test_invalid_measurements_are_not_treated_as_unknown(self):
        for field in ('queued_at_s', 'picked_up_at_s', 'finished_at_s',
                      'agent_latency_s', 'measured_cost_usd'):
            for bad in (-1, float('nan'), float('inf'), True, '12'):
                with self.subTest(field=field, bad=bad), self.assertRaisesRegex(ValueError, field):
                    describe_handoffs([Handoff('bad', **{field: bad})])

    def test_empty_handoff_id_and_duplicate_ids_are_rejected(self):
        with self.assertRaisesRegex(ValueError, 'handoff_id'):
            describe_handoffs([Handoff('')])
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            describe_handoffs([Handoff('repeated'), Handoff('repeated')])

    def test_standalone_example_uses_explicit_json_units_and_nulls(self):
        out = StringIO()
        with redirect_stdout(out):
            main()
        rows = json.loads(out.getvalue())
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]['queue_wait_s'], 12)
        self.assertEqual(rows[0]['human_handling_s'], 20)
        self.assertIsNone(rows[1]['human_handling_s'])
        self.assertIsNone(rows[1]['measured_cost_usd'])


if __name__ == '__main__':
    unittest.main()
