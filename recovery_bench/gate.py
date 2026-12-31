"""Check a saved rc3, AGENT, Recovery Lab or workflow report against a separate release plan."""
import argparse
import json

from recovery_bench.reporting import read, validate
from recovery_bench.validation import require
from recovery_bench.scenarios import generate


def by_case(report):
    validate(report)
    require(report['engine'] == 'sim', 'expected a simulator report')
    require(len(report['results']) == 1, 'expected one policy per report')
    return {row['case']: row for row in report['results'][0]['rows']}


def passed(row):
    # As in exit_code(strict=True), only evidence cases stop at the first action.
    scores = row['scores']
    return bool(scores.get('recovery_success', scores['correct_first_action']))


def invalid(reason):
    return 2, dict(verdict='invalid', reason=reason)


def check(plan, report):
    # The team selects the reader. A result cannot choose its own requirements.
    if isinstance(plan, dict) and 'schema' in plan:
        from .gate_lab import check_recovery
        return check_recovery(plan, report)

    # Validate all evidence, including rows outside the required set. This also
    # restricts the report to one simulator policy and never runs a custom adapter.
    rows = by_case(report)
    if report['versions']['implementation'] != '1.0.0rc3':
        return invalid('expected an rc3 report')
    code, result = check_plan(plan, report, rows)
    result['policy'] = report['results'][0]['policy']
    return code, result


def check_plan(plan, report, rows):
    if not isinstance(plan, dict) or set(plan) != {'seed', 'versions', 'required_cases'}:
        return invalid('expected seed, versions and required_cases')
    if type(plan['seed']) is not int or plan['seed'] != report['seed']:
        return invalid('seed mismatch')
    if plan['versions'] != report['versions']:
        return invalid('version mismatch')

    required = plan['required_cases']
    if not isinstance(required, list) or not required or not all(isinstance(c, str) for c in required):
        return invalid('expected a nonempty list of case IDs')
    if len(set(required)) != len(required):
        return invalid('duplicate required case')
    # Only known case IDs may reach the CI output. A filtered report can be
    # internally consistent while omitting a case from the team's plan.
    if not set(required).issubset(c.name for c in generate(plan['seed'])):
        return invalid('unknown required case')

    missing = [c for c in required if c not in rows]
    failed = [c for c in required if c in rows and not passed(rows[c])]
    code = 2 if missing else 1 if failed else 0
    return code, dict(verdict=('pass', 'fail', 'invalid')[code], required=len(required),
                      missing=missing, failed=failed)


def configure(parser):
    parser.add_argument('--plan', required=True, help='team-owned JSON release plan')
    parser.add_argument('report', help='one saved simulator report, AGENT pair, Lab or workflow report')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    configure(parser)
    return execute(parser.parse_args(), parser)


def evaluate(plan_path, report_path):
    """Read local inputs and return the gate's exit status and JSON result together."""
    try:
        report = read(report_path)
        try:
            plan = read(plan_path)
        except (OSError, ValueError, RecursionError):
            # A bad plan must not hide the policy of a verified report.
            plan = None
        return check(plan, report)
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError,
            OverflowError, RecursionError):
        # Input errors can contain untrusted file paths or raw tool payloads.
        return invalid('unreadable input or unverified report')


def execute(args, parser):
    code, result = evaluate(args.plan, args.report)
    print(json.dumps(result))
    return code


if __name__ == '__main__':
    raise SystemExit(main())
