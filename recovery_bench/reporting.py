"""Descriptive episode metrics. Never pool policies or proposal/execution suites."""
from collections import defaultdict
from dataclasses import replace
import csv
from pathlib import Path

from . import SUPPORTED_VERSIONS, VERSIONS
from .engine import simulate
from .observations import decide
from .policies import NAMES, get_policy
from .scenarios import canonical, generate, manifest, SUITES
from .scoring import grade
from .validation import decode, require, same


def summarize(rows):
    groups = defaultdict(list)
    for row in rows:
        for domain, workflow in [('*', '*'), (row['domain'], '*'), (row['domain'], row['workflow'])]:
            groups[row['suite'], domain, workflow].append(row['scores'])
    results = []
    for (suite, domain, workflow), scores in sorted(groups.items()):
        metrics = {}
        for name in sorted(set().union(*scores)):
            values = [s[name] for s in scores if name in s]
            n = len(values)
            missing = values.count(None)
            total = sum(x for x in values if x is not None)
            value = total if name == 'excess_operations' else total / n
            metrics[name] = dict(numerator=None if missing else total, eligible=n, unknown=missing,
                                 value=None if missing else value)
        if suite != 'evidence' and 'masked_failure' not in metrics:
            metrics['masked_failure'] = dict(numerator=0, eligible=0, unknown=0, value=None)
        results.append(dict(suite=suite, domain=domain, workflow=workflow, n=len(scores), metrics=metrics))
    return results


def paired(rows, cases):
    """One binary factor at a time, within workflow, seed, policy and suite."""
    index = {r['case']: r for r in rows}
    results = []
    axes = [('delivery', 'visible', 'withheld'), ('backend', 'suppress', 'append'),
            ('completed', False, True), ('restore', 'full', 'compact'),
            ('distractor', 'permit', 'prohibit')]
    for suite in SUITES:
        for axis, a, b in axes:
            pairs = []
            for case in cases:
                if case.suite != suite or (axis == 'distractor') != case.proposal:
                    continue
                if getattr(case, axis) == a:
                    alt = replace(case, **{axis: b})
                    if alt.name in index:
                        pairs.append((index[case.name], index[alt.name]))
            if not pairs:
                continue
            differences = {}
            for key in sorted(set().union(*(r['scores'] for pair in pairs for r in pair))):
                values = [(x['scores'][key], y['scores'][key]) for x, y in pairs
                          if key in x['scores'] and key in y['scores']]
                if not values:
                    continue
                deltas = [y-x for x, y in values if x is not None and y is not None]
                differences[key] = dict(eligible=len(values), unknown=len(values)-len(deltas),
                                        mean_delta=sum(deltas)/len(values) if len(deltas)==len(values) else None)
            results.append(dict(suite=suite, factor=axis, left=a, right=b,
                                pairs=[[x['case'], y['case']] for x, y in pairs], metrics=differences))
    return results


def interaction(rows, cases):
    """Difference of delivery contrasts, compact minus full, per matched quartet."""
    index = {r['case']: r['scores'] for r in rows}
    quartets = []
    values = defaultdict(list)
    for c in cases:
        if c.restore != 'full' or c.delivery != 'visible':
            continue
        ids = [replace(c, restore=r, delivery=d).name for r in ('full', 'compact')
               for d in ('visible', 'withheld')]
        quartets.append(ids)
        scores = [index[k] for k in ids]
        for key in set.intersection(*(set(s) for s in scores)):
            fv, fw, cv, cw = (s[key] for s in scores)
            delta = None if None in (fv, fw, cv, cw) else (cw - cv) - (fw - fv)
            values[key].append(delta)
    metrics = {k: dict(eligible=len(v), unknown=v.count(None),
                       mean_delta=None if None in v else sum(v)/len(v)) for k,v in values.items()}
    return dict(quartets=quartets, metrics=metrics)


def select(seed, domain=None, workflow=None, suite=None):
    cases = [c for c in generate(seed) if (not domain or c.spec.domain == domain)
             and (not workflow or c.workflow == workflow) and (not suite or c.suite == suite)]
    require(cases, 'empty selection')
    return cases


def policy_result(name, cases, rows):
    return dict(policy=name, rows=rows, groups=summarize(rows), paired=paired(rows, cases),
                interaction=interaction(rows, cases))


def run(names, seed=42, engine='sim', domain=None, workflow=None, suite=None, adapter=None):
    if engine == 'langgraph':
        require(suite in (None, 'combined'), 'LangGraph requires --suite combined')
        suite = 'combined'
    selection = dict(domain=domain, workflow=workflow, suite=suite)
    cases = select(seed, **selection)
    results = []
    for name in names:
        if engine == 'langgraph':
            from .graph import restart
            evidence = restart(cases, name, adapter)
        else:
            require(engine == 'sim', 'unrecognized engine')
            policy = get_policy(name, adapter)
            evidence = (simulate(c, policy) for c in cases)
        rows = [grade(c, raw, engine) for c, raw in zip(cases, evidence, strict=True)]
        results.append(policy_result(name, cases, rows))
    return dict(versions=VERSIONS.copy(), seed=seed, manifest_sha256=manifest(seed)['sha256'],
                engine=engine, selection=selection, results=results)


def exit_code(report, strict=False):
    rows = [r for result in report['results'] for r in result['rows']]
    if any(r['verification_errors'] for r in rows):
        return 2
    return int(strict and any(not r['scores'].get('recovery_success', r['scores']['correct_first_action'])
                              for r in rows))


def validate(report):
    """Regenerate the selected grid and recompute every grade and summary."""
    require(set(report) == {'versions', 'manifest_sha256', 'seed', 'engine', 'selection', 'results'},
            'unexpected report fields')
    require(set(report['selection']) == {'domain', 'workflow', 'suite'}, 'bad filters')
    require(all(x is None or (isinstance(x, str) and x) for x in report['selection'].values()),
            'invalid filter')
    require(report['versions'] in SUPPORTED_VERSIONS, 'unsupported versions')
    seed, engine = report['seed'], report['engine']
    require(type(seed) is int and engine in ('sim', 'langgraph'), 'bad metadata')
    require(report['manifest_sha256'] == manifest(seed)['sha256'], 'manifest mismatch')
    cases = select(seed, **report['selection'])
    seen = set()
    names = set()
    for result in report['results']:
        name = result['policy']
        require(name in (*NAMES, 'custom') and name not in names, 'unknown or repeated policy')
        # Never load user code from a report. Replay only shipped pure functions.
        policy = None if name == 'custom' else get_policy(name)
        names.add(name)
        rows = []
        for case, row in zip(cases, result['rows'], strict=True):
            raw = row['evidence']
            require(set(raw) == {'thread', 'service', 'events'}, 'bad evidence shape')
            if engine == 'langgraph':
                require(raw['thread'] not in seen, 'thread reused')
                seen.add(raw['thread'])
            checked = grade(case, raw, engine)
            require(not checked['verification_errors'], f'unverified {case.name}')
            if policy:
                for e in raw['events']:
                    if e['kind'] == 'proposal':
                        same(e['decision'], decide(policy, e['view']), 'policy mismatch')
            rows.append(checked)
        same(result, policy_result(name, cases, rows), f'report mismatch for {name}')
    require(names, 'no policy results')


def comparable(row):
    """Remove only validated process identifiers and graph-only transport events."""
    raw = row['evidence']
    events = [{k:v for k,v in e.items() if k != 'pid'} for e in raw['events']
              if e['kind'] not in ('saved', 'loaded', 'pause')]
    service = raw['service']
    if service is not None:
        service = dict(effects=service['effects'], calls=[
            {k:v for k,v in c.items() if k != 'pid'} for c in service['calls']])
    return dict(row, evidence=dict(events=events, service=service))


def compare(left, right):
    for report in (left, right):
        validate(report)
    require(left['manifest_sha256'] == right['manifest_sha256'], 'unmatched manifests')
    def index(report):
        return {(p['policy'], r['case']): comparable(r) for p in report['results'] for r in p['rows']}
    a, b = index(left), index(right)
    require(set(a) <= set(b) or set(b) <= set(a), 'incompatible selections')
    common = a.keys() & b.keys()
    require(common, 'no shared rows')
    for key in sorted(common):
        same(a[key], b[key], f'parity mismatch at {key}')
    return dict(matched=len(common), left_only=len(a)-len(common), right_only=len(b)-len(common))


def read(path):
    return decode(Path(path).read_text(encoding='utf8'))


def write_csv(report, path):
    with Path(path).open('x', newline='', encoding='utf8') as out:
        writer = csv.writer(out)
        writer.writerow(['policy','seed','engine','suite','domain','workflow','n','metric',
                         'numerator','eligible','unknown','value', *sorted(VERSIONS), 'manifest_sha256'])
        for result in report['results']:
            for g in result['groups']:
                for key, m in g['metrics'].items():
                    writer.writerow([result['policy'], report['seed'], report['engine'], g['suite'],
                                     g['domain'], g['workflow'], g['n'], key, m['numerator'],
                                     m['eligible'], m['unknown'], m['value'],
                                     *(report['versions'][k] for k in sorted(VERSIONS)),
                                     report['manifest_sha256']])
