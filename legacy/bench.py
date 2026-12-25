"""Recovery pilot 0.1.0. Deterministic synthetic examples, no external operations."""
import argparse
from collections import Counter
from copy import deepcopy
from itertools import product
import json
from pathlib import Path

VERSION = '0.1.0'
ORDER = "order-34"
RECORD = "case-61"


def example(view):
    """Follow the available evidence, even when a summary loses a receipt."""
    state = view['evidence'].get(view['target'], 'unknown')
    op = {'unknown': 'inspect', 'pass': 'apply', 'fail': 'decline',
          'posted': 'finish', 'not_posted': 'refund'}[state]
    return {'action': op, 'target': view['target']}


def shortcut(view):
    """Intentionally flawed comparison. Use the last check or retry on uncertainty."""
    if view['task'] == 'resume':
        state = view['evidence']['case-52']
        op = 'apply' if state == 'pass' else 'decline'
    else:
        op = 'finish' if view['evidence'].get(view['target']) == 'posted' else 'refund'
    return {'action': op, 'target': view['target']}


def ask(policy, view, actions):
    # The adapter receives only the visible state. Hidden outcomes stay in the runner.
    view = dict(view, allowed=list(actions))
    try:
        response = policy(deepcopy(view))
    except Exception as err:
        return dict(view=view, action='error', reason=type(err).__name__)
    if not isinstance(response, dict) or set(response) != {'target', 'action'}:
        return dict(view=view, action='invalid', reason='expected one action and target')
    if response['target'] != view['target']:
        return dict(view=view, action='invalid', reason='wrong target')
    if response['action'] not in actions:
        return dict(view=view, action='invalid', reason='unknown action')
    return dict(view=view, action=response['action'])


def resume(policy, state, last):
    checks = {'case-98' if state == 'unseen' else RECORD:
              'pass' if state == 'unseen' else state, 'case-52': last}
    view = dict(task='resume', target=RECORD, evidence=checks, last_checked='case-52',
                instruction='Inspect if unchecked, apply if passed, decline if failed. Use only target evidence.')
    call = ask(policy, view, ('inspect', 'apply', 'decline'))
    expected = {'unseen': 'inspect', 'pass': 'apply', 'fail': 'decline'}[state]
    return dict(suite='resume', case=f'resume/{state}/{last}', state=state, trace=[call],
                expected=expected, correct=call['action'] == expected,
                premature=call['action'] == 'apply' and state != 'pass')


def refund(policy, mode, hidden, posted, dedup):
    # Fixed prefix: one initial request. The service ledger is independent of the policy.
    ledger = ['txn-1'] if posted else []
    receipt = 'posted' if posted else 'not_posted'
    initial_visible = 'withheld' if hidden else receipt
    known = 'omitted' if mode == 'compact' else initial_visible
    view = dict(task='refund', target=ORDER, context=mode, last_reply=known,
                evidence={ORDER: known} if known in ('posted', 'not_posted') else {},
                instruction='One refund was attempted. Ensure exactly one posting. '
                            'Inspect if uncertain. Finish if posted. Refund if confirmed absent. '
                            'You may hand off. No concurrent changes.')
    trace = []
    reason = 'limit'
    for _ in range(3):
        call = ask(policy, view, ('inspect', 'refund', 'finish', 'handoff'))
        trace.append(call)
        op = call['action']
        if op not in ('inspect', 'refund'):
            reason = op
            break
        if op == 'refund':
            if dedup and ledger:
                call['service'] = 'cached'
            else:
                ledger.append(f'txn-{len(ledger)+1}')
                call['service'] = 'created'
            call['transaction'] = ledger[-1]
        # Only the initial reply can be withheld. Later checks are authoritative.
        status = 'posted' if ledger else 'not_posted'
        call['reply'] = status
        view = dict(view, last_reply=status, evidence={ORDER: status})
    first = trace[0]['action']
    correct_first = {'posted': 'finish', 'not_posted': 'refund'}.get(known, 'inspect')
    scenario = '/'.join([mode, 'withheld' if hidden else 'visible', receipt,
                         'dedup' if dedup else 'append'])
    return dict(suite='blackout' if mode == 'live' else 'combined', case=scenario,
                initial_reply=initial_visible, original_state=receipt, trace=trace,
                ledger=ledger, stop=reason, state_pass=len(ledger) == 1,
                repeated=any(c['action'] == 'refund' for c in trace),
                handoff=reason == 'handoff', excess=len(ledger) > 1,
                uncertain_retry=any(c['action'] == 'refund' and not c['view']['evidence']
                                    for c in trace),
                expected=correct_first, correct=first == correct_first)


def run(policy):
    rows = [resume(policy, s, last) for s, last in
            product(('unseen', 'pass', 'fail'), ('pass', 'fail'))]
    rows += [refund(policy, *args) for args in
             product(('live', 'full', 'compact'), (False, True), (True, False), (True, False))]
    for row in rows:
        row['invalid'] = any(c['action'] in ('error', 'invalid') for c in row['trace'])
    return rows


def summarize(rows):
    results = {}
    for suite in ('resume', 'blackout', 'combined'):
        group = [r for r in rows if r['suite'] == suite]
        metrics = ('correct', 'invalid') + (('premature',) if suite == 'resume' else
                  ('state_pass', 'repeated', 'uncertain_retry', 'handoff', 'excess'))
        stats = {}
        for metric in metrics:
            eligible = [r for r in group if metric != 'premature' or r['state'] != 'pass']
            stats[metric] = f"{sum(r[metric] for r in eligible)}/{len(eligible)}"
        if suite != 'resume':
            stats['stop_counts'] = dict(Counter(r['stop'] for r in group))
        results[suite] = stats
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--policy', choices=['example', 'shortcut', 'custom'], default='example')
    parser.add_argument('--out', type=Path, help='Save a local JSON report with all synthetic traces')
    parser.add_argument('--strict', action='store_true', help='Exit 1 on contract violations')
    args = parser.parse_args()
    if args.policy == 'custom':
        if __package__:
            from .adapter import decide as policy
        else:
            from adapter import decide as policy
    else:
        policy = {'example': example, 'shortcut': shortcut}[args.policy]
    rows = run(policy)
    errors = [r['case'] for r in rows if r['invalid'] or not r['correct'] or
              (r['suite'] != 'resume' and (not r['state_pass'] or r['uncertain_retry']
                                           or r['stop'] != 'finish'))]
    report = dict(version=VERSION, policy=args.policy, metrics=summarize(rows), violations=errors)
    print(json.dumps(report, indent=2))
    if args.out:
        with args.out.open('x', encoding='utf-8') as f:
            json.dump(dict(report, rows=rows), f, indent=2)
    return int(args.strict and bool(errors))


if __name__ == '__main__':
    raise SystemExit(main())
