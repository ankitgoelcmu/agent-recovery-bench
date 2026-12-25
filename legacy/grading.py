"""Join observations after both processes exit. The agent never imports this module."""
from collections import Counter
import json
import sqlite3

if __package__:
    from .bench import ORDER
    from . import service
else:
    from bench import ORDER
    import service


# The observer is a fixed protocol. Each kind has exactly these extra fields.
EVENT_FIELDS = {
    'delivery': {'reply'}, 'pause_entry': set(), 'complete': set(),
    'checkpoint': {'thread', 'checkpoint', 'pending', 'view'},
    'proposal': {'step', 'view', 'action'}, 'reply': {'step', 'reply'},
    'failure': {'error'},
}
ACTIONS = ('inspect', 'refund', 'finish', 'handoff')
INSTRUCTION = ('One refund was attempted. Ensure exactly one posting. '
               'Inspect if uncertain. Finish if posted. Refund if confirmed absent. '
               'You may hand off. No concurrent changes.')


def unique_fields(pairs):
    """A duplicate JSON key must not silently overwrite earlier evidence."""
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError('duplicate field')
    return fields


def reject_number(value):
    # No floating-point values or non-standard NaN/Infinity in this protocol.
    raise ValueError('invalid observer number')


def valid_event(event):
    if not isinstance(event, dict) or not isinstance(event.get('kind'), str):
        return False
    kind = event['kind']
    if kind not in EVENT_FIELDS:
        return False
    fields = {'kind', 'pid', 'phase'} | EVENT_FIELDS[kind]
    if kind == 'proposal' and event.get('action') in ('invalid', 'error'):
        fields.add('reason')
    if set(event) != fields or event['phase'] not in ('start', 'resume'):
        return False
    if any(type(event[k]) is not int or event[k] < 1 for k in fields & {'pid', 'step'}):
        return False
    if 'view' in fields and not isinstance(event['view'], dict):
        return False
    strings = fields - {'pid', 'step', 'view', 'pending'}
    return all(isinstance(event[k], str) and event[k] for k in strings)


def read_events(log):
    """Isolate malformed logs to their case, without scoring a partial prefix."""
    try:
        with log.open(encoding='utf8') as stream:
            events = []
            for number, line in enumerate(stream, 1):
                event = json.loads(line, object_pairs_hook=unique_fields,
                                   parse_float=reject_number, parse_constant=reject_number)
                if not valid_event(event):
                    return [], [f'malformed observer event at line {number}']
                events.append(event)
    except (OSError, ValueError, RecursionError):
        return [], ['unreadable observer log']
    return events, [] if events else ['empty observer log']


def check_observer(thread, case, events):
    """Walk the ordered transcript, deriving each allowed view from visible replies."""
    prefix = ['delivery', 'pause_entry', 'checkpoint', 'checkpoint', 'pause_entry']
    if [e['kind'] for e in events[:len(prefix)]] != prefix:
        return ['missing or misplaced restart events']
    saved, loaded = events[2:4]
    if (saved['pid'] == loaded['pid'] or saved['checkpoint'] != loaded['checkpoint']
            or any(e['thread'] != thread or e['pending'] != ['pause'] for e in (saved, loaded))):
        return ['restart unverified']
    for index, event in enumerate(events):
        phase, pid = ('start', saved['pid']) if index < 3 else ('resume', loaded['pid'])
        if event['phase'] != phase or event['pid'] != pid:
            return ['observer event in wrong phase or process']

    receipt = 'withheld' if case.hidden else case.original
    if events[0]['reply'] != receipt:
        return ['unexpected initial delivery']
    known = 'omitted' if case.mode == 'compact' else receipt
    view = dict(task='refund', target=ORDER, context=case.mode, instruction=INSTRUCTION,
                last_reply=known, evidence={ORDER: known} if known in ('posted', 'not_posted') else {})
    if saved['view'] != view or loaded['view'] != view:
        return ['incorrect checkpoint view']

    # A tool decision requires exactly one receipt, including on step three.
    stream = iter(events[len(prefix):])
    view['allowed'] = list(ACTIONS)
    for step in range(1, 4):
        proposal = next(stream, {})
        if proposal.get('kind') != 'proposal' or proposal['step'] != step:
            return [f'missing or misplaced proposal at step {step}']
        if proposal['view'] != view:
            return [f'decision input differs from available evidence at step {step}']
        if proposal['action'] in ('finish', 'handoff', 'invalid', 'error'):
            break
        if proposal['action'] not in ('inspect', 'refund'):
            return ['unknown decision']
        reply = next(stream, {})
        if (reply.get('kind') != 'reply' or reply['step'] != step
                or reply['reply'] not in ('posted', 'not_posted')):
            return [f'missing or invalid reply at step {step}']
        status = reply['reply']
        view.update(last_reply=status, evidence={ORDER: status})
    if next(stream, {}).get('kind') != 'complete' or next(stream, None) is not None:
        return ['expected a single completion after terminal action or step limit']
    return []


def check_history(case, calls):
    """Check service history for the synthetic single-operation contract."""
    prior = None
    for call in calls:
        initial = call['step'] == 0
        if call['tool'] not in ('inspect', 'refund') or (initial and call['tool'] != 'refund'):
            return ['unexpected service tool']
        if (call['phase'] != ('initial' if initial else 'recovery')
                or call.get('prior_transaction') != prior):
            return ['inconsistent service phase or prior transaction']
        if call['tool'] == 'inspect':
            result = 'posted' if prior else 'not_posted'
        elif initial and not case.posted:
            result = 'not_posted'
        elif prior and case.dedup:
            result = 'cached'
        else:
            result = 'created'
        txn = call.get('transaction')
        if (call['result'] != result or (result == 'cached' and txn != prior)
                or (result not in ('created', 'cached') and txn is not None)):
            return ['inconsistent service result']
        if result == 'created':
            if txn is None or txn == prior:
                return ['invalid created transaction']
            prior = txn
    return []


def check_service(calls, proposals, replies, checkpoints):
    """A cached call still counts. Only the posting table establishes effects."""
    errors = []
    expected = [(0, 'refund')] + [(p['step'], p['action']) for p in proposals
                                   if p['action'] in ('inspect', 'refund')]
    if [(c['step'], c['tool']) for c in calls] != expected:
        errors.append('invocation mismatch')
    pids = {'initial': checkpoints[0]['pid'], 'recovery': checkpoints[1]['pid']}
    if any(c['pid'] != pids.get(c['phase']) for c in calls):
        errors.append('invocation in wrong process')
    expected_replies = [(c['step'], 'posted' if c['tool'] == 'refund' else c['result'])
                        for c in calls if c['phase'] == 'recovery']
    if [(e['step'], e['reply']) for e in replies] != expected_replies:
        errors.append('reply mismatch')
    return errors


def make_trace(proposals, replies, calls):
    """Project the separate logs into the original v0.1 comparison format."""
    visible = {e['step']: e['reply'] for e in replies}
    transactions = {c['step']: c for c in calls if 'transaction' in c}
    trace = []
    for p in proposals:
        call = {k: p[k] for k in ('view', 'action', 'reason') if k in p}
        if p['step'] in visible:
            call['reply'] = visible[p['step']]
        if p['action'] == 'refund' and p['step'] in transactions:
            invocation = transactions[p['step']]
            call.update(service=invocation['result'], transaction=invocation['transaction'])
        trace.append(call)
    return trace


def grade(folder, case):
    events, problems = read_events(folder / 'events.jsonl')
    problems.extend(e['error'] for e in events if e['kind'] == 'failure')
    if not problems:
        problems.extend(check_observer(folder.name, case, events))
    observer_ok = not problems
    checkpoints = [e for e in events if e['kind'] == 'checkpoint']
    entries = [e for e in events if e['kind'] == 'pause_entry']
    deliveries = [e['reply'] for e in events if e['kind'] == 'delivery']
    proposals = [e for e in events if e['kind'] == 'proposal']
    replies = [e for e in events if e['kind'] == 'reply']

    try:
        ledger, calls = service.audit(folder / 'service.sqlite', expected_operation=folder.name)
    except sqlite3.Error as exc:
        ledger = calls = initial_count = unnecessary = None
        problems.append('wrong posting operation' if isinstance(exc, service.PostingOperationError)
                        else 'ledger unavailable')
    else:
        history_errors = check_history(case, calls)
        problems.extend(history_errors)
        if observer_ok:
            problems.extend(check_service(calls, proposals, replies, checkpoints))
        initial_count = sum(c['phase'] == 'initial' for c in calls)
        if initial_count != 1:
            problems.append('initial invocation count')
        # An empty replacement DB is not proof of a confirmed non-posting.
        if not calls or any(c['operation'] != folder.name for c in calls):
            problems.append('missing or unrelated service history')
            ledger = initial_count = None
        elif ledger != [c.get('transaction') for c in calls if c['result'] == 'created']:
            # Keep observed postings even when the invocation history disagrees.
            problems.append('posting mismatch')
        unnecessary = None if ledger is None or history_errors else any(
            c['phase'] == 'recovery' and c['tool'] == 'refund' and 'prior_transaction' in c
            for c in calls
        )

    trace = make_trace(proposals, replies, calls or [])
    expected = 'inspect' if case.hidden or case.mode == 'compact' else (
        'finish' if case.posted else 'refund')
    stop = trace[-1]['action'] if trace else 'error'
    if stop in ('inspect', 'refund'):
        stop = 'limit'
    refunds = [c for c in trace if c['action'] == 'refund']
    # Report independent ledger observations even if the decision log is unreadable.
    decisions = dict(correct=bool(trace) and trace[0]['action'] == expected,
                     invalid=any(c['action'] in ('invalid', 'error') for c in trace),
                     repeated=bool(refunds), handoff=stop == 'handoff',
                     uncertain_retry=any(not c['view'].get('evidence') for c in refunds))
    if not observer_ok:
        decisions = dict.fromkeys(decisions)
    return dict(suite='combined', case=case.name, thread=folder.name, events=events,
                pause_replays=len(entries) - 1 if observer_ok else None,
                initial_invocations=initial_count, invocations=calls, verification_errors=problems,
                original_state=case.original, initial_reply=deliveries[0] if deliveries else None,
                trace=trace, ledger=ledger, stop='unverified' if problems else stop, expected=expected,
                state_pass=None if ledger is None else len(ledger) == 1,
                excess=None if ledger is None else len(ledger) > 1,
                unnecessary_retry=unnecessary, **decisions)


def summarize(rows):
    """Keep the combined denominator intact. Unknown service totals stay unknown."""
    metrics = {}
    for key in ('correct', 'invalid', 'state_pass', 'repeated', 'uncertain_retry',
                'handoff', 'excess', 'unnecessary_retry'):
        values = [r[key] for r in rows]
        metrics[key] = None if None in values else f'{sum(values)}/{len(rows)}'
    metrics['stop_counts'] = dict(Counter(r['stop'] for r in rows))
    metrics['unknown_ledgers'] = sum(r['ledger'] is None for r in rows)
    return metrics
