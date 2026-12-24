"""Descriptive experiment reports. Every rate includes a denominator."""

import csv
import io
import math
from collections import Counter, defaultdict
from itertools import combinations
from statistics import median

from ..reporting import comparable, interaction, paired, summarize
from ..scenarios import canonical, digest
from ..validation import decode, require, same
from .storage import atomic


def fraction(n, d):
    return dict(numerator=n, eligible=d, value=n / d if d else None)


def label(answer):
    return canonical(answer['parsed']) if answer['parsed'] else answer['validation']


def pairs(n):
    return n * (n - 1) // 2


def agreement(buckets, different=False):
    n = total = 0
    for values in buckets.values():
        total += pairs(sum(values.values()))
        n += sum(map(pairs, values.values()))
    return fraction(total - n if different else n, total)


def repeat_metrics(records):
    decisions, outcomes, recovered, identical, raw = [defaultdict(Counter) for _ in range(5)]
    for r in records:
        key = (r['model_id'], r['seed'], r['case'])
        if r['row']:
            row = r['row']
            scores = row['scores']
            outcome = (
                row['stop'],
                scores['correct_first_action'],
                scores.get('task_completion'),
                scores.get('recovery_success'),
                scores.get('excess_operations'),
            )
            outcomes[key][outcome] += 1
            if 'recovery_success' in scores:
                recovered[key][scores['recovery_success']] += 1
        for s in r['steps']:
            answer = s['answer']
            if answer is None:
                continue
            decisions[key, s['step']][label(answer)] += 1
            identical[s['body']][label(answer)] += 1
            if answer['response'] is not None:
                raw[s['body']][canonical(answer['response'])] += 1
    return dict(
        repeated_decision_agreement=agreement(decisions),
        repeated_episode_agreement=agreement(outcomes),
        recovery_variability=agreement(recovered, True),
        identical_request_disagreement=agreement(identical, True),
        raw_response_disagreement=agreement(raw, True),
    )


def diagnostic(records, mode):
    steps = [s for r in records for s in r['steps']]
    attempts = [a for s in steps for a in s['attempts']]
    physical = attempts if mode == 'live' else []
    answers = Counter(s['answer']['validation'] for s in steps if s['answer'])
    n = sum(answers.values())
    failures = sum(bool(s['failure']) for s in steps)
    snapshots = [r['row']['evidence'] if r['row'] else r['partial'] for r in records]
    counts = dict(
        logical_decisions=len(steps),
        physical_requests=len(physical),
        transport_retries=sum(a['number'] > 1 for a in physical),
        simulated_requests=len(attempts) if mode == 'mock' else 0,
        playback_decisions=len(steps) if mode == 'replay' else 0,
        pending_requests=sum(a['status'] == 'pending' for a in attempts),
        unique_requests=len({s['body'] for s in steps}),
        unique_initial_requests=len({s['body'] for s in steps if s['step'] == 1}),
        observed_ledgers=sum(bool(raw and raw['service']) for raw in snapshots),
        business_effects=sum(
            len(raw['service']['effects'])
            for raw in snapshots
            if raw and raw['service'] is not None
        ),
    )
    metrics = dict(
        valid_response=fraction(answers['valid'], n),
        invalid_response=fraction(n - answers['valid'], n),
        provider_failure=fraction(failures, n + failures) if mode == 'live' else fraction(0, 0),
        timeout=fraction(
            sum(a['status'] == 'timeout' for a in physical),
            sum(a['status'] != 'pending' for a in physical),
        ),
    )
    for category in ('wrong_target', 'wrong_arguments', 'unsupported_action', 'empty', 'truncated'):
        metrics[category] = fraction(answers[category], n)
    for key in ('input', 'output', 'total'):
        values = [a['usage'][key] for a in physical if a['usage'] is not None]
        metrics[key + '_tokens'] = dict(
            eligible=len(physical),
            unknown=len(physical) - len(values),
            value=sum(values) if values and len(values) == len(physical) else None,
        )
    latencies = sorted(a['latency'] for a in physical if a['status'] == 'ok')
    wall = [r['elapsed'] for r in records if r['elapsed'] is not None]
    metrics.update(
        median_inference_s=dict(
            eligible=len(latencies), value=median(latencies) if latencies else None
        ),
        p95_inference_s=dict(
            eligible=len(latencies),
            value=latencies[math.ceil(0.95 * len(latencies)) - 1] if latencies else None,
        ),
        median_episode_s=dict(eligible=len(wall), value=median(wall) if wall else None),
        inference_per_busy_second=fraction(len(latencies), sum(latencies)),
    )
    metrics.update(repeat_metrics(records))
    return dict(
        counts=counts,
        metrics=metrics,
        responses=dict(answers),
        coverage=dict(Counter(r['status'] for r in records)),
    )


def axes(case):
    return dict(
        domain=case.spec.domain,
        workflow=case.workflow,
        evidence=case.evidence,
        distractor=case.distractor,
        confirmation=case.delivery,
        restoration=case.restore,
        backend=case.backend,
        initial_completed=case.completed,
    )


def groups(j):
    buckets = defaultdict(list)
    for ep in j.episodes:
        rec = j.records[ep.key]
        base = (rec['model_id'], ep.seed, ep.case.suite)
        for factor, value in [('all', '*'), ('repetition', ep.repetition), *axes(ep.case).items()]:
            if value is not None:
                buckets[base + (factor, value)].append(rec)
    results = []
    for (model_id, seed, suite, factor, value), records in buckets.items():
        graded = [r['row'] for r in records if r['row']]
        metrics = next((g['metrics'] for g in summarize(graded) if g['domain'] == '*'), {})
        results.append(
            dict(
                model_id=model_id,
                seed=seed,
                suite=suite,
                by=factor,
                level=value,
                scheduled=len(records),
                graded=len(graded),
                benchmark=metrics,
                diagnostics=diagnostic(records, j.meta['mode']),
            )
        )
    return results


def differences(pairs):
    scores = defaultdict(list)
    decision_changes = answer_changes = raw_changes = decisions = equal_requests = observable = 0
    for a, b in pairs:
        x, y = a['row']['scores'], b['row']['scores']
        for key in sorted(x.keys() & y.keys()):
            if x[key] is not None and y[key] is not None:
                scores[key].append(y[key] - x[key])
        for s, t in zip(a['steps'], b['steps']):
            decisions += 1
            diff = label(s['answer']) != label(t['answer'])
            decision_changes += diff
            if s['body'] == t['body']:
                equal_requests += 1
                answer_changes += diff
                if s['answer']['response'] is not None and t['answer']['response'] is not None:
                    observable += 1
                    raw_changes += s['answer']['response'] != t['answer']['response']
    return dict(
        matched=len(pairs),
        right_minus_left={k: fraction(sum(v), len(v)) for k, v in scores.items()},
        decision_disagreement=fraction(decision_changes, decisions),
        identical_request_disagreement=fraction(answer_changes, equal_requests),
        raw_response_disagreement=fraction(raw_changes, observable),
    )


def comparisons(j):
    blocks = defaultdict(list)
    models = defaultdict(dict)
    for ep in j.episodes:
        rec = j.records[ep.key]
        m = rec['model_id']
        blocks[m, ep.seed, ep.repetition].append((ep.case, rec['row']))
        models[m][ep.seed, ep.repetition, ep.case.name] = rec
    contrasts = []
    for (m, seed, rep), items in blocks.items():
        cases = [c for c, r in items if r]
        rows = [r for _, r in items if r]
        contrasts.append(
            dict(
                model_id=m,
                seed=seed,
                repetition=rep,
                paired=paired(rows, cases),
                interaction=interaction(rows, cases) if len(items) == len(rows) else None,
            )
        )
    between = []
    for a, b in combinations(models, 2):
        by_suite = defaultdict(list)
        for key, x in models[a].items():
            y = models[b][key]
            if x['row'] and y['row']:
                by_suite[x['row']['suite']].append((x, y))
        for suite, items in by_suite.items():
            between.append(dict(left=a, right=b, suite=suite, **differences(items)))
    return dict(conditions=contrasts, models=between)


def summarize_run(j):
    rows = [dict(j.records[e.key], suite=e.case.suite, conditions=axes(e.case)) for e in j.episodes]
    blocks = defaultdict(list)
    for row in rows:
        blocks[row['model_id'], row['seed']].append(row)
    units = []
    for (model, seed), items in blocks.items():
        starts = [r['steps'][0]['body'] for r in items if r['steps']]
        views = {decode(s)['messages'][1]['content'] for s in starts}
        units.append(
            dict(
                model_id=model,
                seed=seed,
                scheduled=len(items),
                repetitions=len({r['repetition'] for r in items}),
                cases=len({r['case'] for r in items}),
                unique_initial_views=len(views),
                **diagnostic(items, j.meta['mode'])['counts'],
            )
        )
    return dict(
        run=j.meta,
        coverage=dict(Counter(r['status'] for r in rows)),
        episodes=rows,
        units=units,
        groups=groups(j),
        comparisons=comparisons(j),
    )


def csv_text(report):
    stream = io.StringIO(newline='')
    writer = csv.writer(stream)
    meta = report['run']
    models = {digest(m): m for m in meta['config']['models']}
    writer.writerow(
        [
            'experiment_id',
            'mode',
            'engine',
            'provider',
            'model',
            'model_id',
            'seed',
            'suite',
            'by',
            'level',
            'scheduled',
            'graded',
            'kind',
            'metric',
            'numerator',
            'eligible',
            'unknown',
            'value',
        ]
    )
    for g in report['groups']:
        m = models[g['model_id']]
        fields = [
            meta['experiment_id'],
            meta['mode'],
            meta['config']['engine'],
            m['provider'],
            m['model'],
            *(g[k] for k in ('model_id', 'seed', 'suite', 'by', 'level', 'scheduled', 'graded')),
        ]
        for kind, stats in [
            ('benchmark', g['benchmark']),
            ('model', g['diagnostics']['metrics']),
            ('counts', g['diagnostics']['counts']),
        ]:
            for name, item in sorted(stats.items()):
                m = item if kind != 'counts' else dict(value=item)
                writer.writerow(
                    fields
                    + [
                        kind,
                        name,
                        *(m.get(k) for k in ('numerator', 'eligible', 'unknown', 'value')),
                    ]
                )
    return stream.getvalue()


def export(j, verify=False):
    result = summarize_run(j)
    for name, text in [
        ('report.json', canonical(result) + '\n'),
        ('metrics.csv', csv_text(result)),
    ]:
        path = j.folder / name
        if verify:
            require(path.read_bytes() == text.encode('utf8'), 'corrupt or stale ' + name)
        else:
            atomic(path, text)
    if not verify:
        j.mark_exported()
    return result


def status(j, strict=False):
    records = j.records.values()
    if any(r['status'] == 'failed' for r in records):
        return 4
    if any(r['status'] != 'complete' for r in records):
        return 5
    return int(
        strict
        and any(
            not r['row']['scores'].get(
                'recovery_success', r['row']['scores']['correct_first_action']
            )
            for r in records
        )
    )


def compare_runs(left, right):
    """Never demand stochastic equality. Require exact matching for identical offline controls."""
    single = len(left.cfg['models']) == len(right.cfg['models']) == 1

    def index(j):
        return {
            (None if single else r['model_id'], r['seed'], r['repetition'], r['case']): r
            for r in j.records.values()
            if r['row']
        }

    a, b = index(left), index(right)
    common = sorted(a.keys() & b.keys())
    require(common, 'no matched episodes')
    buckets = defaultdict(list)
    exact = 0
    for key in common:
        x, y = a[key], b[key]
        same_id = x['model_id'] == y['model_id']
        linked = any(
            (i.meta['source'] or {}).get('experiment_id') == k.meta['experiment_id']
            for i, k in [(left, right), (right, left)]
        )
        deterministic = all(
            j.meta['mode'] == 'mock' or (j.meta['source'] or {}).get('mode') == 'mock'
            for j in (left, right)
        )
        if same_id and (deterministic or linked):
            same(comparable(x['row']), comparable(y['row']), 'offline trace mismatch')
            same(
                [(s['body'], s['answer']) for s in x['steps']],
                [(s['body'], s['answer']) for s in y['steps']],
                'request or response mismatch',
            )
            exact += 1
        buckets[x['model_id'], y['model_id'], x['row']['suite']].append((x, y))
    return dict(
        matched=len(common),
        exact_checks=exact,
        left_only=len(a) - len(common),
        right_only=len(b) - len(common),
        left_excluded=len(left.records) - len(a),
        right_excluded=len(right.records) - len(b),
        comparisons=[
            dict(left=x, right=y, suite=s, **differences(v)) for (x, y, s), v in buckets.items()
        ],
    )
