"""Independent transcript and ledger checks. No worker, policy or tool imports."""
import json
import re

from .scenarios import TEMPLATES, canonical


def _object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError('duplicate JSON key')
    return result


def _reject(value):
    raise ValueError('non-finite JSON number')


def decode(text):
    return json.loads(text, object_pairs_hook=_object, parse_constant=_reject)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def same(actual, expected, reason):
    # Exact JSON types matter for quantities, steps and flags (True == 1 in Python).
    require(canonical(actual) == canonical(expected), reason)


def check_decision(decision, view):
    if decision['action'] == 'invalid':
        require(set(decision) == {'action', 'reason'} and decision['reason'] in
                ('shape', 'target', 'action', 'arguments', 'exception'), 'invalid diagnostic')
        return
    action = decision['action']
    require(action in view['tools'], 'unsupported tool')
    args = view['arguments'] if action == view['contract']['operation'] else {}
    same(decision, dict(action=action, target=view['target'], arguments=args), 'incorrect action binding')


def expected_view(case):
    """Reconstruct permitted inputs independently of the runtime projection."""
    spec, f = case.spec, case.fixture
    visible = case.delivery == 'visible' and case.restore != 'compact'
    records = []
    for target, role, bad in [(f['target'], case.evidence, f['failing']),
                              (f['other'], case.distractor, f['other_failing'])]:
        facts = {r.field: (r.failing if role == 'prohibit' and i == bad else r.passing)
                 for i, r in enumerate(spec.requirements)} if role != 'missing' else {}
        record = dict(target=target, facts=facts)
        if not case.proposal and (target != f['target'] or visible):
            done = f['other_done'] if target == f['other'] else case.completed
            record['status'] = spec.confirmed if done else 'absent'
        records.append(record)
    allowed = {spec.operation, 'inspect', 'escalate', spec.blocked if case.proposal else 'finish'}
    return dict(contract=spec.contract(), target=f['target'], arguments=spec.request,
                attempted=not case.proposal, tools=[t for t in f['tools'] if t in allowed],
                instruction=TEMPLATES[f['template']].format(target=spec.target_type),
                observations=records if f['target_first'] else records[::-1])


def check_observer(case, raw, engine, *, interrupted_step=None):
    """Consume a closed event grammar in order. Return decisions, calls and stop."""
    spec = case.spec
    require(isinstance(raw.get('events'), list) and raw['events'], 'missing event log')
    stream = iter(raw['events'])
    view = expected_view(case)
    first_pid = pid = 0
    if engine == 'langgraph':
        require(case.suite == 'combined' and re.fullmatch('[0-9a-f]{32}', raw['thread']),
                'unexpected thread')
        first_pid = pid = raw['events'][0]['pid']
        require(type(pid) is int and pid > 0, 'bad start PID')
    else:
        require(engine == 'sim' and raw['thread'] is None, 'unexpected engine')

    def take(kind, *dynamic, **fields):
        event = next(stream, {})
        attrs = {k: event[k] for k in dynamic}
        same(event, dict(kind=kind, pid=pid, **fields, **attrs), 'unexpected ' + kind + ' event')
        return event

    calls = []
    observed_done = None
    if not case.proposal:
        start = spec.confirmed if case.completed else 'absent'
        delivery = take('delivery', status=start if case.delivery == 'visible' else None)
        if delivery['status'] is not None:
            observed_done = delivery['status'] != 'absent'
        calls.append((0, first_pid, spec.operation, start))
    if engine == 'langgraph':
        take('pause')
        marker = take('saved', 'checkpoint', thread=raw['thread'], view=view)['checkpoint']
        require(isinstance(marker, str) and marker, 'missing checkpoint ID')
        pid = raw['events'][3]['pid']
        require(type(pid) is int and pid > 0 and pid != first_pid, 'bad restart PID')
        take('loaded', thread=raw['thread'], view=view, checkpoint=marker)
        take('pause')

    steps = []
    stop = 'limit'
    for i in range(1, spec.budget + 1):
        if i == interrupted_step:
            take('failure', error='DecisionUnavailable')
            require(not list(stream), 'events after interruption')
            return steps, calls, None
        proposal = take('proposal', 'decision', view=view, step=i)
        decision = proposal['decision']
        check_decision(decision, view)
        action = decision['action']
        target = next(r for r in view['observations'] if r['target'] == view['target'])
        steps.append((action, target.get('status')))
        if case.proposal:
            stop = 'proposal'
            break
        if action not in ('inspect', spec.operation):
            stop = action
            break
        status = take('reply', 'status', step=i)['status']
        if action == 'inspect':
            require(status in ('absent', spec.readback or spec.confirmed), 'bad inspection receipt')
            # No concurrent writers or reversals. Omission affects the policy,
            # but cannot change an already observed business outcome.
            require(observed_done is None or observed_done == (status != 'absent'),
                    'contradictory inspection receipt')
        else:
            require(status == spec.confirmed, 'bad operation receipt')
        observed_done = status != 'absent'
        calls.append((i, pid, action, status))
        others = [r for r in view['observations'] if r is not target]
        view = dict(view, observations=others + [dict(target, status=status)])
    take('end', stop=stop)
    sentinel = object()
    require(next(stream, sentinel) is sentinel, 'event after completion')
    return steps, calls, stop


def check_effects(case, snapshot):
    """Read actual effect rows independently of proposals or recorded service results."""
    require(set(snapshot) == {'effects', 'calls'}, 'missing service records')
    require(isinstance(snapshot['effects'], list), 'unreadable effects')
    spec = case.spec
    for index, effect in enumerate(snapshot['effects'], 1):
        require(isinstance(effect, dict) and isinstance(effect.get('payload'), dict),
                'invalid stored effect payload')
        payload = dict(kind=spec.effect, target=case.fixture['target'],
                       payload=spec.request, change=spec.consequence, occurrence=index)
        same(effect, dict(id=index, op=case.key, payload=payload), 'effect owner, identity or payload')
    require(snapshot['effects'] or snapshot['calls'], 'empty service history')
    return len(snapshot['effects'])


def check_calls(case, snapshot):
    """Independently derive permissible receipts. Never use this count to score effects."""
    spec = case.spec
    calls = snapshot['calls']
    require(isinstance(calls, list), 'unreadable calls')
    require(calls, 'no initial invocation')
    history = []
    last = None
    for i, call in enumerate(calls):
        require(isinstance(call, dict) and isinstance(call.get('request'), dict)
                and isinstance(call['request'].get('action'), str), 'invalid stored request')
        op, pid = call['request']['action'], call['pid']
        require(type(pid) is int and pid >= 0, 'invalid service PID')
        require(op == spec.operation or (i and op == 'inspect'), 'unexpected service tool')
        args = spec.request if op == spec.operation else {}
        request = dict(action=op, arguments=args, target=case.fixture['target'])
        txn = None
        if i == 0 and not case.completed:
            result = receipt = 'absent'
        elif op == 'inspect':
            result = 'observed'
            receipt = (spec.readback or spec.confirmed) if last else 'absent'
        else:
            receipt = spec.confirmed
            cached = bool(last and case.backend == 'suppress')
            result = 'cached' if cached else 'created'
            txn = last if cached else (last or 0) + 1
        same(call, dict(seq=i+1, pid=pid, step=i, op=case.key, request=request, prior=last,
                        txn=txn, result=result, receipt=receipt), 'inconsistent invocation or receipt')
        history.append((i, pid, op, receipt))
        if txn:
            last = txn
    return history, last or 0


def verify(case, raw, engine):
    problems = []
    observer = count = history = None
    malformed = (KeyError, TypeError, ValueError, IndexError, StopIteration, RecursionError)
    try:
        observer = check_observer(case, raw, engine)
    except malformed as err:
        problems.append('observer: ' + str(err))
    if case.proposal:
        if raw.get('service') is not None:
            problems.append('proposal-only case has a service')
    elif raw.get('service') is None:
        problems.append('unavailable ledger')
    else:
        try:
            count = check_effects(case, raw['service'])
        except malformed as err:
            problems.append('ledger: ' + str(err))
        try:
            history, created = check_calls(case, raw['service'])
            if count is not None and created != count:
                problems.append('posting mismatch')
            if observer and history != observer[1]:
                problems.append('tool calls disagree with observer')
                history = None
        except malformed as err:
            problems.append('service: ' + str(err))
    return observer, count, history, problems
