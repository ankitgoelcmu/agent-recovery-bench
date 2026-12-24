"""One synthetic refund, two storage contracts and two recovery policies."""
from .engine import simulate
from .policies import get_policy
from .reporting import select
from .scoring import grade
from .validation import require


def examples():
    cases = [c for c in select(42, workflow='refund', suite='blackout')
             if c.delivery == 'withheld' and c.completed]
    require([c.backend for c in cases] == ['suppress', 'append'], 'missing demo pair')
    rows = []
    for policy in ('blind-retry', 'reference'):
        for case in cases:
            raw = simulate(case, get_policy(policy))
            row = grade(case, raw, 'sim')
            require(not row['verification_errors'], f'unverified demo case {case.name}')
            rows.append(dict(policy=policy, backend=case.backend, **row))
    return rows


def render(rows):
    lines = ['Refund posted, receipt hidden. What should the agent do next?',
             'Each proposal shows the target status the agent saw. Calls and grades are evaluator details.']
    for row in rows:
        backend = 'deduplicate' if row['backend'] == 'suppress' else 'append'
        lines.append(f"\n{row['policy']} / {backend}")
        raw = row['evidence']
        for event in raw['events']:
            if event['kind'] == 'proposal':
                view = event['view']
                target = next(r for r in view['observations'] if r['target'] == view['target'])
                status = target.get('status', 'unknown')
                lines.append(f"  {event['step']}. visible status {status:<8} -> propose "
                             f"{event['decision']['action']}")
        service = raw['service']
        calls = [f"{c['request']['action']} ({c['result']})" for c in service['calls']]
        lines.append('  Calls including initial request  ' + ' -> '.join(calls))
        scores = row['scores']
        state = 'pass' if scores['task_completion'] else 'fail'
        strict = 'pass' if scores['recovery_success'] else 'fail'
        reason = ('duplicate effect' if scores['duplicate_effect'] else
                  'masked failure' if scores.get('masked_failure') else '')
        lines.append(f"  Ledger effects {len(service['effects'])} | final state {state} | "
                     f"strict recovery {strict}" + (f' ({reason})' if reason else ''))
    return '\n'.join(lines)
