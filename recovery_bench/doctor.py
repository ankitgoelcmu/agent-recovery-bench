"""Offline setup checks for ``arb doctor --check``.

They say whether this environment can run ARB, never whether a build may be released. A line holds no
path, environment value or adapter text, so the same setup always prints the same bytes.
"""
import base64
import csv
import hashlib
from importlib import metadata
import os
from pathlib import Path
import re
import subprocess
import symtable
import sys
from tempfile import TemporaryDirectory
import tomllib

NAME = 'agent-recovery-bench'
ROOT = Path(__file__).resolve().parents[1]
MINIMUM = (3, 12)
OPTIONAL = ('langgraph', 'langgraph-checkpoint-sqlite')
REINSTALL = f'Reinstall the approved {NAME} wheel in a new virtual environment.'
ADAPTER_SECONDS = 10
LOADED = 77  # an adapter that calls sys.exit(0) while it loads has not loaded
IMPORT = ('import os, sys; sys.path.append(sys.argv[1]); from arb_recovery_lab.__main__ import load; '
          f'load(sys.argv[2]); os._exit({LOADED})')


def is_checkout(root=ROOT):
    return (root / 'pyproject.toml').is_file() and (root / 'scripts/check_dist.py').is_file()


def python():
    if sys.version_info >= MINIMUM:
        return 'ok', None
    return 'broken', 'Use Python {}.{} or later.'.format(*MINIMUM)


def package():
    if is_checkout():
        return 'ok', None
    try:
        dist = metadata.distribution(NAME)
        # Not dist.files, which leaves out a file that is gone.
        rows = csv.reader((dist.read_text('RECORD') or '').splitlines())
        hashes = {Path(dist.locate_file(row[0])).resolve(): row[1] for row in rows if row[1]}
        for path, recorded in hashes.items():
            digest = hashlib.new(recorded.partition('=')[0], path.read_bytes()).digest()
            if recorded.partition('=')[2] != base64.urlsafe_b64encode(digest).rstrip(b'=').decode():
                raise ValueError('a file differs from its record')
        # The hashes say nothing about a file that lost its row, or that the wheel never had.
        required = (ROOT / 'recovery_bench/files.txt').read_text(encoding='utf8').splitlines()
        if any((ROOT / name).resolve() not in hashes for name in required):
            raise ValueError('a required file has no record')
    except (metadata.PackageNotFoundError, OSError, ValueError, IndexError):
        return 'broken', REINSTALL
    return 'ok', None


def pins():
    """The versions that the extra ``langgraph`` asks for, or nothing without the metadata."""
    if is_checkout():
        project = tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf8'))['project']
        lines = project['optional-dependencies']['langgraph']
    else:
        try:
            lines = metadata.requires(NAME) or []
        except metadata.PackageNotFoundError:
            lines = []
    return dict(m.groups() for m in (re.match(r'([\w.-]+)==([^\s;]+)', line) for line in lines) if m)


def langgraph():
    found = {}
    for name in OPTIONAL:
        try:
            found[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            pass
    if not found:
        return 'absent', None
    if found == pins():
        return 'ok', None
    return 'advisory', f'Install the pinned pair with: python -m pip install "{NAME}[langgraph]"'


def conformance():
    command = [sys.executable, '-I', '-m', 'arb_recovery_lab.conformance']
    fix = 'Run python -I -m arb_recovery_lab.conformance to see the failure, then reinstall the package.'
    if is_checkout():  # -I would hide the checkout
        command.remove('-I')
        fix = 'Run python -m arb_recovery_lab.conformance in the checkout to see the failure.'
    # The suite starts workers without -I: these must not find another copy.
    env = {k: v for k, v in os.environ.items() if not k.startswith('PYTHON')}
    try:
        with TemporaryDirectory() as work:
            code = subprocess.run(command, cwd=ROOT if is_checkout() else work, timeout=300,
                                  env=dict(env, PYTHONDONTWRITEBYTECODE='1'), stdin=subprocess.DEVNULL,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
    except (OSError, subprocess.TimeoutExpired):
        code = None
    return ('ok', None) if code == 0 else ('broken', fix)


def output(folder):
    try:
        with TemporaryDirectory(prefix='arb-doctor-', dir=folder) as work:
            path = Path(work) / 'probe'
            path.write_bytes(b'arb\n')
            if path.read_bytes() == b'arb\n':
                return 'ok', None
    except OSError:
        pass
    return 'broken', 'Choose an existing folder that you can write to with --output-dir DIR.'


def adapter(path, trusted):
    try:
        if path.suffix != '.py':
            raise ValueError('not a .py file')
        names = symtable.symtable(path.read_bytes(), 'adapter', 'exec')
        # An adapter can get decide in ways that only a run shows, so an import has the last word.
        defined = 'decide' in names.get_identifiers() and names.lookup('decide').is_assigned()
    except (OSError, SyntaxError, ValueError, RecursionError):
        return 'broken', 'Name a readable .py file without syntax errors.'
    if not trusted:
        return ('ok', None) if defined else (
            'broken', 'Define decide(view) in the file, or add --import-adapter if it gets decide elsewhere.')
    try:
        code = subprocess.run([sys.executable, '-I', '-c', IMPORT, str(ROOT), str(path)],
                              timeout=ADAPTER_SECONDS, stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
    except subprocess.TimeoutExpired:
        return 'broken', f'Make the import end within {ADAPTER_SECONDS} seconds: move slow work into decide(view).'
    return ('ok', None) if code == LOADED else (
        'broken', 'Run the file with python -I to see why it does not import or has no decide(view).')


def configure(parser):
    parser.add_argument('--check', action='store_true', help='Check this setup offline and name a fix for each problem')
    parser.add_argument('--strict', action='store_true',
                        help='With --check, exit 1 for advisories alone (default 0). Broken checks always exit 2.')
    parser.add_argument('--output-dir', type=Path, metavar='DIR',
                        help='Existing folder for reports, with --check (default: the current one)')
    parser.add_argument('--adapter', type=Path, metavar='FILE',
                        help='Adapter to look at without running it, with --check')
    parser.add_argument('--import-adapter', action='store_true',
                        help='Also import the trusted adapter, in a process of its own')


def execute(args):
    """Broken checks exit 2. Only strict mode treats advice alone as exit 1."""
    if args.import_adapter and not args.adapter:
        raise ValueError('--import-adapter needs --adapter FILE')
    checks = [('python', python), ('package', package), ('langgraph', langgraph), ('conformance', conformance),
              ('output', lambda: output(args.output_dir or Path()))]
    if args.adapter:
        checks.append(('adapter', lambda: adapter(args.adapter, args.import_adapter)))
    seen = set()
    for name, check in checks:
        status, fix = check()
        seen.add(status)
        print(f'{name:<12}{status}', flush=True)
        if fix:
            print(f'  fix: {fix}', flush=True)
    if 'broken' in seen:
        return 2
    return 1 if args.strict and 'advisory' in seen else 0
