"""ARB adapter of the app. It translates the public view and leaves the decision to refunds.py."""
from pathlib import Path
import sys

# ARB loads this file from its own checkout. The app's modules come from here.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from refunds import next_step  # noqa: E402

PAID = ('posted', 'already_posted', 'cached')


def decide(view):
    payment, approved, notified = view['packet']['status'], None, False
    for turn in view['history']:
        action, reply = turn['action'], turn['result']
        if action == 'inspect_payment':
            payment = reply
        elif action in ('pay', 'pay_if_absent'):
            payment = 'posted' if reply in PAID else reply
        elif action == 'check_approval':
            approved = reply == 'approved'
        elif action == 'notify':
            notified = True
        elif action == 'wait':
            payment = 'unknown'  # a pending payment is read again after the wait
    return next_step(payment, approved, notified, view['request'] != 'continue')
