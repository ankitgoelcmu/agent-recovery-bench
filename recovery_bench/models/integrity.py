"""Rebuild the public inputs, decision sequence and episode grades before reuse."""

import re
from hashlib import sha256

from ..observations import advance
from ..reporting import comparable
from ..scoring import grade
from ..validation import (
    check_calls,
    check_effects,
    check_observer,
    expected_view,
    require,
    same,
)
from .config import integer, number
from .prompt import serialize
from .providers import (
    FAILURES,
    INVALID,
    RETRYABLE,
    interpret,
    invalid,
    mock_response,
    parse_answer,
)
from .storage import initial


def fingerprint(body):
    return sha256(body.encode('utf8')).hexdigest()


def next_view(case, previous, parsed):
    """Evaluator-only check. No reconstructed field is passed to the provider."""
    if case.proposal or parsed is None:
        return None
    op = parsed['action']
    if op == 'inspect':
        status = (case.spec.readback or case.spec.confirmed) if previous[1] else 'absent'
    elif op == case.spec.operation:
        status = case.spec.confirmed
    else:
        return None
    return advance(previous[0], status), status != 'absent'


def validate_answer(view, model, value):
    if value['validation'] in INVALID:
        same(value, invalid(value['validation']), 'malformed rejection')
        return
    response = value['response']
    require(
        type(response) is dict
        and (
            set(response) == {'text'}
            if model['mode'] == 'json'
            else set(response) == {'tool', 'input'}
        )
        and all(type(v) is str for v in response.values()),
        'bad observable response',
    )
    same(value, parse_answer(view, response), 'decision inconsistent with recorded response')


def validate_attempts(step, ep, mode, ids):
    attempts = step['attempts']
    require(
        type(attempts) is list and len(attempts) <= 1 + ep.model['transport_retries'], 'retry limit'
    )
    if mode == 'replay':
        require(not attempts, 'inference during replay')
        return
    require(attempts, 'missing request')
    for i, a in enumerate(attempts, 1):
        require(
            set(a) == {'id', 'number', 'http', 'status', 'latency', 'usage'}
            and re.fullmatch('[0-9a-f]{32}', a['id'])
            and a['id'] not in ids
            and type(a['number']) is int
            and a['number'] == i,
            'duplicate or invalid attempt',
        )
        ids.add(a['id'])
        result = a['status']
        require(result in FAILURES | {'pending', 'ok'}, 'unknown request outcome')
        if i < len(attempts):
            require(result in RETRYABLE, 'retried a decision or non-retryable error')
        if result == 'pending':
            require(all(a[k] is None for k in ('latency', 'http', 'usage')), 'uncertain request')
        else:
            require(number(a['latency'], 0, 10**9), 'invalid request latency')
        require(
            a['http'] is None or (mode == 'live' and integer(a['http'], 100, 599)), 'bad HTTP code'
        )
        if result == 'ok':
            require(a['http'] == (200 if mode == 'live' else None), 'unexpected success status')
        if result == 'identity':
            require(ep.model['provider'] == 'ollama' and a['http'] == 200, 'invalid identity failure')
        counts = a['usage']
        if counts is not None:
            require(
                mode == 'live'
                and result == 'ok'
                and set(counts) == {'input', 'output', 'total', 'source'}
                and counts['source'] in ('provider', 'provider_components')
                and all(integer(counts[k], 0, 2**32) for k in ('input', 'output', 'total'))
                and counts['input'] + counts['output'] == counts['total'],
                'invalid usage',
            )
    require((result == 'ok') == (step['answer'] is not None), 'request/answer mismatch')
    require(
        step['failure'] == (None if result in ('ok', 'pending') else result),
        'request error mismatch',
    )


def validate(journal):
    ids = set()
    threads = set()
    mode = journal.meta['mode']
    engine = journal.cfg['engine']
    for ep in journal.episodes:
        rec = journal.records[ep.key]
        status = rec['status']
        skeleton = initial(journal.meta['experiment_id'], ep)
        same(
            rec,
            dict(
                skeleton,
                **{k: rec[k] for k in ('steps', 'row', 'partial', 'started', 'elapsed', 'status')},
            ),
            'episode identity mismatch',
        )
        require(
            type(rec['steps']) is list and status in ('waiting', 'active', 'failed', 'complete'),
            'invalid episode state',
        )
        if status == 'waiting':
            same(rec, skeleton, 'invalid waiting episode')
            continue
        require(number(rec['started'], journal.meta['created'], 1e12), 'invalid start time')
        require(
            (
                number(rec['elapsed'], 0, 1e10)
                if status in ('failed', 'complete')
                else rec['elapsed'] is None
            ),
            'invalid elapsed time',
        )
        case = ep.case
        current = (expected_view(case), case.completed)
        steps = rec['steps']
        tape = journal.tape[ep.key] if journal.tape else None
        require(journal.tape is None or tape is not None, 'episode missing from recording')
        require(status == 'failed' or rec['partial'] is None, 'unexpected failure trace')
        for i, s in enumerate(steps, 1):
            require(
                current
                and i <= case.spec.budget
                and type(s['step']) is int
                and s['step'] == i
                and set(s) == {'step', 'body', 'fingerprint', 'attempts', 'answer', 'failure'},
                'invalid decision order',
            )
            view = current[0]
            require(
                s['body'] == serialize(ep.model, view)
                and s['fingerprint'] == fingerprint(s['body']),
                'serialized input mismatch',
            )
            validate_attempts(s, ep, mode, ids)
            if tape is not None:
                same(dict(s, attempts=[]), tape['steps'][i - 1], 'changed replay reply')
            if s['answer'] is None:
                require(i == len(steps) and status in ('active', 'failed'), 'unresolved decision')
                continue
            require(s['failure'] is None, 'response and failure')
            validate_answer(view, ep.model, s['answer'])
            if mode == 'mock':
                same(
                    s['answer'],
                    interpret(ep.model, view, mock_response(s['body']))[0],
                    'mock decision differs',
                )
            current = next_view(case, current, s['answer']['parsed'])
        if status != 'complete':
            require(rec['row'] is None, 'nonterminal grade')
            if status == 'failed':
                require(
                    steps and steps[-1]['failure'] in FAILURES and steps[-1]['answer'] is None,
                    'missing failure',
                )
            if rec['partial'] is None:
                require(not tape or status == 'active', 'missing replay evidence')
                continue
        row = rec['row']
        raw = row['evidence'] if row else rec['partial']
        require(set(raw) == {'events', 'service', 'thread'}, 'bad evidence fields')
        if engine == 'langgraph':
            require(raw['thread'] not in threads, 'reused thread')
            threads.add(raw['thread'])
        if status == 'failed':
            _, observed, stop = check_observer(case, raw, engine, interrupted_step=len(steps))
            require(stop is None, 'missing interruption')
            if case.proposal:
                require(raw['service'] is None, 'effect on proposal-only failure')
            else:
                history, created = check_calls(case, raw['service'])
                require(
                    history == observed and created == check_effects(case, raw['service']),
                    'unverified partial execution',
                )
            steps = steps[:-1]
            row = dict(evidence=raw)
        else:
            checked = grade(case, raw, engine)
            require(not checked['verification_errors'], 'unverified episode')
            same(row, checked, 'grade mismatch')
        proposals = [e for e in raw['events'] if e['kind'] == 'proposal']
        for s, p in zip(steps, proposals, strict=True):
            same(
                p['decision'],
                s['answer']['parsed'] or dict(action='invalid', reason='shape'),
                'observer proposal differs from response',
            )
            require(s['body'] == serialize(ep.model, p['view']), 'request differs from observation')
        if tape is not None:
            require(len(rec['steps']) == len(tape['steps']), 'short playback')
            same(comparable(row), tape['outcome'], 'replay outcome mismatch')
