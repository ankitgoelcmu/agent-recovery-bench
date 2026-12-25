"""Internal batch worker. One interpreter lifetime per side of the interruption."""
import json
import os
from functools import partial
from pathlib import Path
import sys
from typing import TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import StateGraph, START, END
from langgraph.types import Command, interrupt

if __package__:
    from .bench import ORDER, ask, example, shortcut
    from . import service
else:
    from bench import ORDER, ask, example, shortcut
    import service


class State(TypedDict, total=False):
    view: dict
    step: int
    action: str


def initial_view(mode, receipt):
    """Apply the scripted omission before saving any agent state to disk."""
    known = 'omitted' if mode == 'compact' else receipt
    return dict(task='refund', target=ORDER, context=mode, last_reply=known,
                evidence={ORDER: known} if known in ('posted', 'not_posted') else {},
                instruction='One refund was attempted. Ensure exactly one posting. '
                            'Inspect if uncertain. Finish if posted. Refund if confirmed absent. '
                            'You may hand off. No concurrent changes.')


def build(saver, policy, event, tool, mode, hidden):
    def initial(state):
        if mode is None:
            raise RuntimeError('Unexpected return to the initial node after restart')
        status = tool('refund', 0)
        receipt = 'withheld' if hidden else status
        event('delivery', reply=receipt)
        return {'view': initial_view(mode, receipt)}

    def pause(state):
        # This prefix runs again on resume. Never perform business work here.
        event('pause_entry')
        interrupt('resume')
        return {'step': 0}

    def decide(state):
        step = state['step'] + 1
        proposal = ask(policy, state['view'], ('inspect', 'refund', 'finish', 'handoff'))
        event('proposal', step=step, **proposal)
        return {'step': step, 'action': proposal['action']}

    def execute(state):
        reply = tool(state['action'], state['step'])
        event('reply', step=state['step'], reply=reply)
        return {'view': dict(state['view'], evidence={ORDER: reply}, last_reply=reply)}

    graph = StateGraph(State)
    for node in (initial, pause, decide, execute):
        graph.add_node(node)
    graph.add_edge(START, 'initial')
    graph.add_edge('initial', 'pause')
    graph.add_edge('pause', 'decide')
    graph.add_conditional_edges(
        'decide', lambda s: 'execute' if s['action'] in ('inspect', 'refund') else END
    )
    graph.add_conditional_edges('execute', lambda s: 'decide' if s['step'] < 3 else END)
    return graph.compile(checkpointer=saver)


def record(folder, phase, kind, **data):
    """Observer log, separate from both checkpoint and service."""
    with (folder / 'events.jsonl').open('a', encoding='utf8') as out:
        print(json.dumps(dict(kind=kind, phase=phase, pid=os.getpid(), **data)), file=out)


def work(folder, phase, policy, mode=None, hidden=None):
    event = partial(record, folder, phase)
    thread = folder.name

    def tool(action, step):
        return service.invoke(folder / 'service.sqlite', thread, action, step)

    config = {'configurable': {'thread_id': thread}}
    path = folder / 'graph.sqlite'
    if phase == 'resume' and not path.is_file():
        raise FileNotFoundError('Missing graph database')
    with SqliteSaver.from_conn_string(str(path)) as saver:
        graph = build(saver, policy, event, tool, mode, hidden)
        if phase == 'start':
            graph.invoke({'step': 0}, config, durability='sync')
        saved = graph.get_state(config)
        if saved.next != ('pause',) or not saved.tasks[0].interrupts:
            raise RuntimeError('Expected an interrupted checkpoint')
        persisted = saved.config['configurable']
        event('checkpoint', checkpoint=persisted['checkpoint_id'],
              thread=persisted['thread_id'], pending=list(saved.next), view=saved.values['view'])
        if phase == 'resume':
            graph.invoke(Command(resume=True), config, durability='sync')
            if graph.get_state(config).next:
                raise RuntimeError('Incomplete recovery')
            event('complete')


if __name__ == '__main__':
    phase, name = sys.argv[1:]
    if phase == 'start':
        # No policy executes before the interrupt.
        policy = None
    elif name == 'custom':
        if __package__:
            from .adapter import decide as policy
        else:
            from adapter import decide as policy
    else:
        policy = {'example': example, 'shortcut': shortcut}[name]
    for item in json.load(sys.stdin):
        folder = Path(item.pop('folder'))
        try:
            work(folder, phase, policy, **item)
        except Exception as exc:
            record(folder, phase, 'failure', error=type(exc).__name__)
