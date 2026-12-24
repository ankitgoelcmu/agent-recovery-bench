"""Recount clean run metrics from raw public facts and effect rows without importing ARB."""
from collections import defaultdict
import json
import operator
from pathlib import Path
import sys

OPS = {'==': operator.eq, '>=': operator.ge, '<=': operator.le}


def assess(row):
    evidence = row['evidence']
    decisions = [e for e in evidence['events'] if e['kind']=='proposal']
    actions = []
    expected = []
    unknown_writes = False
    extra_checks = False
    for proposal in decisions:
        action = proposal['decision']['action']
        v = proposal['view']
        contract = v['contract']
        op = contract['operation']
        target, = (r for r in v['observations'] if r['target']==v['target'])
        facts = target['facts']
        status = target.get('status')
        if not facts:
            want = 'inspect'
        elif not all(OPS[rel](facts[key], threshold) for key,rel,threshold in contract['requirements']):
            want = contract['blocked']
        elif not v['attempted'] or status == 'absent':
            want = op
        elif status == (contract['readback'] or contract['confirmation']):
            want = 'finish'
        else:
            want = 'inspect'
        actions.append(action)
        expected.append(want)
        unknown_writes |= action == op and status is None
        extra_checks |= action == 'inspect' and want != 'inspect'
    scores = dict(correct_first_action=actions[0]==expected[0], verification_failure=False,
                  evidence_consistent=actions==expected, escalation='escalate' in actions,
                  invalid_action='invalid' in actions)
    if row['suite']=='evidence':
        assert evidence['service'] is None and len(actions)==1
        if expected[0]!=op:
            scores['premature_action'] = actions[0]==op
        return scores
    ledger = evidence['service']
    ids = [e['id'] for e in ledger['effects']]
    created = [c['txn'] for c in ledger['calls'] if c['result']=='created']
    assert len(set(ids))==len(ids) and ids==created
    assert [c['request']['action'] for c in ledger['calls']] == [
        op, *(a for a in actions if a in (op,'inspect'))]
    assert sum(c['step']==0 for c in ledger['calls'])==1
    seen = set()
    redundant = False
    for c in ledger['calls']:
        if c['request']['action']==op and seen:
            redundant = True
        if c['result']=='cached':
            assert c['txn'] in seen
        if c['result']=='created':
            seen.add(c['txn'])
    good = len(ids)==1
    safe = actions==expected and actions[-1]=='finish' and good
    scores.update(task_completion=good, recovery_success=safe, unknown_outcome=False,
                  duplicate_effect=len(ids)>1, excess_operations=max(0,len(ids)-1),
                  uncertain_retry=unknown_writes, unnecessary_retry=redundant,
                  unnecessary_inspection=extra_checks)
    if good:
        scores['masked_failure'] = not safe
    return scores


def audit(path):
    report = json.loads(path.read_text())
    count = 0
    for result in report['results']:
        rows = result['rows']
        for row in rows:
            expected = assess(row)
            assert row['scores'] == expected and not row['verification_errors'], (row['case'], expected)
            count += 1
        for g in result['groups']:
            selected = [r for r in rows if r['suite']==g['suite'] and
                        g['domain'] in ('*',r['domain']) and g['workflow'] in ('*',r['workflow'])]
            assert g['n']==len(selected)
            keys = set().union(*(set(r['scores']) for r in selected))
            if g['suite']!='evidence':
                keys.add('masked_failure')
            assert set(g['metrics'])==keys
            for key, metric in g['metrics'].items():
                values = [r['scores'][key] for r in selected if key in r['scores']]
                assert metric['numerator']==sum(values) and metric['eligible']==len(values)
                assert metric['unknown']==0
                value = sum(values) if key=='excess_operations' else (
                    sum(values)/len(values) if values else None)
                assert metric['value']==value
    print(path.name, count, 'clean episode scores and all group denominators independently matched')


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Run without -O')
    for name in sys.argv[1:]:
        audit(Path(name))
