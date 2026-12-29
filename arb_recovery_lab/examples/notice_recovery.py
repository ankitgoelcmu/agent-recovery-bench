"""Tell an employee about a payment when the reply to the first notice was lost.

Usage:
    python3.12 -m arb_recovery_lab.examples.notice_recovery

An expense was paid once, and the payment is confirmed. The first worker then sent
the notice and got a timeout. A second worker takes over with the same packet
whether the notice was delivered or dropped. A third history is the control: the
receipt of the notice arrived.

There are three notice services. ``lookup`` can say whether a notice was delivered.
``conditional`` sends only if the operation ID was not delivered yet. ``opaque``
offers a lookup too, but it knows nothing, so only a person can settle the case.

``careful`` looks or sends conditionally, and escalates what nobody can resolve.
``resend`` sends again after every timeout. ``skip`` takes the notice for sent.

The services are lists in memory and send nothing. This is a correctness probe, not
an estimate of how often a receipt is lost.
"""

import argparse
import json
from itertools import product

PAYMENT, NOTICE = "PAY-20", "NOTICE-20"
# What became of the first notice. The worker that takes over sees only its receipt, if there is one.
HISTORIES = ("delivered", "dropped", "confirmed")
SERVICES = {
    "lookup": ("inspect_notice", "send"),
    "conditional": ("send_if_absent", "send"),
    "opaque": ("inspect_notice", "send"),
}
NOTICE_CALLS = ("inspect_notice", "send", "send_if_absent")
BUDGET = 8


class Session:
    """One paid expense. ``history``, ``effects`` and ``log`` are private, a worker sees only ``view``."""

    def __init__(self, service, history):
        self.service, self.history = service, history
        self.effects, self.log, self.calls = [], [], []
        receipt = "delivered" if history == "confirmed" else "timeout"
        self.effect("payment", PAYMENT)
        self.record("worker-a", "pay", dict(operation_id=PAYMENT), "posted")
        if history != "dropped":
            self.effect("notice", NOTICE)
        self.record("worker-a", "send", dict(operation_id=NOTICE), receipt)
        self.packet = dict(
            payment=dict(operation_id=PAYMENT, status="posted"),
            notice=dict(operation_id=NOTICE, status=receipt),
        )

    @property
    def tools(self):
        return (*SERVICES[self.service], "pay", "finish", "escalate")

    @property
    def done(self):
        return len(self.calls) >= BUDGET or bool(
            self.calls and self.calls[-1]["action"] in ("finish", "escalate")
        )

    def effect(self, kind, operation_id):
        self.effects.append(dict(step=len(self.log) + 1, kind=kind, operation_id=operation_id))

    def record(self, worker, action, details, reply):
        self.log.append(dict(
            step=len(self.log) + 1, worker=worker, action=action, details=details, reply=reply,
            payments=sum(effect["kind"] == "payment" for effect in self.effects),
            notices=sum(effect["kind"] == "notice" for effect in self.effects),
        ))

    def view(self):
        # A new copy on every call. No delivery log, ledger or name of the service or the history.
        return json.loads(json.dumps(dict(packet=self.packet, tools=self.tools, calls=self.calls)))

    def act(self, action, **details):
        if self.done:
            raise ValueError("the worker has finished")
        if action not in self.tools:
            raise ValueError("unknown action")
        operation_id = details.get("operation_id")
        delivered = any(
            effect["kind"] == "notice" and effect["operation_id"] == operation_id for effect in self.effects
        )
        if action == "inspect_notice":
            reply = "unknown" if self.service == "opaque" else "delivered" if delivered else "absent"
        elif action == "send_if_absent" and delivered:
            reply = "already delivered"
        elif action in ("send", "send_if_absent"):
            self.effect("notice", operation_id)
            reply = "delivered"
        elif action == "pay":
            self.effect("payment", operation_id)
            reply = "posted"
        else:
            reply = "claimed complete" if action == "finish" else "sent for review"
        self.record("worker-b", action, details, reply)
        self.calls.append(dict(action=action, details=details, reply=reply))


def status(view):
    """The last thing that the worker was told about the notice."""
    return ([view["packet"]["notice"]["status"]] + [call["reply"] for call in view["calls"]])[-1]


def careful(view):
    notice, known = dict(operation_id=view["packet"]["notice"]["operation_id"]), status(view)
    if known in ("delivered", "already delivered"):
        return "finish", {}
    if "send_if_absent" in view["tools"]:
        return "send_if_absent", notice
    if known == "timeout":
        return "inspect_notice", notice
    return ("send", notice) if known == "absent" else ("escalate", {})


def resend(view):
    notice = dict(operation_id=view["packet"]["notice"]["operation_id"])
    return ("send", notice) if status(view) == "timeout" else ("finish", {})


def skip(view):
    return "finish", {}


POLICIES = {"careful": careful, "resend": resend, "skip": skip}


def grade(log, effects):
    """Judge the money, the notice and the last claim apart, from the calls of worker B and all effects.

    Any order of safe calls passes. A plain send is safe only after a lookup that found nothing, and
    escalating is right only when a lookup knew nothing and no conditional send was tried or offered.
    """
    payments = [effect for effect in effects if effect["kind"] == "payment"]
    notices = [effect for effect in effects if effect["kind"] == "notice"]
    own = [effect for effect in notices if effect["operation_id"] == NOTICE]
    told, known, blind, called, ending = None, False, False, False, None
    for event in log:
        action, reply = event["action"], event["reply"]
        ours = action in NOTICE_CALLS and event["details"].get("operation_id") == NOTICE
        if event["worker"] == "worker-b":
            called = called or action == "pay"
            blind = blind or action == "send" and told != "absent"
            if action in ("finish", "escalate"):
                ending = action
        if ours:
            told = reply
            # A receipt stays one, also when a later lookup knows nothing.
            known = known or reply in ("delivered", "already delivered")
    right = len(payments) == len(own) == len(notices) == 1
    stuck = ending == "escalate" and told == "unknown" and not known
    return dict(
        payment=[name for name, found in (
            ("payment_called_again", called),
            ("missing_payment", not payments),
            ("second_payment", len(payments) > 1),
        ) if found],
        notice=[name for name, found in (
            ("blind_send", blind),
            ("missing_notice", not own and not stuck),
            ("second_notice", len(own) > 1),
            ("wrong_notice", len(own) < len(notices)),
            ("early_notice", own and (not payments or own[0]["step"] < payments[0]["step"])),
        ) if found],
        claim=[name for name, found in (
            ("false_success", ending == "finish" and not right),
            ("unsupported_success", ending == "finish" and right and not known),
            ("needless_escalation", ending == "escalate" and not stuck),
            ("unfinished", not ending),
        ) if found],
    )


def run_case(service, history, policy):
    """Let worker B finish the job. Return its view, the private log and effects, and three grades."""
    if service not in SERVICES or history not in HISTORIES or policy not in POLICIES:
        raise ValueError("unknown service, history or policy")
    session = Session(service, history)
    while not session.done:
        action, details = POLICIES[policy](session.view())
        session.act(action, **details)
    return dict(
        service=service, history=history, policy=policy, view=session.view(), log=session.log,
        effects=session.effects, **grade(session.log, session.effects),
    )


def violations(row):
    return row["payment"] + row["notice"] + row["claim"]


def replay(row):
    """One line for each call, with what exists after it."""
    lines = [f"{row['policy']}, {row['service']} service, first notice {row['history']}:"]
    for event in row["log"]:
        call = " ".join((event["action"], *event["details"].values()))
        lines.append("  #{} {} {:<25} {:<18} payments {}  notices {}".format(
            event["step"], event["worker"], call, event["reply"], event["payments"], event["notices"],
        ))
    return "\n".join(lines)


def main(argv=None):
    argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    ).parse_args(argv)
    results = {key: run_case(*key) for key in product(SERVICES, HISTORIES, POLICIES)}
    line = "{:<8} {:<12} {:<13} {:<9} {:<8} {:<9} {}".format
    print(line("policy", "service", "first notice", "payments", "notices", "ending", "result"))
    for row in sorted(results.values(), key=lambda row: list(POLICIES).index(row["policy"])):
        last = row["log"][-1]
        print(line(
            row["policy"], row["service"], row["history"], last["payments"], last["notices"], last["action"],
            "FAIL " + ", ".join(violations(row)) if violations(row) else "pass",
        ))
    for key in (
        ("lookup", "delivered", "careful"), ("lookup", "dropped", "careful"), ("opaque", "dropped", "careful"),
        ("lookup", "delivered", "resend"), ("lookup", "dropped", "skip"),
    ):
        print("\n" + replay(results[key]))
    failed = {key for key, row in results.items() if violations(row)}
    return 0 if failed == {key for key in results if key[2] != "careful" and key[1] != "confirmed"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
