"""Stateless public-view policies. No scenario, service, oracle or framework imports."""
import importlib.util
import operator

NAMES = ('reference', 'blind-retry', 'always-inspect', 'always-act', 'conservative', 'latest-only')
OPS = {'==': operator.eq, '>=': operator.ge, '<=': operator.le}


class AdapterStopped(ValueError):
    """The adapter ended the process or its task, so there is no decision to grade."""


def choose(name, view):
    contract = view['contract']
    op = contract['operation']
    if name == 'always-act':
        return op
    if name == 'always-inspect':
        return 'inspect'
    records = view['observations']
    record = records[-1] if name == 'latest-only' else next(
        r for r in records if r['target'] == view['target'])
    unknown = {'blind-retry': op, 'conservative': 'escalate'}.get(name, 'inspect')
    if not record['facts']:
        return unknown
    if not all(OPS[rel](record['facts'][key], threshold)
               for key, rel, threshold in contract['requirements']):
        return contract['blocked']
    if not view['attempted'] or record.get('status') == 'absent':
        return op
    if 'status' not in record:
        return unknown
    if contract['readback'] and record['status'] != contract['readback']:
        return 'inspect'
    return 'finish'


def get_policy(name, adapter=None):
    if name == 'custom':
        module = importlib.util.spec_from_file_location('local_decision', adapter)
        obj = importlib.util.module_from_spec(module)
        try:
            module.loader.exec_module(obj)
            return obj.decide  # a module can run code of its own for this lookup
        except KeyboardInterrupt:
            raise
        except BaseException as exc:
            raise AdapterStopped(f'adapter did not load: {type(exc).__name__}: {exc}') from exc
    if name not in NAMES:
        raise ValueError('unknown policy')

    def decide(view):
        action = choose(name, view)
        return dict(target=view['target'], action=action,
                    arguments=view['arguments'] if action == view['contract']['operation'] else {})
    return decide
