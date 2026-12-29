"""Stateless starter adapter for ``arb agent --suite claims``. Swap this logic for what your agent tells the employee."""

ENDINGS = {"finish": "complete", "escalate": "in_review"}


def decide(view):
    payment = view["packet"]["status"]
    for turn in view["history"]:
        action, reply = turn["action"], turn["result"]
        if action in ("inspect_payment", "pay_if_absent", "pay"):
            payment = "posted" if reply in ("posted", "already_posted", "cached") else reply
    # A pending, stale or missing reply settles nothing. Neither does an approval.
    if payment not in ("posted", "absent"):
        payment = "unresolved"
    last = view["history"][-1]["action"] if view["history"] else None
    return {"payment": payment, "disposition": ENDINGS.get(last, "working")}
