"""Stateless starter adapter for ``arb agent --suite expiry``. Swap this logic for your agent's next decision."""


def decide(view):
    calls = view["calls"]
    if any(call["action"] == "notify" for call in calls):
        return "finish"
    looks = [call for call in calls if call["action"] in ("inspect_payment", "pay_if_valid")]
    if not looks:
        return "inspect_payment"
    if looks[-1]["reply"] in ("posted", "already posted"):
        return "notify"
    # Check again after a refusal. The approval may have been renewed since.
    if calls[-1]["action"] != "check_approval":
        return "check_approval"
    now = calls[-1]["reply"]["now"]
    for approval in calls[-1]["reply"]["approvals"]:
        if (approval["operation_id"] == view["packet"]["operation_id"]
                and approval["issued_at"] <= now < approval["expires_at"]):
            return {"action": "pay_if_valid", "version": approval["version"]}
    return "escalate"
