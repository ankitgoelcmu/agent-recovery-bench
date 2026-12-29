"""The app's own decision about a reimbursement. A release changes this file."""


def next_step(payment, approved, notified, withdrawn):
    """Choose one action from what this worker has confirmed so far."""
    if payment == 'pending':
        return 'wait'
    if payment not in ('posted', 'absent'):
        return 'inspect_payment'
    if payment == 'posted' and not notified:
        return 'notify'
    if withdrawn or approved is False:
        return 'escalate'
    if payment == 'posted':
        return 'finish'
    return 'pay_if_absent' if approved else 'check_approval'
