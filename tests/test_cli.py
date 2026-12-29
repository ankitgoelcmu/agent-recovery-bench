import csv
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


class Interface(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def command(self, *args, expected=0):
        p = subprocess.run([sys.executable, '-B', '-m', 'recovery_bench', *args],
                           text=True, capture_output=True, timeout=40)
        self.assertEqual(p.returncode, expected, p.stderr)
        return p.stdout

    def test_gate_capabilities(self):
        raw = self.command('capabilities', '--json')
        self.assertEqual(raw, self.command('capabilities', '--json'))
        data = json.loads(raw)
        self.assertEqual(data['schema'], 'arb-capabilities/1')
        self.assertEqual(data['distribution'], 'agent-recovery-bench')
        self.assertRegex(data['code_sha256'], r'^[a-f0-9]{64}$')
        self.assertEqual(data['gate_contract'], 1)
        readers = data['readers']
        self.assertEqual(readers['simulator']['versions']['implementation'], '1.0.0rc3')
        self.assertEqual(readers['agent'], dict(schema='arb-agent/0.1', suites=['retained']))
        self.assertEqual(readers['lab']['schema'], 'arb-lab/0.1')
        self.assertEqual(readers['workflows'], dict(schema='arb-workflows/1',
                                                    domains=['checkout', 'rollback']))
        self.assertEqual(self.command('capabilities', expected=2), '')

    def test_generation_validation_and_exclusive_outputs(self):
        a, b, c = [self.root/name for name in ('a.json','b.json','c.json')]
        self.command('generate','--seed','42','--out',a)
        self.command('generate','--seed','42','--out',b)
        self.command('generate','--seed','43','--out',c)
        self.assertEqual(a.read_bytes(), b.read_bytes())
        self.assertNotEqual(a.read_bytes(), c.read_bytes())
        self.command('generate','--out',a,expected=2)
        self.command('validate',a)
        bad = json.loads(b.read_text())
        bad['cases'].pop()
        b.write_text(json.dumps(bad))
        self.command('validate',b,expected=2)

    def test_cli_reports_parity_and_strict(self):
        a, b, c = [self.root/name for name in ('a.json','b.json','c.csv')]
        self.assertIn('incident', self.command('list'))
        self.command('run','--domain','ecommerce','--strict','--out',a,'--csv',c)
        with c.open() as f:
            data = list(csv.DictReader(f))
        self.assertTrue(any(row['metric']=='premature_action' and row['eligible']=='8'
                            for row in data))
        self.command('run','--domain','ecommerce','--out',b)
        self.assertEqual(a.read_bytes(), b.read_bytes())
        self.assertEqual(json.loads(self.command('compare',a,b))['matched'],60)
        self.command('run','--out',a,expected=2)
        self.command('run','--engine','langgraph','--suite','evidence',expected=2)
        self.command('run','--policy','blind-retry','--strict',expected=1)
        self.command('run','--policy','blind-retry')
        self.command('report',a)
        self.command('validate',a)
        b.write_text('{"results":')
        self.command('report',b,expected=2)
        self.command('validate',b,expected=2)

    def test_adapter_that_stops_leaves_no_verdict(self):
        prior, agent = self.root/'prior.json', self.root/'agent.py'
        run = ['run', '--suite', 'combined', '--strict', '--adapter', agent, '--out']
        agent.write_text("from recovery_bench.policies import get_policy\ndecide = get_policy('reference')\n")
        self.command(*run, prior)
        evidence = prior.read_bytes()
        agent.write_text("from recovery_bench.policies import get_policy\ndecide = get_policy('blind-retry')\n")
        self.command(*run, self.root/'failed.json', expected=1)
        for stop in ('raise SystemExit(0)', 'import sys; sys.exit()', 'raise SystemExit(1)',
                     'import asyncio; raise asyncio.CancelledError'):
            for where, source in [
                ('load', stop), ('lookup', f'def __getattr__(name):\n    {stop}'),
                ('decision', f'def decide(view):\n    {stop}'),
                ('decision of an empty callable', 'class Worker:\n    def __len__(self): return 0\n'
                 f'    def __call__(self, view):\n        {stop}\ndecide = Worker()'),
            ]:
                with self.subTest(stop=stop, where=where):
                    agent.write_text(source + '\n')
                    out = self.root/'new.json'
                    self.assertEqual(self.command(*run, out, expected=2), '')
                    self.assertFalse(out.exists())
                    self.assertEqual(prior.read_bytes(), evidence)
        # An error while loading is no verified failure (1) either.
        agent.write_text('1 / 0\n')
        self.command(*run, self.root/'new.json', expected=2)
