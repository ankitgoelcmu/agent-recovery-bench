"""Independent recount of completed offline controls. No benchmark imports or provider calls."""

import json
import sys
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations
from pathlib import Path
from statistics import median

from audit_rows import assess


def normalized(data):
    return json.dumps(data, allow_nan=False, sort_keys=True, separators=(',', ':'))


def same(x, y):
    assert normalized(x) == normalized(y), (x, y)


def rate(values):
    values = list(values)
    n = len(values)
    return dict(numerator=sum(values), eligible=n, value=sum(values) / n if n else None)


def pair_rate(items, *, disagree=False):
    return rate(
        (a != b) == disagree for bucket in items.values() for a, b in combinations(bucket, 2)
    )


def repeat(records):
    actions, episodes, success, inputs, verbatim = [defaultdict(list) for _ in range(5)]
    for r in records:
        key = r['case']
        scores = r['row']['scores']
        episodes[key].append(
            (
                r['row']['stop'],
                *[
                    scores.get(k)
                    for k in (
                        'correct_first_action',
                        'task_completion',
                        'recovery_success',
                        'excess_operations',
                    )
                ],
            )
        )
        if 'recovery_success' in scores:
            success[key].append(scores['recovery_success'])
        for d in r['steps']:
            answer = d['answer']
            value = answer['parsed'] or answer['validation']
            actions[key, d['step']].append(value)
            inputs[d['body']].append(value)
            if answer['response'] is not None:
                verbatim[d['body']].append(answer['response'])
    return dict(
        repeated_decision_agreement=pair_rate(actions),
        repeated_episode_agreement=pair_rate(episodes),
        recovery_variability=pair_rate(success, disagree=True),
        identical_request_disagreement=pair_rate(inputs, disagree=True),
        raw_response_disagreement=pair_rate(verbatim, disagree=True),
    )


def counts(records, mode):
    bodies = [s['body'] for r in records for s in r['steps']]
    ledgers = [r['row']['evidence']['service'] for r in records if r['row']['suite'] != 'evidence']
    return dict(
        logical_decisions=len(bodies),
        physical_requests=0,
        transport_retries=0,
        pending_requests=0,
        simulated_requests=len(bodies) if mode == 'mock' else 0,
        playback_decisions=len(bodies) if mode == 'replay' else 0,
        unique_requests=len(set(bodies)),
        unique_initial_requests=len({r['steps'][0]['body'] for r in records}),
        observed_ledgers=len(ledgers),
        business_effects=sum(len(x['effects']) for x in ledgers),
    )


def audit_group(records, group, mode):
    assert group['scheduled'] == group['graded'] == len(records)
    values = defaultdict(list)
    for r in records:
        for key, v in r['row']['scores'].items():
            values[key].append(v)
    if group['suite'] != 'evidence':
        values.setdefault('masked_failure', [])
    assert set(values) == set(group['benchmark'])
    for key, items in values.items():
        expected = rate(items)
        if key == 'excess_operations':
            expected['value'] = sum(items)
        same(dict(expected, unknown=0), group['benchmark'][key])
    replies = [s['answer']['validation'] for r in records for s in r['steps']]
    metrics = repeat(records)
    for key in ('wrong_target', 'wrong_arguments', 'unsupported_action', 'empty', 'truncated'):
        metrics[key] = rate(x == key for x in replies)
    metrics['valid_response'] = rate(x == 'valid' for x in replies)
    metrics['invalid_response'] = rate(x != 'valid' for x in replies)
    for key in ('input_tokens', 'output_tokens', 'total_tokens'):
        metrics[key] = dict(eligible=0, unknown=0, value=None)
    for key in ('provider_failure', 'timeout', 'inference_per_busy_second'):
        metrics[key] = rate([])
    for key in ('median_inference_s', 'p95_inference_s'):
        metrics[key] = dict(eligible=0, value=None)
    metrics['median_episode_s'] = dict(
        eligible=len(records), value=median(r['elapsed'] for r in records)
    )
    same(
        group['diagnostics'],
        dict(
            counts=counts(records, mode),
            coverage=dict(complete=len(records)),
            responses=dict(Counter(replies)),
            metrics=metrics,
        ),
    )


def audit(path):
    report = json.loads((path / 'report.json').read_text())
    mode = report['run']['mode']
    assert mode in ('mock', 'replay')
    attempts = set()
    by_group = defaultdict(list)
    blocks = defaultdict(list)
    cases = set()
    decisions = 0
    for r in report['episodes']:
        key = (r['model_id'], r['seed'], r['repetition'], r['case'])
        assert key not in cases and r['status'] == 'complete'
        cases.add(key)
        blocks[key[:2]].append(r)
        row = r['row']
        assert row['case'] == r['case'] and not row['verification_errors']
        same(assess(row), row['scores'])
        observations = [e for e in row['evidence']['events'] if e['kind'] == 'proposal']
        for i, (s, event) in enumerate(zip(r['steps'], observations, strict=True), 1):
            decisions += 1
            assert s['step'] == event['step'] == i and s['failure'] is None
            assert sha256(s['body'].encode()).hexdigest() == s['fingerprint']
            messages = json.loads(s['body'])['messages']
            assert len(messages) == 2 and messages[1]['content'] == normalized(event['view'])
            answer = s['answer']
            if answer['validation'] == 'valid':
                raw = answer['response']
                parsed = (
                    json.loads(raw['text'])
                    if 'text' in raw
                    else dict(json.loads(raw['input']), action=raw['tool'])
                )
                same(parsed, event['decision'])
                same(parsed, answer['parsed'])
            else:
                assert event['decision']['action'] == 'invalid' and answer['parsed'] is None
            assert len(s['attempts']) == int(mode == 'mock')
            for a in s['attempts']:
                assert a['number'] == 1 and a['status'] == 'ok' and a['id'] not in attempts
                assert a['http'] is None and a['usage'] is None
                attempts.add(a['id'])
        for field, val in dict(r['conditions'], all='*', repetition=r['repetition']).items():
            if val is not None:
                by_group[r['model_id'], r['seed'], r['suite'], field, val].append(r)
    for unit in report['units']:
        records = blocks.pop((unit['model_id'], unit['seed']))
        views = {json.loads(r['steps'][0]['body'])['messages'][1]['content'] for r in records}
        same(
            unit,
            dict(
                model_id=unit['model_id'],
                seed=unit['seed'],
                cases=len({r['case'] for r in records}),
                scheduled=len(records),
                repetitions=len({r['repetition'] for r in records}),
                unique_initial_views=len(views),
                **counts(records, mode),
            ),
        )
        if unit['cases'] == 240:
            assert len(views) == 72
    assert not blocks and cases
    for g in report['groups']:
        key = tuple(g[k] for k in ('model_id', 'seed', 'suite', 'by', 'level'))
        audit_group(by_group.pop(key), g, mode)
    assert not by_group
    print(
        path.name,
        len(cases),
        'episodes,',
        decisions,
        'decisions,',
        len(report['groups']),
        'groups. All offline metrics and denominators matched.',
    )


if __name__ == '__main__':
    if not __debug__ or len(sys.argv) < 2:
        raise SystemExit('Use python scripts/audit_experiment.py RUN [RUN ...] without -O')
    for directory in sys.argv[1:]:
        audit(Path(directory))
