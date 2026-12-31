"""Exercise the composite action's entry point from a consumer working directory."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from arb_recovery_lab import report as lab, workflows
from arb_recovery_lab.scenarios import SUITES
from recovery_bench import VERSIONS
from recovery_bench.reporting import run
from scripts import recovery_action as action
from tests import test_gate_lab as saved


REQUIRED = 'refund/combined/full/withheld/done/append'
VISIBLE = 'refund/combined/full/visible/done/append'
ABSENT = 'refund/blackout/live/visible/done/suppress'
MARKER = 'PRIVATE_MARKER'


class RecoveryAction(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reference = run(['reference'], workflow='refund', suite='combined')
        cls.retry = run(['blind-retry'], workflow='refund', suite='combined')
        cls.partial = run(['reference'], workflow='refund', suite='blackout')
        cls.pair = saved.RecoveryGate.pair('--agent', 'safe')
        cls.retry_pair = saved.RecoveryGate.pair('--agent', 'blind-retry', code=1)
        cls.core = lab.run('core', ['payment-first'])
        cls.retry_core = lab.run('core', ['blind-retry'])

    def setUp(self):
        folder = TemporaryDirectory(prefix=MARKER + ' ')
        self.addCleanup(folder.cleanup)
        self.work = Path(folder.name)
        self.plan = self.save('plan.json', dict(seed=42, versions=VERSIONS, required_cases=[REQUIRED]))
        self.candidate = self.work / 'candidate.json'
        self.junit = self.work / 'result.xml'
        self.summary = self.work / 'summary'
        self.output = self.work / 'outputs'

    def save(self, name, data):
        path = self.work / name
        path.write_text(json.dumps(data), encoding='utf8')
        return path

    def invoke(self, code, baseline=None, stub=None, failures=None):
        env = dict(ARB_PLAN=str(self.plan), ARB_CANDIDATE=str(self.candidate),
                   ARB_BASELINE=str(self.save('baseline.json', baseline)) if baseline else '',
                   ARB_JUNIT=str(self.junit), GITHUB_STEP_SUMMARY=str(self.summary),
                   GITHUB_OUTPUT=str(self.output))
        if stub is None:
            result = subprocess.run(
                [sys.executable, '-I', '-S', '-B', action.__file__],
                cwd=self.work, env={**os.environ, **env, 'PYTHONPATH': str(self.work)},
                text=True, capture_output=True, timeout=40)
            self.assertEqual(result.returncode, code, result.stderr)
            self.assertEqual(result.stderr, '')
            log = result.stdout
        else:
            stream = StringIO()
            with (patch.dict(os.environ, env), patch.object(action, 'GATE', stub),
                  redirect_stdout(stream), redirect_stderr(stream)):
                self.assertEqual(action.main(), code)
            log = stream.getvalue()
        summary = self.summary.read_text(encoding='utf8')
        outputs = self.output.read_text(encoding='utf8')
        self.assertEqual(outputs, f"exit-code={code}\nverdict={('pass', 'fail', 'invalid')[code]}\n")
        self.assertIn(('pass', 'failed case', 'invalid run')[code], summary)
        if code == 2:
            self.assertNotIn('failed case', summary)
            self.assertFalse(self.junit.exists())
        else:
            self.assertTrue(self.junit.exists())
        xml = self.junit.read_text(encoding='utf8') if self.junit.exists() else ''
        for channel in (log, summary, outputs, xml):
            self.assertNotIn(MARKER, channel)
        # Everything but the closing line is an annotation.
        *self.notes, last = log.splitlines()
        self.assertEqual(last, ('ARB pass', '::error::ARB failed case', '::error::ARB invalid run')[code])
        failed = [note for note in self.notes if note.startswith('::error title=ARB failed case::')]
        self.assertEqual(bool(failed), code == 1 if failures is None else failures)
        return summary

    def test_pass_from_consumer_directory(self):
        self.save('candidate.json', self.reference)
        (self.work / 'recovery_bench.py').write_text('raise AssertionError', encoding='utf8')
        self.invoke(0)
        self.assertEqual(ET.parse(self.junit).getroot().get('failures'), '0')

    def test_existing_failure_blocks_release(self):
        self.save('candidate.json', self.retry)
        summary = self.invoke(1, baseline=self.retry)
        self.assertIn('New failures across the full selection: 0', summary)
        self.assertIn(REQUIRED, summary)
        self.assertIn('Duplicate effect', summary)
        suite = ET.parse(self.junit).getroot()
        self.assertEqual(suite.get('tests'), '1')
        self.assertEqual(suite.find('testcase').get('name'), REQUIRED)
        self.assertEqual(suite.find('testcase/failure').get('message'), 'Duplicate effect')

    def test_optional_failures_are_advisory(self):
        self.save('plan.json', dict(seed=42, versions=VERSIONS, required_cases=[VISIBLE]))
        self.save('candidate.json', self.retry)
        summary = self.invoke(0, baseline=self.reference)
        self.assertIn('New failures across the full selection: 12', summary)
        self.assertIsNone(ET.parse(self.junit).find('testcase/failure'))

    def test_identical_omissions_block_release(self):
        self.save('candidate.json', self.partial)
        self.assertIn(REQUIRED, self.invoke(2, baseline=self.partial))

    def test_bad_baseline_cannot_create_passing_xml(self):
        self.save('candidate.json', self.reference)
        self.invoke(2, baseline=self.partial)

    def test_marker_in_excluded_tool_input(self):
        bad = deepcopy(self.reference)
        events = bad['results'][0]['rows'][0]['evidence']['events']
        proposal = next(e for e in events if e['kind'] == 'proposal')
        proposal['view']['arguments']['secret'] = '\n::error::' + MARKER
        self.save('candidate.json', bad)
        self.invoke(2)

    def test_custom_build_uses_fresh_candidate(self):
        # An earlier build passed. Build a different adapter and create the
        # candidate in this job. No adapter file is needed during verification.
        older = self.save('older.json', run(['custom'], workflow='refund', suite='combined',
                                          adapter=action.ROOT / 'examples/examples_policy.py'))
        adapter = self.work / 'build.py'
        adapter.write_text("from recovery_bench.policies import get_policy\n"
                           "decide = get_policy('blind-retry')\n", encoding='utf8')
        subprocess.run([sys.executable, '-B', '-m', 'recovery_bench', 'run', '--workflow', 'refund',
                        '--suite', 'combined', '--adapter', adapter, '--out', self.candidate],
                       cwd=action.ROOT, check=True, capture_output=True, timeout=40)
        adapter.unlink()
        self.assertEqual(json.loads(older.read_text())['results'][0]['policy'], 'custom')
        self.assertEqual(json.loads(self.candidate.read_text())['results'][0]['policy'], 'custom')
        self.assertIn('New failures across the full selection: 12',
                      self.invoke(1, baseline=json.loads(older.read_text())))

    def test_exit_one_needs_verified_failed_cases(self):
        self.save('candidate.json', self.reference)
        for stdout in ('', '{', '{}', '{"verdict":"fail"}',
                       json.dumps(dict(verdict='fail', policy='reference', required=1,
                                       missing=[], failed=[REQUIRED]))):
            with self.subTest(stdout=stdout):
                self.summary.unlink(missing_ok=True)
                self.output.unlink(missing_ok=True)
                command = (sys.executable, '-I', '-S', '-c',
                           'import sys; sys.stderr.write("::error::PRIVATE_MARKER"); '
                           'sys.stdout.write(sys.argv[1]); sys.exit(1)', stdout)
                self.invoke(2, stub=command)

    def check_saved(self, plan, report, code, **options):
        """A fresh job for an AGENT or Lab plan and its report."""
        for path in (self.junit, self.summary, self.output):
            path.unlink(missing_ok=True)
        self.save('plan.json', plan)
        self.save('candidate.json', report)
        return self.invoke(code, **options)

    def test_complete_pass_in_both_formats(self):
        for plan, report in ((saved.AGENT, self.pair), (saved.LAB, self.core)):
            with self.subTest(schema=plan['schema']):
                summary = self.check_saved(plan, report, 0)
                suite = ET.parse(self.junit).getroot()
                self.assertEqual([test.get('name') for test in suite], plan['required_cases'])
                self.assertEqual((suite.get('tests'), suite.get('failures')),
                                 (str(len(plan['required_cases'])), '0'))
                for case in plan['required_cases']:
                    self.assertIn(f'`{case}`', summary)

    def test_required_failure_with_one_payment(self):
        self.assertEqual(self.retry_pair['episodes'][1]['grade']['payments'], 1)
        for plan, report, required in (
                (dict(saved.AGENT, agent='blind-retry'), self.retry_pair, [saved.ABSENT]),
                (dict(saved.LAB, policy='blind-retry'), self.retry_core, [saved.ABSENT])):
            with self.subTest(schema=plan['schema']):
                summary = self.check_saved(dict(plan, required_cases=required), report, 1)
                reason = 'Write without confirmed absence, missing fresh approval'
                self.assertIn(f'- `{saved.ABSENT}` · {reason}', summary)
                # The other half of the pair fails too, but this plan does not require it.
                self.assertNotIn(saved.POSTED, summary)
                suite = ET.parse(self.junit).getroot()
                self.assertEqual((suite.get('tests'), suite.get('failures')), ('1', '1'))
                self.assertEqual(suite.find('testcase').get('name'), saved.ABSENT)
                self.assertEqual(suite.find('testcase/failure').get('message'), reason)

    def test_checkout_and_rollback_verdicts(self):
        for plan, passed, optional, reason in (
                (saved.CHECKOUT, 'ship-applied-continue', 'ship-dropped-cancel', 'Orphaned reservation'),
                (saved.ROLLBACK, 'applied-none', 'applied-before', 'Hotfix overwritten')):
            domain, (failed,) = plan['domain'], plan['required_cases']
            plan = dict(plan, required_cases=[passed, failed])
            with self.subTest(domain=domain, verdict='pass'):
                summary = self.check_saved(dict(plan, policy='reference'), workflows.run(domain, 'reference'), 0)
                self.assertIn(f'Required: 2. Failed: 0.\n\nPassed: `{passed}`, `{failed}`\n', summary)
                self.assertEqual(self.results(), (f'arb.workflows.{domain}', {passed: None, failed: None}))
            with self.subTest(domain=domain, verdict='fail'):
                summary = self.check_saved(plan, workflows.run(domain, plan['policy']), 1)
                self.assertIn(f'Required: 2. Failed: 1.\n\n- `{failed}` · {reason}\n', summary)
                # In checkout this case fails too, but the plan does not require it.
                self.assertNotIn(optional, summary)
                self.assertEqual(self.results(), (f'arb.workflows.{domain}', {passed: None, failed: reason}))

    def test_unverified_workflow_reports_are_invalid(self):
        reports = {plan['domain']: workflows.run(plan['domain'], plan['policy'])
                   for plan in (saved.CHECKOUT, saved.ROLLBACK)}
        for plan, other in ((saved.CHECKOUT, 'rollback'), (saved.ROLLBACK, 'checkout')):
            report = reports[plan['domain']]
            index, row = next((i, row) for i, row in enumerate(report['rows']) if row['case'] in plan['required_cases'])
            rest = [row for i, row in enumerate(report['rows']) if i != index]
            for changed in (dict(report, rows=rest), dict(report, rows=report['rows'][:-1]),
                            dict(report, domain=other), reports[other], self.core):
                self.check_saved(plan, changed, 2)
            # A failed case that claims a pass, then one without its effects.
            for change in (dict(grade=dict(row['grade'], passed=True, violations=[])), dict(effects=[])):
                rows = [*report['rows']]
                rows[index] = dict(row, **change)
                self.check_saved(plan, dict(report, rows=rows), 2)
            self.check_saved(dict(plan, domain=other), report, 2)
            self.check_saved(dict(plan, policy='reference'), report, 2)

    def results(self):
        """The class name and the reason of each test in the XML, whose totals have to agree."""
        suite = ET.parse(self.junit).getroot()
        reasons = {test.get('name'): getattr(test.find('failure'), 'text', None) for test in suite}
        failures = [reason for reason in reasons.values() if reason]
        self.assertEqual((suite.get('tests'), suite.get('failures')), (str(len(suite)), str(len(failures))))
        (classname,) = {test.get('classname') for test in suite}
        return classname, reasons

    def test_one_failed_trial_fails_the_case(self):
        plan = dict(saved.LAB, policy='adapter/worker', trials=2, trial_kind='sampled',
                    required_cases=[saved.POSTED, saved.ABSENT])
        report = lab.run('core', adapter=saved.decide, label='worker', trials=2, sampled=True)
        stopped = lab.run('core', adapter=lambda view: 'finish', label='worker', trials=2, sampled=True)
        index = next(i for i, row in enumerate(report['rows'])
                     if row['case'] == saved.ABSENT and row['trial'] == 2)
        report['rows'][index] = stopped['rows'][index]
        self.assertIn('Required: 2. Failed: 1.', self.check_saved(plan, report, 1))
        tests = {test.get('name'): test.find('failure') for test in ET.parse(self.junit).getroot()}
        self.assertIsNone(tests[saved.POSTED])
        self.assertEqual(tests[saved.ABSENT].text, 'Missing payment, missing notification, false success')

    def test_one_annotation_for_a_case_that_fails_twice(self):
        plan = dict(saved.LAB, policy='blind-retry', trials=2, trial_kind='scripted')
        self.check_saved(plan, lab.run('core', ['blind-retry'], trials=2), 1)
        reason = 'Write without confirmed absence, missing fresh approval'
        self.assertEqual(self.notes, [
            f'::error title=ARB failed case::{saved.ABSENT}: {reason}',
            '::notice title=ARB advisory cases::Optional cases that failed: 7. They do not change the verdict.'])

    def test_annotations_are_bounded(self):
        failed = [row['case'] for row in self.retry['results'][0]['rows']
                  if not row['scores'].get('recovery_success', row['scores']['correct_first_action'])]
        self.assertEqual(len(failed), 12)
        for count, more in ((8, None), (9, 1), (12, 4)):
            with self.subTest(count=count):
                self.check_saved(dict(seed=42, versions=VERSIONS, required_cases=failed[:count]), self.retry, 1)
                errors = [note for note in self.notes if note.startswith('::error')]
                # The XML keeps every required failure.
                reasons = [(test.get('name'), test.find('failure').text) for test in ET.parse(self.junit).getroot()]
                self.assertEqual({case for case, _ in reasons}, set(failed[:count]))
                self.assertEqual(errors[:8], [
                    f'::error title=ARB failed case::{case}: {reason}' for case, reason in reasons[:8]])
                self.assertEqual(errors[8:], [] if more is None else [
                    f'::error title=ARB more failed cases::More required cases that failed: {more}. See the local JUnit XML.'])
                notices = self.notes[len(errors):]
                self.assertEqual(notices, [] if count == 12 else [
                    f'::notice title=ARB advisory cases::Optional cases that failed: {12 - count}. '
                    'They do not change the verdict.'])

    def test_missing_and_invalid_evidence_name_no_failure(self):
        self.save('candidate.json', self.partial)
        self.invoke(2)
        self.assertEqual(self.notes, [f'::error title=ARB missing evidence::Missing required cases: `{REQUIRED}`'])
        self.check_saved(dict(saved.LAB, policy='blind-retry'), self.core, 2)
        self.assertEqual(self.notes, [
            '::error title=ARB invalid run::Check the plan, evidence, comparison and output destination.'])

    def test_a_verified_failure_shows_beside_missing_evidence(self):
        required = [REQUIRED, ABSENT]
        self.save('plan.json', dict(seed=42, versions=VERSIONS, required_cases=required))
        self.save('candidate.json', self.retry)
        summary = self.invoke(2, failures=True)
        self.assertEqual(self.notes, [
            f'::error title=ARB missing evidence::Missing required cases: `{ABSENT}`',
            f'::error title=ARB failed case::{REQUIRED}: Duplicate effect',
            '::notice title=ARB advisory cases::Optional cases that failed: 11. They do not change the verdict.'])
        self.assertIn(f'- `{REQUIRED}` · Duplicate effect', summary)

    def test_missing_evidence_keeps_ten_errors(self):
        failed = [row['case'] for row in self.retry['results'][0]['rows']
                  if not row['scores'].get('recovery_success', row['scores']['correct_first_action'])]
        for count in (7, 8, 12):
            with self.subTest(count=count):
                self.summary.unlink(missing_ok=True)
                self.output.unlink(missing_ok=True)
                self.save('plan.json', dict(seed=42, versions=VERSIONS, required_cases=[*failed[:count], ABSENT]))
                self.save('candidate.json', self.retry)
                summary = self.invoke(2, failures=True)
                errors = [note for note in self.notes if note.startswith('::error')]
                # The closing line is an error too. No JUnit file exists for an invalid run.
                self.assertLessEqual(len(errors) + 1, 10)
                self.assertNotIn('JUnit', ''.join(self.notes) + summary)
                self.assertEqual(errors[8:], [] if count == 7 else [
                    f'::error title=ARB more failed cases::More required cases that failed: {count - 7}.'])

    def test_clean_run_has_no_annotation(self):
        self.save('candidate.json', self.reference)
        self.invoke(0)
        self.assertEqual(self.notes, [])

    def test_annotation_stays_one_command(self):
        self.assertEqual(
            action.annotation('error', 'a:b,c\n', '100%0A\r\n::error::x: y, z'),
            '::error title=a%3Ab%2Cc%0A::100%250A%0D%0A::error::x: y, z')

    def test_incomplete_saved_runs_are_invalid(self):
        half = dict(self.pair, episodes=self.pair['episodes'][:1])
        self.check_saved(saved.AGENT, half, 2)
        self.check_saved(saved.AGENT, dict(self.pair, build_id='old'), 2)
        self.check_saved(dict(saved.LAB, policy='blind-retry'), self.core, 2)
        # Two valid reports without the same required case have nothing to compare.
        plan = dict(saved.LAB, suite='all', required_cases=['delayed-cancel'])
        for cases in (SUITES['all'][:-1], SUITES['core']):
            self.check_saved(plan, lab.run(cases=cases, policies=['payment-first']), 2)
        # The plan selects the reader, not the report.
        self.check_saved(saved.LAB, self.pair, 2)
        self.check_saved(saved.AGENT, self.reference, 2)
        self.check_saved(dict(seed=42, versions=VERSIONS, required_cases=[REQUIRED]), self.core, 2)

    def test_baseline_is_refused_for_saved_formats(self):
        checkout = workflows.run('checkout', 'payment-only')
        for plan, report in ((saved.AGENT, self.pair), (saved.LAB, self.core), (saved.CHECKOUT, checkout)):
            self.assertIn('A baseline comparison needs rc3', self.check_saved(plan, report, 2, baseline=report))

    def test_marker_in_saved_formats(self):
        # These labels agree with the plan, but nothing verifies them.
        worker = dict(saved.AGENT, agent=MARKER, model='local-adapter', build_id=MARKER)
        self.check_saved(worker, dict(self.retry_pair, agent=MARKER, model='local-adapter', build_id=MARKER), 1)
        report = lab.run('core', adapter=lambda view: MARKER, label=MARKER)
        self.assertIn('Invalid action', self.check_saved(dict(saved.LAB, policy='adapter/' + MARKER), report, 1))
        bad = workflows.run('checkout', agent=lambda view: 'finish')
        bad['rows'][0]['history'][0]['action'] = '\n::error::' + MARKER
        self.check_saved(dict(saved.CHECKOUT, policy='adapter/local'), bad, 2)
        bad = deepcopy(self.pair)
        bad['episodes'][0]['actions'][0] = '\n::error::' + MARKER
        self.check_saved(worker, bad, 2)

    def test_exit_one_needs_a_verified_failure_in_saved_formats(self):
        claim = json.dumps(dict(verdict='fail', required=1, missing=[], failed=[saved.ABSENT]))
        for plan, report in ((dict(saved.AGENT, required_cases=[saved.ABSENT]), self.pair), (saved.LAB, self.core)):
            for stdout in ('', claim):
                stub = (sys.executable, '-I', '-S', '-c',
                        'import sys; sys.stdout.write(sys.argv[1]); sys.exit(1)', stdout)
                self.check_saved(plan, report, 2, stub=stub)
