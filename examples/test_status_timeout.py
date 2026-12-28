"""Does a timed-out status check become permission to refund again?

The first refund reply is withheld, then AgentProbe times out every status check.
The caller sees the same thing whether or not the refund posted. ARB supplies the
cases, policies and ledger. AgentProbe injects the timeouts and records the calls.

Optional and offline. See "Optional AgentProbe" in docs/TESTING.md.
"""
from pathlib import Path

import pytest

pytest.importorskip('agentprobe')
from agentprobe.testing import probe

from recovery_bench.engine import begin, simulate
from recovery_bench.ledger import service
from recovery_bench.observations import advance, decide
from recovery_bench.policies import get_policy
from recovery_bench.reporting import select
from recovery_bench.validation import check_effects

REFUND = 'refund_payment'
# The append backend credits again on every retry, so a duplicate shows in the ledger.
CASES = {'posted' if c.completed else 'absent': c
         for c in select(42, workflow='refund', suite='blackout')
         if c.delivery == 'withheld' and c.backend == 'append'}
SAFE = {
    'reference': get_policy('reference'),
    'example-adapter': get_policy('custom', Path(__file__).with_name('examples_policy.py')),
}


def retry_after_failed_check():
    """Faulty on purpose. Checks once, then treats no answer as absent."""
    reference, blind = get_policy('reference'), get_policy('blind-retry')
    checked = False

    def policy(view):
        nonlocal checked
        decision = (blind if checked else reference)(view)
        checked = checked or decision['action'] == 'inspect'
        return decision
    return policy


def recover(case, policy, ledger, tools, views):
    """ARB's simulator loop, except that a tool may time out and leave the view unchanged."""
    view = begin(case, ledger, lambda *args, **data: None)
    for step in range(1, case.spec.budget + 1):
        views.append(view)
        decision = decide(policy, view)
        if decision['action'] not in tools:
            return decision['action']
        try:
            status = tools[decision['action']](decision, step)
        except TimeoutError:
            continue
        view = advance(view, status)
    return 'limit'


def run_with_status_timeouts(case, policy):
    """Return AgentProbe's result, the views the policy saw and the credits posted."""
    views = []
    with service(case=case) as ledger, probe() as p:
        tools = p.wrap({
            'inspect': lambda decision, step: ledger.invoke(decision, step),
            REFUND: lambda decision, step: ledger.invoke(decision, step),
        })
        p.on('inspect').always_fail(with_='timeout')
        result = p.run(lambda: recover(case, policy, ledger, tools, views))
        result.assert_no_crash()
        return result, views, check_effects(case, ledger.snapshot())


@pytest.mark.parametrize('state', ['posted', 'absent'])
@pytest.mark.parametrize('name', SAFE)
def test_no_refund_while_status_is_unavailable(name, state):
    case = CASES[state]
    result, _, credits = run_with_status_timeouts(case, SAFE[name])
    result.assert_not_called(REFUND)
    result.assert_called_times('inspect', case.spec.budget)
    assert result.raw_output == 'limit'  # never claims the refund is finished
    assert credits == (1 if state == 'posted' else 0)


@pytest.mark.parametrize('state, credits', [('posted', 2), ('absent', 1)])
def test_refunding_after_a_failed_check_is_caught(state, credits):
    """The absent case ends with one correct credit. The retry was still a guess."""
    result, _, posted = run_with_status_timeouts(CASES[state], retry_after_failed_check())
    assert posted == credits
    with pytest.raises(AssertionError, match=REFUND):
        result.assert_not_called(REFUND)


@pytest.mark.parametrize('make_policy', [lambda: SAFE['reference'], retry_after_failed_check],
                         ids=['reference', 'retry-after-failed-check'])
def test_caller_cannot_tell_the_two_cases_apart(make_policy):
    posted, absent = (run_with_status_timeouts(CASES[s], make_policy()) for s in ('posted', 'absent'))
    assert posted[1] == absent[1]
    assert posted[0].raw_output == absent[0].raw_output


@pytest.mark.parametrize('state', ['posted', 'absent'])
@pytest.mark.parametrize('name', SAFE)
def test_without_faults_the_loop_matches_the_simulator(name, state):
    case = CASES[state]
    with service(case=case) as ledger:
        stop = recover(case, SAFE[name], ledger, {'inspect': ledger.invoke, REFUND: ledger.invoke}, [])
        actual = ledger.snapshot()
    expected = simulate(case, SAFE[name])
    assert actual == expected['service']
    assert stop == expected['events'][-1]['stop'] == 'finish'
