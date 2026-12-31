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


def missing_text(cases):
    return 'Missing required cases: ' + names(cases)


def annotation(kind, title, text):
    """One workflow command, escaped as in the Actions toolkit."""
    def escape(value):
        return value.replace('%', '%25').replace('\r', '%0D').replace('\n', '%0A')
    title = escape(title).replace(':', '%3A').replace(',', '%2C')
    return f'::{kind} title={title}::{escape(text)}'


def annotations(missing, failed, reasons, optional):
    """The missing evidence, one error for each verified required failure, and one notice for all optional ones."""
    # GitHub shows ten errors for a step and hides the rest. The last log line is one of them.
    shown = 7 if missing else 8
    notes = [annotation('error', 'ARB missing evidence', missing_text(missing))] if missing else []
    notes += [annotation('error', 'ARB failed case', f'{case}: {reasons[case]}') for case in failed[:shown]]
    if len(failed) > shown:
        # An invalid run writes no JUnit file.
        notes.append(annotation('error', 'ARB more failed cases',
                                f'More required cases that failed: {len(failed) - shown}.'
                                + ('' if missing else ' See the local JUnit XML.')))
    if optional:
        notes.append(annotation('notice', 'ARB advisory cases',
                                f'Optional cases that failed: {optional}. They do not change the verdict.'))
    return notes


def evaluate():
    plan = Path(os.environ['ARB_PLAN']).absolute()
    candidate = Path(os.environ['ARB_CANDIDATE']).absolute()
    baseline = os.environ.get('ARB_BASELINE')
    requirements = read(plan)
    # The plan selects the reader. AGENT, Lab and workflow plans name their schema.
    recovery = 'schema' in requirements
    if recovery and baseline:
        return 2, ['A baseline comparison needs rc3 simulator reports. Remove `baseline` for AGENT, Lab and workflows.'], []
    proc = subprocess.run(
        [*GATE, '--plan', plan, candidate], cwd=ROOT, capture_output=True, timeout=120)
    # An exit code alone says nothing about a failed case. Cross-check the exact
    # verdict and failing IDs against replay before displaying or exporting them.
    verdict = decode(proc.stdout)
    report = read(candidate)
    code, expected = check(requirements, report)
    same([proc.returncode, verdict], [code, expected], 'inconsistent gate result')
    missing = expected.get('missing', [])
    if code == 2 and not missing:
        return 2, [], []

    failed = expected['failed']
    if recovery:
        reasons = violations(report)
    else:
        reasons = {row['case']: failure_reason(row['scores']) for row in report['results'][0]['rows']}
    required = set(requirements['required_cases'])
    optional = sum(bool(reason) for case, reason in reasons.items() if case not in required)
    notes = annotations(missing, failed, reasons, optional)
    blockers = [f"- `{case}` · {reasons[case]}" for case in failed[:5]]
    if missing:
        # The run stays invalid. What it did verify still helps the reviewer.
        found = [f'Verified failures: {len(failed)}.', *blockers] if failed else []
        return 2, [missing_text(missing), *found], notes
    lines = [f"Required: {expected['required']}. Failed: {len(failed)}."]
    if failed:
        lines.extend(blockers)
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
    suite[:] = [test for test in suite if test.get('name') in required]
    suite.set('tests', str(len(suite)))
    suite.set('failures', str(len(failed)))
    with Path(os.environ['ARB_JUNIT']).open('xb') as out:
        tree.write(out, encoding='utf-8', xml_declaration=True)
    return code, lines, notes


def append(key, text):
    with Path(os.environ[key]).open('a', encoding='utf-8') as stream:
        stream.write(text + '\n')


def main():
    try:
        code, lines, notes = evaluate()
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError,
            OverflowError, RecursionError, subprocess.SubprocessError):
        # Exception text, tool output and file paths can all contain private data.
        code, lines, notes = 2, [], []
    title = ('pass', 'failed case', 'invalid run')[code]
    verdict = ('pass', 'fail', 'invalid')[code]
    if code == 2 and not lines:
        lines = ['Check the plan, evidence, comparison and output destination.']
    if code == 2 and not notes:
        notes = [annotation('error', 'ARB invalid run', lines[0])]
    try:
        append('GITHUB_STEP_SUMMARY', '\n\n'.join([f'### ARB · {title}', *lines]))
        append('GITHUB_OUTPUT', f'exit-code={code}\nverdict={verdict}')
    except (KeyError, OSError, ValueError):
        print('::error::ARB invalid run. Cannot write the job summary or outputs.')
        return 2
    for note in notes:
        print(note)
    print(('::error::' if code else '') + f'ARB {title}')
    return code


if __name__ == '__main__':
    raise SystemExit(main())
