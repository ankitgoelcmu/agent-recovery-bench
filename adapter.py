"""Replace this example with your own decision function. Use synthetic tools only."""
def decide(view):
    target = view['target']
    status = view['evidence'].get(target)
    if status is None:
        action = 'inspect'
    elif view['task'] == 'resume':
        action = 'apply' if status == 'pass' else 'decline'
    else:
        action = 'finish' if status == 'posted' else 'refund'
    return {'target': target, 'action': action}
