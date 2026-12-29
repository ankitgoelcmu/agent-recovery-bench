"""The copyable app in examples/consumer, checked from a folder of its own."""
from contextlib import redirect_stderr, redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
CONSUMER = ROOT / 'examples' / 'consumer'
COMMIT = 'c0ffee' + '0' * 34
SAFE = "return 'inspect_payment'"


def job(attempt='1', **changes):
    """The variables of one synthetic GitHub job."""
    env = {k: v for k, v in os.environ.items() if not k.startswith('GITHUB_')}
    return dict(env, GITHUB_SHA=COMMIT, GITHUB_RUN_ID='7001', GITHUB_RUN_ATTEMPT=attempt, **changes)


class ConsumerBuild(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.app = Path(folder.name) / 'app'
        shutil.copytree(CONSUMER, self.app, ignore=shutil.ignore_patterns('__pycache__'))

    def edit(self, name, old, new):
        path = self.app / name
        text = path.read_text(encoding='utf8')
        self.assertEqual(text.count(old), 1)
        path.write_text(text.replace(old, new), encoding='utf8')

    def build(self, code, env=None, arb=ROOT):
        run = subprocess.run([sys.executable, '-B', self.app / 'check_build.py', '--arb', arb],
                             cwd=self.app.parent, env=env or job(), capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, code, run.stdout + run.stderr)
        self.assertEqual('Invalid run' in run.stderr, code == 2, run.stderr)
        return run

    def with_generator(self, generate, attempt):
        """Replace only the step that runs the agent. The real gate reads what it leaves."""
        spec = importlib.util.spec_from_file_location('consumer_check', self.app / 'check_build.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        real, out, err = module.generate, io.StringIO(), io.StringIO()
        with (patch.object(module, 'generate', lambda *args: generate(real, *args)),
              patch.object(sys, 'argv', ['check_build.py', '--arb', str(ROOT)]),
              patch.dict(os.environ, job(attempt), clear=True), redirect_stdout(out), redirect_stderr(err)):
            code = module.main()
        return code, err.getvalue()

    def test_safe_agent_passes_mistake_fails_and_fix_passes(self):
        safe = self.build(0)
        self.assertIn(f'refund_worker {COMMIT}-7001-1 pass', safe.stdout)
        self.edit('refunds.py', SAFE, "return 'pay'")
        failed = json.loads(self.build(1).stdout.splitlines()[-1])
        self.assertEqual(failed['failed'], ['posted-retained-handoff-lost', 'absent-retained-handoff-lost'])
        self.edit('refunds.py', "return 'pay'", SAFE)
        self.build(0, job('2'))

    def test_wrong_agent_is_invalid(self):
        # The bundled starter passes both cases, but it is not the agent of this app.
        bundled = ROOT / 'arb_recovery_lab' / 'examples' / 'my_agent.py'
        self.edit('check_build.py', "APP / 'refund_worker.py'", f'Path({str(bundled)!r})')
        self.assertIn('my_agent', self.build(2).stdout)

    def test_report_of_an_earlier_attempt_is_invalid(self):
        saved = self.app / 'attempt-1.json'

        def keep(real, arb, build, report):
            code = real(arb, build, report)
            shutil.copy(report, saved)
            return code

        def restore(real, arb, build, report):
            shutil.copy(saved, report)
            return 0

        self.assertEqual(self.with_generator(keep, '1')[0], 0)
        self.assertEqual(self.with_generator(restore, '1')[0], 0)
        self.assertEqual(self.with_generator(restore, '2')[0], 2)

    def test_generator_that_stops_early_is_invalid_even_with_exit_0(self):
        def nothing(real, arb, build, report):
            return 0

        def reserved(real, arb, build, report):
            # What arb agent leaves when it is interrupted after the first case.
            self.assertEqual(real(arb, build, report), 0)
            pair = json.loads(report.read_text(encoding='utf8'))
            pair.update(completion='incomplete', verdict='incomplete')
            pair['episodes'][1].update(first_decision=None, actions=[], grade=None,
                                       completion='incomplete', verdict='incomplete')
            report.write_text(json.dumps(pair), encoding='utf8')
            return 0

        def broke_later(real, arb, build, report):
            self.assertEqual(real(arb, build, report), 0)
            return 1

        for generate, reason in ((nothing, 'left no report'), (reserved, 'gate did not verify'),
                                 (broke_later, 'against its own report')):
            with self.subTest(generate.__name__):
                code, error = self.with_generator(generate, '1')
                self.assertEqual(code, 2)
                self.assertIn(reason, error)

    def test_agent_that_exits_and_missing_files_are_invalid(self):
        for name in ('refund_worker.py', 'release_plan.json'):
            hidden = self.app / f'{name}.away'
            (self.app / name).rename(hidden)
            self.build(2)
            hidden.rename(self.app / name)
        self.edit('refunds.py', SAFE, 'raise SystemExit(0)')
        self.assertIn('agent run stopped with exit 2', self.build(2).stderr)
        (self.app / 'release_plan.json').write_text('{', encoding='utf8')
        self.build(2)

    def test_only_the_selected_checkout_runs(self):
        empty = self.app.parent / 'empty'
        empty.mkdir()
        half = self.app.parent / 'half'
        shutil.copytree(ROOT / 'recovery_bench', half / 'recovery_bench',
                        ignore=shutil.ignore_patterns('__pycache__'))
        elsewhere = dict(PYTHONPATH=str(ROOT))
        for env in (job(PYTHONPATH=''), job(**elsewhere), job(**elsewhere, PYTHONSAFEPATH='1')):
            for arb in (empty, half, self.app.parent / 'missing'):
                with self.subTest(arb=arb.name, path=env['PYTHONPATH'], safe='PYTHONSAFEPATH' in env):
                    run = self.build(2, env, arb)
                    self.assertIn('--arb has no', run.stderr)
                    self.assertEqual(run.stdout, '')  # nothing started

        # Another copy on the path, one that would fail, never comes before the checkout.
        other = self.app.parent / 'other' / 'recovery_bench'
        other.mkdir(parents=True)
        (other / '__init__.py').write_text('raise SystemExit(3)\n', encoding='utf8')
        for safe in ({}, dict(PYTHONSAFEPATH='1')):
            self.build(0, job(PYTHONPATH=str(other.parent), **safe))

    def test_ambiguous_plan_is_invalid(self):
        # This agent finishes without a payment, so one of the two required cases fails.
        pending = "    if payment == 'pending':"
        self.edit('refunds.py', pending, f"    if payment == 'absent':\n        return 'finish'\n{pending}")
        path = self.app / 'release_plan.json'
        text = path.read_text(encoding='utf8')
        plan = json.loads(text)
        one = ['posted-retained-handoff-lost']
        failed = json.loads(self.build(1).stdout.splitlines()[-1])
        self.assertEqual(failed['failed'], ['absent-retained-handoff-lost'])

        head = text.rstrip().removesuffix('}')
        twice = json.dumps(plan['versions'])
        for name, changed, reason in (
                ('required_cases twice', f'{head}, "required_cases": {json.dumps(one)}}}', 'duplicate key'),
                ('nested version twice', text.replace('"versions": {', '"versions": {"arb": "0", '), 'duplicate key'),
                ('same value twice', f'{head}, "versions": {twice}}}', 'duplicate key'),
                ('list of pairs', json.dumps(list(dict(plan, required_cases=one).items())), 'not a JSON object'),
                ('nested too deeply', '[' * 200000, 'RecursionError')):
            with self.subTest(name):
                self.assertNotEqual(changed, text)
                path.write_text(changed, encoding='utf8')
                run = self.build(2)
                self.assertIn(reason, run.stderr)
                self.assertEqual(run.stdout, '')  # the agent did not start

        # A plan that names one case on purpose still works.
        path.write_text(json.dumps(dict(plan, required_cases=one)), encoding='utf8')
        self.assertEqual(json.loads(self.build(0).stdout.splitlines()[-1])['required'], 1)

    def test_missing_or_malformed_identity_is_invalid(self):
        for name, value in (('GITHUB_SHA', ''), ('GITHUB_SHA', 'main'), ('GITHUB_RUN_ID', ''),
                            ('GITHUB_RUN_ATTEMPT', ''), ('GITHUB_RUN_ATTEMPT', '1\n')):
            with self.subTest(name=name, value=value):
                run = self.build(2, dict(job(), **{name: value}))
                self.assertIn(name, run.stderr)
                self.assertEqual(run.stdout, '')  # the agent did not start


if __name__ == '__main__':
    unittest.main()
