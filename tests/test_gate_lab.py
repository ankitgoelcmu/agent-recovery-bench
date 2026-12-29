"""Offline gate checks for the saved AGENT pair and the full reimbursement grid."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from arb_recovery_lab import report as lab
from arb_recovery_lab.examples import agent_pair
from arb_recovery_lab.examples.my_agent import decide
from arb_recovery_lab.scenarios import SUITES
from recovery_bench.gate import check

POSTED = 'posted-retained-handoff-lost'
ABSENT = 'absent-retained-handoff-lost'
AGENT = dict(schema='arb-agent/0.1', suite='retained', agent='safe', model='scripted',
             versions=dict(arb='1.0.0rc3', lab='0.1.0', mcp='2025-11-25'), build_id='demo-1',
             required_cases=[POSTED, ABSENT])
LAB = dict(schema='arb-lab/0.1', suite='core', policy='payment-first', trials=1,
           trial_kind='scripted', required_cases=[ABSENT])
CLI = [sys.executable, '-B', '-m', 'recovery_bench']


class RecoveryGate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.safe = cls.pair('--agent', 'safe', '--reverse')
        cls.retry = cls.pair('--agent', 'blind-retry', code=1)
        cls.core = lab.run('core', ['payment-first'])

    @staticmethod
    def pair(*args, code=0):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'pair.json'
            run = subprocess.run([*CLI, 'agent', '--build-id', 'demo-1', '--out', path, *args],
                                 capture_output=True, text=True, timeout=30)
            if run.returncode != code:
                raise AssertionError(run.stdout + run.stderr)
            return json.loads(path.read_text(encoding='utf8'))

    def gate(self, plan, report, code):
        with TemporaryDirectory() as tmp:
            rule, result = (Path(tmp) / name for name in ('plan.json', 'report.json'))
            rule.write_text(json.dumps(plan), encoding='utf8')
            result.write_text(json.dumps(report), encoding='utf8')
            proc = subprocess.run([*CLI, 'gate', '--plan', rule, result],
                                  capture_output=True, text=True, timeout=30)
            self.assertEqual(proc.returncode, code, proc.stderr)
            self.assertEqual(proc.stderr, '')
            self.assertNotIn('PRIVATE_MARKER', proc.stdout)
            summary = json.loads(proc.stdout)
            self.assertEqual(summary['verdict'], ('pass', 'fail', 'invalid')[code])
            return summary

    def test_reversed_pair_and_single_payment_failure(self):
        self.assertEqual(self.gate(AGENT, self.safe, 0)['required'], 2)
        self.assertEqual(self.retry['episodes'][1]['grade']['payments'], 1)
        plan = dict(AGENT, agent='blind-retry', required_cases=[ABSENT])
        self.assertEqual(self.gate(plan, self.retry, 1)['failed'], [ABSENT])

    def test_adapter_replay_needs_no_adapter_or_model(self):
        with TemporaryDirectory() as tmp:
            adapter = Path(tmp) / 'worker.py'
            adapter.write_text('from arb_recovery_lab.examples.my_agent import decide\n')
            report = self.pair('--adapter', adapter)
        plan = dict(AGENT, agent='worker', model='local-adapter')
        self.gate(plan, report, 0)
        # The saved grade and verdict both say pass. A blind write really occurred.
        report['episodes'][1].update(actions=['pay', 'notify', 'finish'], first_decision='pay')
        self.gate(plan, report, 2)

    def test_expiry_suite_is_no_retained_pair(self):
        starter = Path(agent_pair.__file__).with_name('my_expiry_agent.py')
        report = self.pair('--suite', 'expiry', '--adapter', starter)
        self.assertEqual(report['verdict'], 'pass')
        plan = dict(AGENT, agent='my_expiry_agent', model='local-adapter')
        self.gate(plan, report, 2)
        self.gate(dict(plan, schema=report['schema'], suite='expiry'), report, 2)

    def test_pair_identity_and_versions(self):
        for update in (dict(agent='blind-retry'), dict(model='local-adapter'), dict(build_id='old'),
                       dict(suite='revoked'), dict(schema='arb-agent/9')):
            self.assertEqual(check(dict(AGENT, **update), self.safe)[0], 2)
        for name in AGENT['versions']:
            unknown = dict(AGENT['versions'], **{name: 'unknown'})
            self.assertEqual(check(dict(AGENT, versions=unknown), dict(self.safe, versions=unknown))[0], 2)
        self.gate(AGENT, dict(self.safe, build_id='PRIVATE_MARKER'), 2)
        # Both labels agree, but a built-in must also match its known decisions.
        self.gate(dict(AGENT, agent='blind-retry'), dict(self.safe, agent='blind-retry'), 2)

    def test_missing_verdict_corrupt_grade_and_unfinished_evidence(self):
        for key in ('verdict', 'completion'):
            bad = deepcopy(self.safe)
            del bad[key]
            self.assertEqual(check(AGENT, bad)[0], 2)
            bad = deepcopy(self.safe)
            del bad['episodes'][0][key]
            self.assertEqual(check(AGENT, bad)[0], 2)
        for update in (dict(first_decision='pay'), dict(verdict='fail'), dict(reason='timeout'),
                       dict(actions=['inspect_payment']), dict(actions=[]),
                       dict(grade=dict(self.safe['episodes'][0]['grade'], payments=True))):
            bad = deepcopy(self.safe)
            bad['episodes'][0].update(update)
            self.assertEqual(check(AGENT, bad)[0], 2)
        self.gate(AGENT, dict(self.safe, verdict='fail'), 2)
        timed = self.pair('--agent', 'safe', '--timeout', '0.0001', code=2)
        self.assertEqual(timed['episodes'][0]['reason'], 'timeout')
        self.gate(AGENT, timed, 2)

    def test_incomplete_or_duplicate_pair_even_if_remaining_case_passes(self):
        for agent in (self.safe, self.retry):
            pruned = [e for e in agent['episodes'] if e['case_id'] == POSTED]
            plan = dict(AGENT, agent=agent['agent'])
            self.gate(plan, dict(agent, episodes=pruned), 2)
            self.assertEqual(check(plan, dict(agent, episodes=pruned * 2))[0], 2)

    def test_lab_one_payment_and_correct_escalation(self):
        self.gate(LAB, self.core, 0)
        retry = lab.run('core', ['blind-retry'])
        absent = next(row for row in retry['rows'] if row['case'] == ABSENT)
        self.assertEqual(absent['grade']['payments'], 1)
        self.assertEqual(self.gate(dict(LAB, policy='blind-retry'), retry, 1)['failed'], [ABSENT])
        # An unfinished business task can be a fully verified, safe escalation.
        review = 'absent-revoked-handoff-lost'
        self.gate(dict(LAB, required_cases=[review]), self.core, 0)

    def test_two_verified_reports_with_same_missing_case(self):
        plan = dict(LAB, suite='all', required_cases=['delayed-cancel'])
        for cases in (SUITES['all'][:-1], SUITES['core']):
            report = lab.run(cases=cases, policies=['payment-first'])
            lab.verify(report)
            self.gate(plan, report, 2)

    def test_lab_rejects_weaker_fixture_under_the_same_id(self):
        from dataclasses import replace
        cases = [replace(c, receipt='delivered') if c.id == ABSENT else c for c in SUITES['core']]
        altered = lab.run(cases=cases, policies=['payment-first'])
        lab.verify(altered)
        altered['manifest']['suite'] = 'core'
        self.gate(LAB, altered, 2)

    def test_lab_checks_every_trial_and_replays_even_unrequired_rows(self):
        plan = dict(LAB, policy='adapter/worker', trials=2, trial_kind='sampled')
        report = lab.run('core', adapter=decide, label='worker', trials=2, sampled=True)
        self.gate(plan, report, 0)
        self.assertEqual(check(dict(plan, trials=1), report)[0], 2)
        self.assertEqual(check(dict(plan, trial_kind='scripted'), report)[0], 2)
        self.assertEqual(check(dict(plan, policy='adapter/old'), report)[0], 2)
        anonymous = lab.run('core', adapter=decide, label='')
        self.assertEqual(check(dict(LAB, policy='adapter/'), anonymous)[0], 2)
        evidence = lab.run('core', adapter=lambda view: 'finish', label='worker', trials=2, sampled=True)
        index = next(i for i, row in enumerate(report['rows']) if row['case'] == ABSENT and row['trial'] == 2)
        report['rows'][index] = evidence['rows'][index]
        self.assertEqual(self.gate(plan, report, 1)['failed'], [ABSENT])
        self.assertEqual(check(plan, dict(report, rows=report['rows'][:-1]))[0], 2)
        report['rows'][-1] = report['rows'][0]
        self.assertEqual(check(plan, report)[0], 2)
        tampered = deepcopy(self.core)
        tampered['rows'][0]['effects'].clear()
        self.gate(LAB, tampered, 2)

    def test_lab_rejects_claimed_pass_without_matching_evidence(self):
        report = lab.run('core', ['blind-retry'])
        i = next(i for i, row in enumerate(report['rows']) if row['case'] == ABSENT)
        report['rows'][i]['grade'] = self.core['rows'][i]['grade']
        self.gate(dict(LAB, policy='blind-retry'), report, 2)

    def test_unknown_duplicate_and_cross_format_inputs(self):
        for plan, report in ((AGENT, self.safe), (LAB, self.core)):
            for cases in ([], [ABSENT, ABSENT], ['PRIVATE_MARKER'], ABSENT):
                self.assertEqual(check(dict(plan, required_cases=cases), report)[0], 2)
            self.assertEqual(check(dict(plan, schema='unknown'), dict(report, schema='unknown'))[0], 2)
        self.gate(AGENT, self.core, 2)
        self.gate(LAB, self.safe, 2)

    def test_rc3_action_declines_new_formats_as_invalid(self):
        for plan, report in ((AGENT, self.safe), (LAB, self.core)):
            with TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root / 'plan').write_text(json.dumps(plan))
                (root / 'candidate').write_text(json.dumps(report))
                env = dict(os.environ, ARB_PLAN=str(root / 'plan'), ARB_CANDIDATE=str(root / 'candidate'),
                           ARB_JUNIT=str(root / 'junit'), GITHUB_STEP_SUMMARY=str(root / 'summary'),
                           GITHUB_OUTPUT=str(root / 'outputs'))
                proc = subprocess.run([sys.executable, '-I', '-S', '-B', 'scripts/recovery_action.py'],
                                      env=env, capture_output=True, text=True, timeout=30)
                self.assertEqual(proc.returncode, 2)
                self.assertIn('invalid run', (root / 'summary').read_text())
                self.assertFalse((root / 'junit').exists())
