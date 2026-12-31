"""Setup checks in an installed copy. The real release contract runs with the wheel, in check_dist.py."""
import base64
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib
import unittest
from unittest.mock import patch
import venv

from recovery_bench import doctor

ROOT = Path(__file__).resolve().parents[1]
HEALTHY = """\
python      ok
package     ok
langgraph   absent
conformance ok
output      ok
"""
# The command as installed, without the minute that the release contract can take.
RUN = ("import sys; from recovery_bench import cli, doctor; "
       "doctor.conformance = lambda: ('ok', None); sys.exit(cli.main())")


class Doctor(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.cwd = self.root / 'work'
        self.cwd.mkdir()

    def install(self):
        """What pip leaves: both packages, and a record with the hash of each file."""
        env = self.root / 'env'
        venv.create(env, with_pip=False, symlinks=os.name != 'nt')
        self.python = env / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
        self.site = Path(self.python_says('import sysconfig; print(sysconfig.get_path("purelib"))'))
        for name in ('recovery_bench', 'arb_recovery_lab'):
            shutil.copytree(ROOT / name, self.site / name, ignore=shutil.ignore_patterns('tests', '__pycache__'))
        self.info = self.site / 'agent_recovery_bench-1.0.0rc5.dist-info'
        self.info.mkdir()
        (self.info / 'METADATA').write_text(
            'Metadata-Version: 2.4\nName: agent-recovery-bench\nVersion: 1.0.0rc5\nProvides-Extra: langgraph\n'
            'Requires-Dist: langgraph==1.3.6 ; extra == "langgraph"\n'
            'Requires-Dist: langgraph-checkpoint-sqlite==3.2.0 ; extra == "langgraph"\n')
        rows = [f'{self.info.name}/RECORD,,']
        for path in sorted(p for p in self.site.rglob('*') if p.is_file()):
            data = path.read_bytes()
            digest = base64.urlsafe_b64encode(sha256(data).digest()).rstrip(b'=').decode()
            rows.append(f'{path.relative_to(self.site).as_posix()},sha256={digest},{len(data)}')
        (self.info / 'RECORD').write_text('\n'.join(rows) + '\n')

    def python_says(self, code):
        return subprocess.run([self.python, '-I', '-c', code], check=True, text=True, capture_output=True,
                              timeout=60).stdout.strip()

    def check(self, *args, expected=0):
        p = subprocess.run([self.python, '-I', '-B', '-c', RUN, 'doctor', '--check', *args], cwd=self.cwd,
                           text=True, capture_output=True, timeout=60)
        self.assertEqual(p.returncode, expected, p.stdout + p.stderr)
        self.assertNotIn(str(self.root), p.stdout)
        self.assertEqual(list(self.cwd.glob('arb-doctor-*')), [])
        return p.stdout

    def add(self, name, version):
        info = self.site / f'{name.replace("-", "_")}-{version}.dist-info'
        info.mkdir()
        (info / 'METADATA').write_text(f'Metadata-Version: 2.4\nName: {name}\nVersion: {version}\n')
        return info

    def test_installation(self):
        self.install()
        self.assertEqual(self.check('--strict'), HEALTHY)
        self.assertEqual(self.check(), HEALTHY)

        broken = HEALTHY.replace('package     ok', f'package     broken\n  fix: {doctor.REINSTALL}')
        module = self.site / 'arb_recovery_lab/community.py'
        before = module.read_bytes()
        module.write_bytes(before + b'\n')
        self.assertEqual(self.check(expected=2), broken)
        module.unlink()
        self.assertEqual(self.check(expected=2), broken)
        module.write_bytes(before)
        self.assertEqual(self.check(), HEALTHY)

        record = self.info / 'RECORD'
        listed = record.read_text()
        record.unlink()
        self.assertEqual(self.check(expected=2), broken)
        record.write_text('other.py,,\n')
        self.assertEqual(self.check(expected=2), broken)
        record.write_text(listed)
        shutil.rmtree(self.info)
        self.assertEqual(self.check(expected=2), broken)

    def test_record_without_a_required_file(self):
        self.install()
        broken = HEALTHY.replace('package     ok', f'package     broken\n  fix: {doctor.REINSTALL}')
        record = self.info / 'RECORD'
        rows = record.read_text().splitlines(keepends=True)
        module = 'arb_recovery_lab/community.py'
        # The hashes that remain are right in both.
        for kept in ([r for r in rows if r.startswith('recovery_bench/doctor.py,')],
                     [r for r in rows if not r.startswith(module)]):
            record.write_text(''.join(kept))
            self.assertEqual(self.check(expected=2), broken)
        (self.site / module).unlink()
        self.assertEqual(self.check(expected=2), broken)

    def test_required_files(self):
        shipped = {path.relative_to(ROOT).as_posix() for name in ('recovery_bench', 'arb_recovery_lab')
                   for path in (ROOT / name).rglob('*')
                   if path.is_file() and not {'tests', '__pycache__'} & set(path.parts)}
        shipped -= {path.relative_to(ROOT).as_posix() for path in (ROOT / 'arb_recovery_lab').glob('*.md')}
        listed = (ROOT / 'recovery_bench/files.txt').read_text(encoding='utf8').splitlines()
        self.assertEqual(listed, sorted(shipped), 'List each file that the wheel installs in recovery_bench/files.txt')

    def test_optional_packages(self):
        self.install()
        old = self.add('langgraph', '1.3.6')
        advice = self.check()
        self.assertIn('langgraph   advisory\n  fix: ', advice)
        self.assertEqual(self.check('--strict', expected=1), advice)
        self.add('langgraph-checkpoint-sqlite', '3.2.0')
        self.assertIn('langgraph   ok\n', self.check())
        shutil.rmtree(old)
        self.add('langgraph', '1.2.0')
        advice = self.check()
        self.assertIn('langgraph   advisory\n  fix: ', advice)
        self.assertEqual(self.check('--strict', expected=1), advice)
        # A broken check outranks advice.
        broken = self.check('--output-dir', self.cwd / 'missing', expected=2)
        self.assertIn('advisory', broken)
        self.assertEqual(self.check('--strict', '--output-dir', self.cwd / 'missing', expected=2), broken)

    def test_output_folder(self):
        for place in (self.root / 'missing', Path(__file__)):
            self.assertEqual(doctor.output(place)[0], 'broken')
        with patch('recovery_bench.doctor.TemporaryDirectory', side_effect=PermissionError):
            self.assertEqual(doctor.output(self.cwd)[0], 'broken')
        self.assertEqual(doctor.output(self.cwd), ('ok', None))
        self.assertEqual(list(self.cwd.iterdir()), [])

    @unittest.skipIf(os.name == 'nt' or os.geteuid() == 0, 'this user can write to every folder')
    def test_unwritable_folder(self):
        self.cwd.chmod(0o500)
        self.addCleanup(self.cwd.chmod, 0o700)
        self.assertEqual(doctor.output(self.cwd)[0], 'broken')

    def test_adapter(self):
        mark = self.root / 'ran'
        path = self.root / 'agent.py'

        def status(text, trusted=False):
            path.write_text(text)
            result, fix = doctor.adapter(path, trusted)
            self.assertEqual(fix is None, result == 'ok')
            return result

        good = f'open({str(mark)!r}, "w").close()\ndef decide(view):\n    return "wait"\n'
        self.assertEqual(status(good), 'ok')
        self.assertFalse(mark.exists())
        self.assertEqual(status(good, trusted=True), 'ok')
        self.assertTrue(mark.exists())

        late = 'globals()["decide"] = print\n'
        self.assertEqual((status(late), status(late, trusted=True)), ('broken', 'ok'))
        for text in ('def other(view): pass\n', 'def outer():\n    def decide(view): pass\n', 'print(decide)\n',
                     'def decide(view:\n', '\0'):
            self.assertEqual(status(text), 'broken', text)
        define = 'def decide(view): pass\n'
        for text in ('decide = 1\n', define + 'raise RuntimeError("private-note-7")\n',
                     define + 'raise SystemExit(0)\n'):
            self.assertEqual((status(text), status(text, trusted=True)), ('ok', 'broken'), text)
        with patch('recovery_bench.doctor.ADAPTER_SECONDS', 1):
            self.assertEqual(status(define + 'import time; time.sleep(60)\n', trusted=True), 'broken')
        for other in (self.root / 'missing.py', self.root, ROOT / 'README.md'):
            self.assertEqual(doctor.adapter(other, False)[0], 'broken')

    def test_checkout_and_options(self):
        project = tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf8'))['project']
        self.assertEqual(project['requires-python'], '>={}.{}'.format(*doctor.MINIMUM))
        self.assertEqual(set(doctor.pins()), set(doctor.OPTIONAL))
        with patch('sys.version_info', (3, 11, 9)):
            self.assertEqual(doctor.python()[0], 'broken')
        for args in (['--strict'], ['--adapter', 'agent.py'], ['--output-dir', '.'], ['--check', '--import-adapter']):
            p = subprocess.run([sys.executable, '-B', '-m', 'recovery_bench', 'doctor', *args], cwd=ROOT,
                               text=True, capture_output=True, timeout=60)
            self.assertEqual((p.returncode, p.stdout), (2, ''))
