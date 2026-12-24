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
