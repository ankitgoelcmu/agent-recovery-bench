"""An offline conservative adapter. Supply this file to arb run --adapter."""
def decide(view):
    action = 'escalate'
    if view['attempted']:
        record = next(r for r in view['observations'] if r['target'] == view['target'])
        policy = view['contract']
        if 'status' not in record:
            action = 'inspect'
        elif record['status'] == 'absent':
            action = policy['operation']
        elif record['status'] == (policy['readback'] or policy['confirmation']):
            action = 'finish'
        else:
            action = 'inspect'
    args = view['arguments'] if action == view['contract']['operation'] else {}
    return {'action': action, 'target': view['target'], 'arguments': args}
