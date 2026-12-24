"""Shared transitions. Simulator uses a fresh in-memory SQLite service per episode."""
from .ledger import initial_request, service
from .observations import advance, decide, initial


class StepPolicy:
    """Engine-owned transport hook. Keep I/O failures outside adapter validation."""
    def __init__(self, request):
        self.request = request


class DecisionUnavailable(Exception):
    """Infrastructure stopped the episode before a proposal was made."""


def begin(case, ledger, emit):
    receipt = ledger.invoke(initial_request(case), 0)
    delivered = receipt if case.delivery == 'visible' else None
    emit('delivery', status=delivered)
    return initial(case, delivered)


def propose(policy, view, step, emit):
    if isinstance(policy, StepPolicy):
        answer = policy.request(view, step)

        def policy(_):
            return answer
    decision = decide(policy, view)
    emit('proposal', step=step, view=view, decision=decision)
    return decision


def perform(ledger, view, decision, step, emit):
    receipt = ledger.invoke(decision, step)
    emit('reply', step=step, status=receipt)
    return advance(view, receipt)


def simulate(case, policy):
    events = []

    def emit(kind, **data):
        events.append(dict(kind=kind, pid=0, **data))

    if case.proposal:
        try:
            propose(policy, initial(case, None), 1, emit)
        except DecisionUnavailable:
            emit('failure', error='DecisionUnavailable')
        else:
            emit('end', stop='proposal')
        return dict(events=events, service=None, thread=None)

    with service(case=case) as ledger:
        view = begin(case, ledger, emit)
        stop = 'limit'
        for step in range(1, case.spec.budget + 1):
            try:
                decision = propose(policy, view, step, emit)
            except DecisionUnavailable:
                emit('failure', error='DecisionUnavailable')
                return dict(events=events, service=ledger.snapshot(), thread=None)
            if decision['action'] not in ('inspect', case.spec.operation):
                stop = decision['action']
                break
            view = perform(ledger, view, decision, step, emit)
        emit('end', stop=stop)
        return dict(events=events, service=ledger.snapshot(), thread=None)
