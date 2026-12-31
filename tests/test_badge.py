"""Offline SVG and CLI checks against the synthetic gate contract."""
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from recovery_bench import badge, gate
from tests.test_verdict_contract import CLI, FIXTURES, ROOT, SIMULATOR_CASE, write_json


class BadgeRendering(unittest.TestCase):
    def test_distinct_accessible_and_repeatable(self):
        marks = set()
        for verdict in ('pass', 'fail', 'inconclusive', 'invalid'):
            with self.subTest(verdict=verdict):
                svg = badge.render_badge(verdict, verified=True)
                self.assertEqual(svg, badge.render_badge(verdict, verified=True))
                root = ET.fromstring(svg)
                self.assertEqual(root.tag, '{http://www.w3.org/2000/svg}svg')
                self.assertEqual(root.get('role'), 'img')
                self.assertEqual(root.get('aria-label'), f'ARB {verdict}')
                self.assertEqual(root.findtext('{*}title'), f'ARB {verdict}')
                self.assertIn(verdict, root.findtext('{*}desc'))
                self.assertEqual([e.text for e in root.iterfind('.//{*}text')], ['ARB', verdict])
                marks.add(root.find('{*}path[@stroke]').get('d'))
        self.assertEqual(len(marks), 4)

    def test_metadata_is_inert_text(self):
        revision = 'rev <&> "v1" \'Ω\''
        evidence = '</desc><script>1</script><image href="remote" onload="go"/>'
        svg = badge.render_badge('fail', verified=True, revision=revision, evidence=evidence)
        root = ET.fromstring(svg)
        self.assertIn(revision, root.findtext('{*}desc'))
        self.assertIn(evidence, root.findtext('{*}desc'))
        self.assertIn('&lt;', svg)
        self.assertIn('&amp;', svg)
        self.assertIn('&quot;', svg)
        for element in root.iter():
            self.assertIn(element.tag.split('}')[-1], {'svg', 'title', 'desc', 'rect', 'path', 'g', 'text'})
            for name, value in element.attrib.items():
                self.assertFalse(name.startswith('on') or name.endswith('href'))
                self.assertNotIn('url(', value)
        with self.assertRaises(ValueError):
            badge.render_badge('pass', verified=True, revision='bad\x00revision')

    def test_missing_unknown_and_unverified_verdicts_are_invalid(self):
        invalid = badge.render_badge('invalid', verified=True)
        for verdict in (None, '', 'PASS', 'pass ', ['pass'], '<pass>'):
            self.assertEqual(badge.render_badge(verdict, verified=True), invalid)
        self.assertEqual(badge.render_badge('pass'), invalid)
        self.assertEqual(badge.render_badge('pass', verified=1), invalid)


class BadgeCLI(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        contract = json.loads(FIXTURES.read_text(encoding='utf8'))
        self.examples = contract['examples']['simulator']
        self.plan = write_json(self.work / 'plan.json', dict(
            seed=42, versions=contract['versions']['simulator'], required_cases=[SIMULATOR_CASE]))
        self.report = self.work / 'report.json'

    def command(self, *args, expected):
        result = subprocess.run([*CLI, *args], cwd=ROOT, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, expected, result.stderr)
        return result

    def check_badge(self, example):
        expected = self.examples[example]
        result = self.command('badge', '--plan', self.plan, self.report, expected=expected['exit_code'])
        self.assertEqual(result.stderr, b'')
        self.assertEqual(result.stdout, badge.render_badge(
            expected['json']['verdict'], verified=True).encode('utf-8'))

    def test_simulator_pass_failure_missing_and_damaged(self):
        for policy, suite, example in (
                ('reference', 'combined', 'pass'),
                ('blind-retry', 'combined', 'verified_failure'),
                ('reference', 'blackout', 'missing_required_case')):
            with self.subTest(example=example):
                self.report = self.work / f'{example}.json'
                self.command('run', '--seed', '42', '--workflow', 'refund', '--suite', suite,
                             '--policy', policy, '--out', self.report, expected=0)
                self.check_badge(example)

        self.report = self.work / 'pass.json'
        report = json.loads(self.report.read_text(encoding='utf8'))
        report['results'][0]['rows'][0]['evidence']['service']['effects'].clear()
        write_json(self.report, report)
        self.check_badge('damaged_evidence')

    def test_unreadable_and_self_reported_pass_cannot_pass(self):
        self.check_badge('damaged_evidence')
        for data in ('', '{', '{"verdict":"pass","policy":"unverified"}'):
            self.report.write_text(data, encoding='utf8')
            self.check_badge('damaged_evidence')

    def test_metadata_and_new_file_output(self):
        self.command('run', '--seed', '42', '--workflow', 'refund', '--suite', 'combined',
                     '--policy', 'reference', '--out', self.report, expected=0)
        output = self.work / 'badge.svg'
        args = ('badge', '--plan', self.plan, self.report, '--revision', 'rev-Ω',
                '--evidence', 'review/report.json')
        stdout = self.command(*args, expected=0).stdout
        self.assertEqual(self.command(*args, '--out', output, expected=0).stdout, b'')
        self.assertEqual(output.read_bytes(), stdout)
        self.assertEqual(stdout, badge.render_badge(
            'pass', verified=True, revision='rev-Ω', evidence='review/report.json').encode('utf-8'))
        before = self.plan.read_bytes()
        self.assertTrue(self.command(*args, '--out', self.plan, expected=2).stderr)
        self.assertEqual(self.plan.read_bytes(), before)
        self.plan = self.work / 'missing.json'
        self.check_badge('damaged_evidence')

    def test_reject_mismatched_unknown_and_missing_gate_results(self):
        pairs = [(1, {'verdict': 'pass'}), (0, {'verdict': 'fail'}),
                 (2, {'verdict': 'pass'}), (False, {'verdict': 'pass'}),
                 (0, {'verdict': 'inconclusive'}), (0, {}), (0, None)]
        for index, (code, result) in enumerate(pairs):
            with self.subTest(code=code, result=result), patch.object(
                    gate, 'evaluate', return_value=(code, result)):
                args = SimpleNamespace(plan=self.plan, report=self.report, revision='', evidence='',
                                       out=self.work / f'{index}.svg')
                self.assertEqual(badge.execute(args, None), 2)
                self.assertEqual(args.out.read_bytes(), badge.render_badge('invalid').encode('utf-8'))
