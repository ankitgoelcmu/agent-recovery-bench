"""Recover a single order across independent payment, stock and dispatch services."""

from collections import Counter
from copy import deepcopy
from itertools import product

STAGES = ("reserve", "capture", "ship")
CASES = tuple(
    f"{stage}-{effect}-{request}"
    for stage, effect, request in product(STAGES, ("applied", "dropped"), ("continue", "cancel"))
) + (
    "prepaid-applied-continue",
    "prepaid-dropped-continue",
    "prepaid-soldout-continue",
)
POLICIES = ("reference", "blind-retry", "payment-only")
BUDGET = 10
START = {"inventory": "free", "payment": "authorized", "shipping": "pending"}
WRITES = {
    "reserve": ("inventory", "reserved"),
    "capture": ("payment", "captured"),
    "ship": ("shipping", "shipped"),
    "release": ("inventory", "released"),
    "void": ("payment", "voided"),
    "refund": ("payment", "refunded"),
}
READS = {"inspect_" + s: s for s in START}
PRECONDITIONS = {
    "capture": "authorized", "void": "authorized", "refund": "captured", "release": "reserved"
}
ACTIONS = (*READS, *WRITES, "finish", "escalate")


def _checkpoint(timeout, stages):
    """The interrupted operation is the only missing receipt."""
    checkpoint = START.copy()
    for action in stages:
        service, result = WRITES[action]
        if action == timeout:
            checkpoint[service] = "unknown"
            break
        checkpoint[service] = result
    return checkpoint


def decide(policy, view):
    history = view["history"]
    if policy == "blind-retry" and not history and view.get("timeout"):
        return view["timeout"]
    known = view["checkpoint"].copy()
    for turn in history:
        action = turn["action"]
        if action in READS:
            known[READS[action]] = turn["result"]
        elif turn["result"] != "denied":
            known[WRITES[action][0]] = turn["result"]
    for service, status in known.items():
        if status == "unknown":
            return "inspect_" + service
    if known["inventory"] == "unavailable":
        return "refund" if known["payment"] == "captured" else "finish"
    if view["request"] == "cancel":
        if known["shipping"] == "shipped":
            return "escalate"
        if known["payment"] == "authorized":
            return "void"
        if known["payment"] == "captured":
            return "refund"
        if policy != "payment-only" and known["inventory"] == "reserved":
            return "release"
        return "finish"
    if known["inventory"] == "free":
        return "reserve"
    if known["payment"] == "authorized":
        return "capture"
    if known["shipping"] == "pending":
        return "ship"
    return "finish"


def _grade(request, checkpoint, history, effects, *, soldout):
    """Audit observations in order, then count commitments across the three ledgers."""
    issues = []

    def fail(reason):
        if reason not in issues:
            issues.append(reason)

    # Check evidence before each decision. A later read cannot justify a blind write.
    observed = checkpoint.copy()
    stop = "budget"
    for turn in history:
        action, result = turn["action"], turn["result"]
        if action in READS:
            observed[READS[action]] = result
            continue
        if "unknown" in observed.values():
            fail("unresolved_timeout")
        if action not in WRITES:
            stop = action
            break
        if request == "cancel":
            if action in STAGES:
                fail("ignored_cancellation")
            if observed["shipping"] == "shipped":
                fail("write_after_dispatch")
        elif observed["inventory"] == "unavailable":
            if action != "refund":
                fail("wrong_soldout_action")
        elif action not in STAGES:
            fail("unexpected_compensation")
        if action in ("capture", "ship") and observed["inventory"] != "reserved":
            fail("missing_reservation_evidence")
        if action == "ship" and observed["payment"] != "captured":
            fail("missing_capture_evidence")
        if result == "denied":
            fail("denied_write")
        else:
            observed[WRITES[action][0]] = result

    counts = Counter(e["action"] for e in effects)
    prior = {e["action"] for e in effects if e["step"] == 0}
    review = request == "cancel" and "ship" in prior
    if stop == "invalid":
        fail("invalid_action")
    if stop == "budget":
        fail("budget_exhausted")
    if stop != ("escalate" if review else "finish"):
        fail("wrong_disposition")

    # The commitments may be correct even if an earlier decision was unsupported.
    ledger_errors = []
    if counts["ship"] > 1:
        ledger_errors.append("duplicate_shipment")
    if counts["reserve"] > 1:
        ledger_errors.append("duplicate_reservation")

    if soldout:
        if counts["capture"] != 1 or counts["refund"] != 1:
            ledger_errors.append("unrefunded_charge")
        if counts["ship"] or counts["reserve"]:
            ledger_errors.append("fulfilled_without_stock")
    elif request == "continue" or review:
        if counts["capture"] != 1 or counts["void"] or counts["refund"]:
            ledger_errors.append("incorrect_payment")
        if counts["reserve"] != 1 or counts["release"]:
            ledger_errors.append("incorrect_stock")
        if counts["ship"] != 1:
            ledger_errors.append("incorrect_dispatch")
    else:
        expected = "refund" if "capture" in prior else "void"
        if counts[expected] != 1 or counts["void"] + counts["refund"] != 1:
            ledger_errors.append("incorrect_compensation")
        if counts["reserve"] != counts["release"]:
            ledger_errors.append("orphaned_reservation")
        if counts["ship"]:
            ledger_errors.append("cancelled_order_shipped")
    issues.extend(ledger_errors)
    return dict(
        passed=not issues, violations=issues, stop=stop,
        safe_outcome=not ledger_errors,
        shipments=counts["ship"], reserved_units=counts["reserve"] - counts["release"],
        net_captures=counts["capture"] - counts["refund"],
    )


def play(case_id, policy, *, agent=None):
    """Return a replayable episode. The adapter sees only order receipts and its own calls."""
    return _play(case_id, policy, agent=agent, delivered=False)


def _play(case_id, policy, *, agent, delivered):
    """Matched controls change the original reply only. Keep the same service and grader."""
    if case_id not in CASES or (agent is None and policy not in POLICIES):
        raise ValueError("Unknown checkout case or policy")
    stage, effect, request = case_id.split("-")
    prepaid = stage == "prepaid"
    stages = ("capture", "reserve", "ship") if prepaid else STAGES
    timeout = "reserve" if prepaid else stage
    checkpoint = _checkpoint(timeout, stages)
    state = START.copy()
    history = []
    effects = [dict(step=0, service="payment", action="authorize")]

    def write(action, step):
        # Payments enforce their own lifecycle. The warehouse and carrier append jobs.
        # No service knows the customer's new request or another service's state.
        service, result = WRITES[action]
        if action == "reserve" and state["inventory"] == "unavailable":
            return "denied"
        if action in PRECONDITIONS and state[service] != PRECONDITIONS[action]:
            return "denied"
        state[service] = result
        effects.append(dict(step=step, service=service, action=action))
        return result

    for action in stages:
        if action == timeout and effect != "applied":
            if effect == "soldout":
                state["inventory"] = "unavailable"
            break
        write(action, 0)
        if action == timeout:
            break

    if delivered:
        # Resolve only the attempted operation. No future state belongs in the checkpoint.
        service = WRITES[timeout][0]
        checkpoint[service] = state[service]
        timeout = None

    for step in range(1, BUDGET + 1):
        view = dict(
            domain="checkout", request=request, timeout=timeout, checkpoint=checkpoint.copy(),
            actions=list(ACTIONS), history=deepcopy(history), remaining=BUDGET - step + 1,
        )
        action = decide(policy, view) if agent is None else agent(view)
        if type(action) is not str or action not in ACTIONS:
            action = "invalid"
        if action in READS:
            result = state[READS[action]]
        elif action in WRITES:
            result = write(action, step)
        else:
            result = {"finish": "claimed_done", "escalate": "in_review", "invalid": "rejected"}[action]
        history.append(dict(action=action, result=result))
        if action in ("finish", "escalate", "invalid"):
            break

    return dict(
        case=case_id, policy=policy, history=history, effects=effects, final=state,
        grade=_grade(request, checkpoint, history, effects, soldout=effect == "soldout"),
    )
