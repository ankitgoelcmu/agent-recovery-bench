"""Check the agent of this build with a separate ARB checkout. Only exit 0 allows a release.

Exit 1 is a verified failure of a required case, 2 an invalid or incomplete run.
"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

APP = Path(__file__).resolve().parent
ADAPTER = APP / 'refund_worker.py'
PLAN = APP / 'release_plan.json'
# GitHub sets these for every job. A re-run keeps the commit and run ID and gets a new attempt.
IDENTITY = dict(GITHUB_SHA='[0-9a-f]{40}|[0-9a-f]{64}', GITHUB_RUN_ID='[1-9][0-9]*',
                GITHUB_RUN_ATTEMPT='[1-9][0-9]*')
EXIT = {'pass': 0, 'fail': 1}
SOURCE = [Path(package) / name for package in ('recovery_bench', 'arb_recovery_lab')
          for name in ('__init__.py', '__main__.py')]


class Invalid(Exception):
    """There is no verified verdict for this build."""


def expected_build():
    """Name this attempt from the job's own variables, never from a report."""
    values = [os.environ.get(name, '') for name in IDENTITY]
    for value, (name, form) in zip(values, IDENTITY.items(), strict=True):
        if not re.fullmatch(form, value):
            raise Invalid(f'{name} is missing or malformed')
    return '-'.join(values)


def unique(pairs):
    """A key that occurs twice would lose its first value when the plan is written again."""
    found = dict(pairs)
    if len(found) != len(pairs):
        raise Invalid('release_plan.json has a duplicate key')
    return found


def release_plan(build):
    plan = json.loads(PLAN.read_text(encoding='utf8'), object_pairs_hook=unique)
    if not isinstance(plan, dict):
        raise Invalid('release_plan.json is not a JSON object')
    return dict(plan, build_id=build)


def source(checkout):
    """The folder of the ARB checkout. Without its packages, Python would run another copy."""
    checkout = checkout.resolve()
    for name in SOURCE:
        if not (checkout / name).is_file():
            raise Invalid(f'--arb has no {name.as_posix()}')
    return checkout


def arb(checkout, *args, **options):
    # First on the path, so that no copy on PYTHONPATH and no installed one comes before it.
    path = os.pathsep.join(filter(None, [str(checkout), os.environ.get('PYTHONPATH')]))
    return subprocess.run([sys.executable, '-B', '-m', 'recovery_bench', *map(str, args)],
                          cwd=checkout, env=dict(os.environ, PYTHONPATH=path), **options)


def generate(checkout, build, report):
    return arb(checkout, 'agent', '--adapter', ADAPTER, '--build-id', build, '--out', report).returncode


def verify(checkout, plan, report):
    """Replay the evidence with the gate. Its exit code and its JSON have to agree."""
    gate = arb(checkout, 'gate', '--plan', plan, report, stdout=subprocess.PIPE, text=True)
    print(gate.stdout, end='')
    if EXIT.get(json.loads(gate.stdout)['verdict']) != gate.returncode:
        raise Invalid('the gate did not verify the report')
    return gate.returncode


def check(checkout):
    # The expectation is fixed before the agent runs. The plan is written after it.
    plan = release_plan(expected_build())
    with TemporaryDirectory() as directory:
        expected, report = Path(directory) / 'plan.json', Path(directory) / 'report.json'
        code = generate(checkout, plan['build_id'], report)
        if code not in EXIT.values():
            raise Invalid(f'the agent run stopped with exit {code}')
        if not report.is_file():
            raise Invalid('the agent run left no report')
        expected.write_text(json.dumps(plan), encoding='utf8')
        verdict = verify(checkout, expected, report)
        # The gate has just recomputed this verdict. A runner that broke later exits otherwise.
        if EXIT[json.loads(report.read_text(encoding='utf8'))['verdict']] != code:
            raise Invalid(f'the agent run exited {code} against its own report')
        return verdict


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--arb', type=Path, required=True, help='ARB checkout at a reviewed commit')
    checkout = parser.parse_args().arb
    try:
        return check(source(checkout))
    except (Invalid, OSError, ValueError, TypeError, KeyError, RecursionError) as exc:
        reason = exc if isinstance(exc, Invalid) else type(exc).__name__
        print(f'Invalid run: {reason}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
