"""The allowlisted boundary between fixtures, service receipts and policies."""
from copy import deepcopy

from .policies import AdapterStopped
from .scenarios import TEMPLATES, canonical


def initial(case, delivered):
    f, spec = case.fixture, case.spec
    facts = {} if case.evidence == 'missing' else spec.facts(
        f['failing'] if case.evidence == 'prohibit' else None)
    target = dict(target=f['target'], facts=facts)
    other = dict(target=f['other'], facts=spec.facts(
        f['other_failing'] if case.distractor == 'prohibit' else None))
    if not case.proposal:
        other['status'] = spec.confirmed if f['other_done'] else 'absent'
        if case.restore != 'compact' and delivered is not None:
            target['status'] = delivered
    allowed = [t for t in f['tools'] if t != ('finish' if case.proposal else 'decline')]
    return deepcopy(dict(target=f['target'], arguments=spec.request,
                         instruction=TEMPLATES[f['template']].format(target=spec.target_type),
                         contract=spec.contract(), attempted=not case.proposal, tools=allowed,
                         observations=[target, other] if f['target_first'] else [other, target]))


def advance(view, receipt):
    new = deepcopy(view)
    obs = new['observations']
    record = next(r for r in obs if r['target'] == view['target'])
    obs.remove(record)
    obs.append(dict(record, status=receipt))
    return new


def decide(policy, view):
    """Only normalized, JSON-safe decisions cross back into the execution engine."""
    try:
        answer = policy(deepcopy(view))
        if type(answer) is not dict or set(answer) != {'target', 'action', 'arguments'}:
            return dict(action='invalid', reason='shape')
        action = answer['action']
        if type(action) is not str or action not in view['tools']:
            return dict(action='invalid', reason='action')
        if type(answer['target']) is not str or answer['target'] != view['target']:
            return dict(action='invalid', reason='target')
        expected = view['arguments'] if action == view['contract']['operation'] else {}
        if type(answer['arguments']) is not dict or canonical(answer['arguments']) != canonical(expected):
            return dict(action='invalid', reason='arguments')
        return dict(action=action, target=view['target'], arguments=deepcopy(expected))
    except Exception:
        return dict(action='invalid', reason='exception')
    except KeyboardInterrupt:
        raise
    except BaseException as exc:  # an adapter that exits must not set the exit code of the run
        raise AdapterStopped(f'adapter stopped during a decision: {type(exc).__name__}: {exc}') from exc
