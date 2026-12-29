"""CLI-level examples for the versioned ARB gate JSON contract."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from types import SimpleNamespace

import arb_recovery_lab
from arb_recovery_lab import report as lab
from arb_recovery_lab.examples import agent_pair
from recovery_bench import VERSIONS


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / 'examples' / 'verdict-contract' / 'manifest.json'
CLI = [sys.executable, '-B', '-m', 'recovery_bench']
ABSENT = 'absent-retained-handoff-lost'
POSTED = 'posted-retained-handoff-lost'
SIMULATOR_CASE = 'refund/combined/full/withheld/done/append'
BUILD_ID = 'contract-v1'
AGENT_VERSIONS = dict(arb='1.0.0rc3', lab='0.1.0', mcp='2025-11-25')


def write_json(path, value):
    path.write_text(json.dumps(value), encoding='utf8')
    return path


class VerdictContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contract = json.loads(FIXTURES.read_text(encoding='utf8'))
        cls.examples = cls.contract['examples']

    def setUp(self):
        self.temp = TemporaryDirectory()
        self.work = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def new_path(self, stem):
        return self.work / f'{stem}-{len(list(self.work.iterdir()))}.json'

    def command(self, *args, expected=0):
        result = subprocess.run([*args], cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, expected, result.stderr)
        return result

    def gate(self, reader, example, plan, report):
        plan_path = write_json(self.work / f'{reader}-plan.json', plan)
        report_path = write_json(self.work / f'{reader}-{example}-report.json', report)
        result = self.command(*CLI, 'gate', '--plan', str(plan_path), str(report_path),
                              expected=self.examples[reader][example]['exit_code'])
        self.assertEqual(result.stderr, '')
        parsed = json.loads(result.stdout)
        self.assertEqual(parsed, self.examples[reader][example]['json'])
        return result, parsed

    def simulator(self, policy='reference', suite='combined'):
        report_path = self.new_path(f'simulator-{policy}-{suite}')
        self.command(*CLI, 'run', '--seed', '42', '--workflow', 'refund', '--suite', suite,
                     '--policy', policy, '--out', str(report_path))
        return json.loads(report_path.read_text(encoding='utf8'))

    def simulator_plan(self):
        return dict(seed=42, versions=VERSIONS.copy(), required_cases=[SIMULATOR_CASE])

    def agent(self, name):
        report_path = self.new_path(f'agent-{name}')
        self.command(*CLI, 'agent', '--agent', name, '--build-id', BUILD_ID,
                     '--out', str(report_path), expected=0 if name == 'safe' else 1)
        return json.loads(report_path.read_text(encoding='utf8'))

    def agent_plan(self, name):
        return dict(
            schema=agent_pair.SCHEMA,
            suite='retained',
            versions=AGENT_VERSIONS,
            agent=name,
            model='scripted',
            build_id=BUILD_ID,
            required_cases=[POSTED, ABSENT] if name == 'safe' else [ABSENT],
        )

    def lab_report(self, policy):
        report_path = self.new_path(f'lab-{policy}')
        self.command(sys.executable, '-B', '-m', 'arb_recovery_lab', 'run',
                     '--suite', 'core', '--policy', policy, '--trials', '2',
                     '--out', str(report_path))
        return json.loads(report_path.read_text(encoding='utf8'))

    @staticmethod
    def lab_plan(policy):
        return dict(schema=lab.SCHEMA, suite='core', policy=policy, trials=2,
                    trial_kind='scripted', required_cases=[ABSENT])

    def test_manifest_pins_the_cli_and_reader_versions(self):
        versions = self.contract['versions']
        self.assertEqual(versions['simulator'], VERSIONS)
        self.assertEqual(versions['agent'], dict(schema=agent_pair.SCHEMA, **AGENT_VERSIONS))
        self.assertEqual(versions['lab'], dict(schema=lab.SCHEMA, version=arb_recovery_lab.__version__))
        self.assertEqual(self.contract['contract'], 'arb-gate-json')
        self.assertEqual(self.contract['contract_version'], 1)
        self.assertEqual(self.contract['cli_build']['kind'], 'source')
        self.assertEqual(
            self.contract['cli_build']['minimum_commit'],
            'b42f7d1d6e844067dc34fa0a8e8c4d6d5bef5f17',
        )
        self.assertEqual(
            self.contract['cli_build']['supported_readers'],
            ['simulator', 'agent', 'lab'],
        )
        self.assertEqual(self.contract['published_release']['version'], '1.0.0rc4')
        self.assertEqual(self.contract['published_release']['distribution'], 'PyPI')
        self.assertEqual(self.contract['published_release']['supported_readers'], ['simulator'])
        result = self.command(*CLI, '--version')
        expected = (
            f"ARB {self.contract['cli_version']} "
            f"(report implementation {VERSIONS['implementation']})"
        )
        self.assertEqual(result.stdout.strip(), expected)

    def test_simulator_pass_failure_missing_case_and_damaged_evidence(self):
        plan = self.simulator_plan()
        self.gate('simulator', 'pass', plan, self.simulator())
        self.gate('simulator', 'verified_failure', plan, self.simulator('blind-retry'))

        # A filtered but otherwise valid report may disclose its verified policy.
        self.gate('simulator', 'missing_required_case', plan,
                  self.simulator(suite='blackout'))

        damaged = self.simulator()
        damaged['results'][0]['rows'][0]['evidence']['service']['effects'].clear()
        damaged['results'][0]['policy'] = 'PRIVATE_MARKER'
        result, parsed = self.gate('simulator', 'damaged_evidence', plan, damaged)
        self.assertNotIn('PRIVATE_MARKER', result.stdout)
        self.assertNotIn('policy', parsed)

    def test_agent_pass_failure_incomplete_pair_and_damaged_evidence(self):
        safe_plan = self.agent_plan('safe')
        self.gate('agent', 'pass', safe_plan, self.agent('safe'))
        self.gate('agent', 'verified_failure', self.agent_plan('blind-retry'),
                  self.agent('blind-retry'))

        incomplete = self.agent('safe')
        incomplete['episodes'].pop()
        result, parsed = self.gate('agent', 'incomplete_pair', safe_plan, incomplete)
        self.assertNotIn('agent', parsed)

        private_marker = self.agent('safe')
        private_marker['agent'] = 'PRIVATE_MARKER'
        result, parsed = self.gate('agent', 'incomplete_pair', safe_plan, private_marker)
        self.assertNotIn('PRIVATE_MARKER', result.stdout)
        self.assertNotIn('agent', parsed)

        damaged = self.agent('safe')
        damaged['episodes'][0]['actions'][0] = 'PRIVATE_MARKER'
        result, parsed = self.gate('agent', 'damaged_evidence', safe_plan, damaged)
        self.assertNotIn('PRIVATE_MARKER', result.stdout)
        self.assertNotIn('agent', parsed)

    def test_lab_pass_failure_missing_trial_and_damaged_evidence(self):
        plan = self.lab_plan('payment-first')
        self.gate('lab', 'pass', plan, self.lab_report('payment-first'))
        self.gate('lab', 'verified_failure', self.lab_plan('blind-retry'),
                  self.lab_report('blind-retry'))

        incomplete = self.lab_report('payment-first')
        incomplete['rows'] = [row for row in incomplete['rows'] if row['trial'] == 1]
        result, parsed = self.gate('lab', 'missing_trial', plan, incomplete)
        self.assertNotIn('policy', parsed)

        private_marker = self.lab_report('payment-first')
        private_marker['manifest']['policies'] = ['PRIVATE_MARKER']
        result, parsed = self.gate('lab', 'missing_trial', plan, private_marker)
        self.assertNotIn('PRIVATE_MARKER', result.stdout)
        self.assertNotIn('policy', parsed)

        damaged = self.lab_report('payment-first')
        damaged['rows'][0]['effects'].clear()
        result, parsed = self.gate('lab', 'damaged_evidence', plan, damaged)
        self.assertNotIn('policy', parsed)
        self.assertNotIn('PRIVATE_MARKER', result.stdout)

    def test_empty_invalid_json_and_mismatched_status_are_not_contract_results(self):
        expected = self.examples['simulator']['pass']

        def assert_contract_response(result, example):
            self.assertEqual(result.returncode, example['exit_code'])
            self.assertEqual(json.loads(result.stdout), example['json'])

        with self.assertRaises(json.JSONDecodeError):
            assert_contract_response(SimpleNamespace(returncode=0, stdout='', stderr=''), expected)
        with self.assertRaises(json.JSONDecodeError):
            assert_contract_response(SimpleNamespace(returncode=0, stdout='{not-json', stderr=''), expected)
        with self.assertRaises(AssertionError):
            assert_contract_response(SimpleNamespace(returncode=2, stdout=json.dumps(expected['json']),
                                                    stderr=''), expected)
        failure = self.examples['simulator']['verified_failure']
        with self.assertRaises(AssertionError):
            assert_contract_response(SimpleNamespace(returncode=0, stdout=json.dumps(failure['json']),
                                                    stderr=''), failure)


if __name__ == '__main__':
    unittest.main()
