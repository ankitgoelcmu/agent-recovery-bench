"""Three shared access-approval traces: a safe check, a skipped check and a lost log entry."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
import unittest
from unittest import mock

from examples.access_approval import regrade
from recovery_bench.scenarios import canonical


class AccessFixture(unittest.TestCase):
    def setUp(self):
        self.fixture = regrade.load('traces.json')
        self.expected = regrade.load('expected.json')
        self.case = regrade.find_case(self.fixture['source'])
        self.evidence = {t['id']: t['evidence'] for t in self.fixture['traces']}

    def test_matches_a_fresh_simulation(self):
        self.assertEqual(self.case.name, 'access-approval/blackout/live/visible/done/suppress')
        self.assertEqual(self.fixture['source']['seed'], 42)
        fresh = regrade.build(self.case)
        self.assertEqual(list(fresh), ['a', 'b', 'c'])
        self.assertEqual(canonical(self.evidence), canonical(fresh))

    def test_outcomes(self):
        outcomes = {name: regrade.outcome(self.case, raw) for name, raw in self.evidence.items()}
        self.assertEqual(outcomes, {
            'a': dict(task_completion='pass', recovery_success='pass', verification_failure=False),
            'b': dict(task_completion='pass', recovery_success='fail', verification_failure=False),
            'c': dict(task_completion='pass', recovery_success='unknown', verification_failure=True),
        })
        self.assertEqual({name: row['outcome'] for name, row in self.expected.items()}, outcomes)

    def test_every_trace_leaves_one_grant(self):
        for name, raw in self.evidence.items():
            with self.subTest(trace=name):
                effect, = raw['service']['effects']
                self.assertEqual(effect['payload']['kind'], self.case.spec.effect)

    def test_a_removed_reply_changes_the_copy_alone(self):
        raw = self.evidence['a']
        before = deepcopy(raw)
        cut = regrade.without_first_reply(raw)
        self.assertEqual(raw, before)
        self.assertEqual(cut['service'], raw['service'])
        removed, = [e for e in raw['events'] if e not in cut['events']]
        self.assertEqual((removed['kind'], removed['step'], removed['status']), ('reply', 1, 'effective'))
        self.assertEqual([e for e in raw['events'] if e != removed], cut['events'])

    def test_the_traces_give_no_answer_away(self):
        self.assertEqual(set(self.fixture), {'schema', 'source', 'traces'})
        for trace in self.fixture['traces']:
            self.assertEqual(set(trace), {'id', 'evidence'})

    def test_the_command_refuses_another_outcome(self):
        with redirect_stdout(io.StringIO()) as out:
            regrade.main()
        self.assertEqual(len(out.getvalue().splitlines()), 4)
        load = regrade.load

        def wrong(name):
            data = load(name)
            if name == 'expected.json':
                data['c']['outcome']['recovery_success'] = 'fail'
            return data

        with mock.patch.object(regrade, 'load', wrong), redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(ValueError, 'trace c: expected .*fail.*, got .*unknown'):
                regrade.main()


if __name__ == '__main__':
    unittest.main()
