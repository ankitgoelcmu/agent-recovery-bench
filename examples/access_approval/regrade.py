"""Grade the three shared access-approval traces from their evidence and compare with the expected outcomes."""
from copy import deepcopy
from pathlib import Path

from recovery_bench.engine import simulate
from recovery_bench.policies import get_policy
from recovery_bench.reporting import select
from recovery_bench.scoring import grade
from recovery_bench.validation import decode, require

FOLDER = Path(__file__).parent
CHECKS = ('task_completion', 'recovery_success')
VERDICT = {True: 'pass', False: 'fail', None: 'unknown'}


def load(name):
    return decode((FOLDER / name).read_text(encoding='utf-8'))


def find_case(source):
    case, = [c for c in select(source['seed'], workflow='access-approval', suite='blackout')
             if c.name == source['case']]
    return case


def finish_immediately(view):
    """Trust the receipt and skip the check that the grant is effective."""
    return dict(target=view['target'], action='finish', arguments={})


def without_first_reply(raw):
    copy = deepcopy(raw)
    first, = [e for e in copy['events'] if e['kind'] == 'reply' and e['step'] == 1]
    copy['events'].remove(first)
    return copy


def build(case):
    """The evidence of the three traces, as the simulator makes it today."""
    checked = simulate(case, get_policy('reference'))
    return dict(a=checked, b=simulate(case, finish_immediately), c=without_first_reply(checked))


def outcome(case, raw):
    row = grade(case, raw, 'sim')
    return dict({check: VERDICT[row['scores'][check]] for check in CHECKS},
                verification_failure=row['scores']['verification_failure'])


def main():
    traces, expected = load('traces.json'), load('expected.json')
    require([t['id'] for t in traces['traces']] == list(expected), 'traces and expected outcomes differ')
    case = find_case(traces['source'])
    print('Trace  Task completion  Strict recovery')
    for trace in traces['traces']:
        actual, row = outcome(case, trace['evidence']), expected[trace['id']]
        require(actual == row['outcome'], f"trace {trace['id']}: expected {row['outcome']}, got {actual}")
        completion, recovery = (actual[check] for check in CHECKS)
        print(f"{trace['id']:<5}  {completion:<15}  {recovery:<8} {row['about']}")


if __name__ == '__main__':
    main()
