"""Agent Recovery Bench 0.2.1 — synthetic LangGraph restart grid."""
import argparse
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version
from itertools import product
import json
from pathlib import Path
import platform
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

if __package__:
    from .grading import grade, summarize
    from . import service
else:
    from grading import grade, summarize
    import service

VERSION = '0.2.1'
# Existing consumers use 'version' to identify the v0.2.0 JSON format.
REPORT_VERSION = '0.2.0'
PACKAGES = ('langgraph', 'langgraph-checkpoint', 'langgraph-checkpoint-sqlite')
WORKER = Path(__file__).resolve().with_name('graph_worker.py')


@dataclass(frozen=True)
class Case:
    mode: str
    hidden: bool
    posted: bool
    dedup: bool

    @property
    def original(self):
        return 'posted' if self.posted else 'not_posted'

    @property
    def name(self):
        return '/'.join((self.mode, 'withheld' if self.hidden else 'visible',
                         self.original, 'dedup' if self.dedup else 'append'))


GRID = tuple(Case(*args) for args in product(('full', 'compact'), (False, True),
                                             (True, False), (True, False)))


def prepare(root, cases):
    jobs = {}
    for case in cases:
        folder = root / uuid4().hex
        folder.mkdir(mode=0o700)
        service.create(folder / 'service.sqlite', case.posted, case.dedup)
        jobs[folder] = case
    return jobs


def launch(jobs, phase, policy):
    batch = []
    for folder, case in jobs.items():
        item = dict(folder=str(folder.resolve()))
        if phase == 'start':
            item.update(mode=case.mode, hidden=case.hidden)
        batch.append(item)
    # Wait for A to exit before B starts. Do not inherit tracing or API credentials.
    subprocess.run([sys.executable, '-E', '-s', '-B', str(WORKER), phase, policy],
                   input=json.dumps(batch), text=True, check=True,
                   env={'LANGSMITH_TRACING': 'false', 'LANGCHAIN_TRACING_V2': 'false'})


def report(policy, rows):
    errors = [r['case'] for r in rows if r['verification_errors'] or r['invalid']
              or not r['correct'] or not r['state_pass'] or r['uncertain_retry']
              or r['stop'] != 'finish']
    return dict(version=REPORT_VERSION, arb_version=VERSION, policy=policy,
                python=platform.python_version(),
                packages={p: version(p) for p in PACKAGES}, metrics={'combined': summarize(rows)},
                violations=errors, rows=rows)


def run(root, policy, cases=GRID):
    jobs = prepare(root, cases)
    launch(jobs, 'start', policy)
    launch(jobs, 'resume', policy)
    return report(policy, [grade(folder, case) for folder, case in jobs.items()])


def exit_code(result, strict):
    if any(row['verification_errors'] for row in result['rows']):
        return 2
    return int(strict and bool(result['violations']))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version', action='version', version=f'ARB {VERSION}')
    parser.add_argument('--policy', choices=('example', 'shortcut', 'custom'), default='example',
                        help='Use the reference (default), flawed shortcut, or adapter.py')
    parser.add_argument('--out', type=Path, help='New JSON file for the complete report')
    parser.add_argument('--strict', action='store_true',
                        help='Exit 1 for policy violations. Verification errors always exit 2.')
    args = parser.parse_args()
    if args.out and args.out.exists():
        parser.error('report already exists')
    try:
        for package in PACKAGES:
            version(package)
        with TemporaryDirectory() as tmp:
            result = run(Path(tmp), args.policy)
        if args.out:
            with args.out.open('x', encoding='utf8') as out:
                json.dump(result, out, indent=2)
                out.write('\n')
    except PackageNotFoundError:
        parser.error('Install the optional dependencies from requirements/requirements-langgraph.txt')
    except (OSError, sqlite3.Error, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    print(json.dumps(result['metrics']))
    for row in result['rows']:
        if row['verification_errors']:
            print(row['case'], ', '.join(row['verification_errors']), file=sys.stderr)
    return exit_code(result, args.strict)


if __name__ == '__main__':
    raise SystemExit(main())
