"""Run the release gate offline. Only verified case names and fixed text reach CI."""
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    # The consumer's working directory and site packages are outside the action.
    sys.path.insert(0, str(ROOT))

from examples.junit_report import failure_reason, junit_report, recovery_junit, violations
from examples.policy_diff import policy_diff
from examples.release_gate import check
from recovery_bench.reporting import read
from recovery_bench.validation import decode, same


GATE = (sys.executable, '-E', '-S', '-B', '-m', 'examples.release_gate')


def names(cases):
    """Bound the step summary. JUnit retains every required case."""
    first = ', '.join(f'`{case}`' for case in cases[:5])
    return first + (f' and {len(cases) - 5} more' if len(cases) > 5 else '')


def evaluate():
    plan = Path(os.environ['ARB_PLAN']).absolute()
    candidate = Path(os.environ['ARB_CANDIDATE']).absolute()
    baseline = os.environ.get('ARB_BASELINE')
    requirements = read(plan)
    # The plan selects the reader. AGENT and Lab plans name their schema.
    recovery = 'schema' in requirements
    if recovery and baseline:
        return 2, ['A baseline comparison needs rc3 simulator reports. Remove `baseline` for AGENT and Lab.']
    proc = subprocess.run(
        [*GATE, '--plan', plan, candidate], cwd=ROOT, capture_output=True, timeout=120)
    # An exit code alone says nothing about a failed case. Cross-check the exact
    # verdict and failing IDs against replay before displaying or exporting them.
    verdict = decode(proc.stdout)
    report = read(candidate)
    code, expected = check(requirements, report)
    same([proc.returncode, verdict], [code, expected], 'inconsistent gate result')
    if code == 2:
        missing = expected.get('missing', [])
        return 2, ['Missing required cases: ' + names(missing)] if missing else []

    failed = expected['failed']
    lines = [f"Required: {expected['required']}. Failed: {len(failed)}."]
    if failed:
        if recovery:
            reasons = violations(report)
        else:
            reasons = {row['case']: failure_reason(row['scores']) for row in report['results'][0]['rows']}
        lines.extend(f"- `{case}` · {reasons[case]}" for case in failed[:5])
        if len(failed) > 5:
            lines.append('See the remaining failures in local JUnit XML.')
    else:
        lines.append('Passed: ' + names(requirements['required_cases']))
    if baseline:
        suites = policy_diff(read(baseline), report)['suites']
        regressions = [case for suite in suites.values() for case in suite['regressions']]
        lines.append(f'New failures across the full selection: {len(regressions)}.')
        if regressions:
            lines.append(names(regressions))

    # Keep optional failures advisory in both the summary and the test runner.
    tree = recovery_junit(requirements, report) if recovery else junit_report(report)
    suite = tree.getroot()
    required = set(requirements['required_cases'])
    suite[:] = [test for test in suite if test.get('name') in required]
    suite.set('tests', str(len(suite)))
    suite.set('failures', str(len(failed)))
    with Path(os.environ['ARB_JUNIT']).open('xb') as out:
        tree.write(out, encoding='utf-8', xml_declaration=True)
    return code, lines


def append(key, text):
    with Path(os.environ[key]).open('a', encoding='utf-8') as stream:
        stream.write(text + '\n')


def main():
    try:
        code, lines = evaluate()
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError,
            OverflowError, RecursionError, subprocess.SubprocessError):
        # Exception text, tool output and file paths can all contain private data.
        code, lines = 2, []
    title = ('pass', 'failed case', 'invalid run')[code]
    verdict = ('pass', 'fail', 'invalid')[code]
    if code == 2 and not lines:
        lines = ['Check the plan, evidence, comparison and output destination.']
    try:
        append('GITHUB_STEP_SUMMARY', '\n\n'.join([f'### ARB · {title}', *lines]))
        append('GITHUB_OUTPUT', f'exit-code={code}\nverdict={verdict}')
    except (KeyError, OSError, ValueError):
        print('::error::ARB invalid run. Cannot write the job summary or outputs.')
        return 2
    print(('::error::' if code else '') + f'ARB {title}')
    return code


if __name__ == '__main__':
    raise SystemExit(main())
