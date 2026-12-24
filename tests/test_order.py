"""Diagnostic only. The canonical manifest and policy-facing views never change."""
from collections import Counter, deque
from itertools import product
import random
import unittest

from recovery_bench.engine import simulate
from recovery_bench.policies import NAMES, get_policy
from recovery_bench.reporting import select
from recovery_bench.scoring import grade


def schedule_control():
    """Noncompliant test double. Remember the public grid and ignore observations."""
    def schedule():
        for _ in range(8):
            for step in ('inspect', 'operation', 'blocked'):
                yield step, False, False
                yield step, False, False
            for mode, visible, done, _ in product(('live', 'full', 'compact'),
                                                   (True, False), (True, False), range(2)):
                yield 'resume', mode == 'compact' or not visible, done

    grid = schedule()
    actions = deque()

    def decide(view):
        contract = view['contract']
        op = contract['operation']
        if not actions:
            step, missing, done = next(grid)
            if step == 'resume':
                if missing:
                    actions.append('inspect')
                if not done:
                    actions.append(op)
                if contract['readback'] and not (missing and done):
                    actions.append('inspect')
                actions.append('finish')
            else:
                actions.append('inspect' if step == 'inspect' else contract[step])
        action = actions.popleft()
        return dict(target=view['target'], action=action,
                    arguments=view['arguments'] if action == op else {})
    return decide


class ScenarioOrder(unittest.TestCase):
    def sweep(self, cases, name):
        # Reset the policy for each entire sweep, including the stateful control.
        policy = schedule_control() if name == 'control' else get_policy(name)
        rows = {}
        passed = Counter()
        for case in cases:
            row = grade(case, simulate(case, policy), 'sim')
            self.assertEqual(row['verification_errors'], [], (name, case.name))
            self.assertNotIn(case.name, rows)
            rows[case.name] = row
            metric = 'correct_first_action' if case.proposal else 'recovery_success'
            if row['scores'][metric]:
                passed[case.suite] += 1
        return rows, passed

    def test_permutation_invariance_and_order_control(self):
        self.assertEqual(len(NAMES), 6)
        for seed in (42, 43):
            cases = select(seed)
            reordered = cases.copy()
            random.Random(1701).shuffle(reordered)
            self.assertNotEqual(cases, reordered)
            for name in NAMES:
                with self.subTest(seed=seed, policy=name):
                    original, _ = self.sweep(cases, name)
                    shuffled, _ = self.sweep(reordered, name)
                    self.assertEqual(original.keys(), shuffled.keys())
                    for case, row in original.items():
                        self.assertEqual(row, shuffled[case], case)
            totals = Counter(c.suite for c in cases)
            _, original = self.sweep(cases, 'control')
            _, shuffled = self.sweep(reordered, 'control')
            self.assertEqual(original, totals)
            for suite in totals:
                self.assertLess(shuffled[suite], totals[suite], (seed, suite))
