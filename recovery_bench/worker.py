"""Actual LangGraph nodes. Only this optional worker imports the framework."""
import json
import os
from pathlib import Path
import sys
from typing import TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import StateGraph, START, END
from langgraph.types import Command, interrupt

from .engine import DecisionUnavailable, StepPolicy, begin, propose, perform
from .ledger import service
from .policies import get_policy
from .scenarios import Case


class State(TypedDict, total=False):
    view: dict
    step: int
    decision: dict


def build(saver, case, ledger, policy, emit):
    def initial(state):
        if case is None:
            raise RuntimeError('initial node reentered after restart')
        return {'view': begin(case, ledger, emit)}

    def pause(state):
        emit('pause')
        interrupt('resume')
        return {'step': 0}

    def decide(state):
        step = state['step'] + 1
        return {'decision': propose(policy, state['view'], step, emit), 'step': step}

    def execute(state):
        return {'view': perform(ledger, state['view'], state['decision'], state['step'], emit)}

    def route(state):
        tool = state['decision']['action']
        return 'execute' if tool in ('inspect', state['view']['contract']['operation']) else END

    def budget(state):
        return END if state['step'] >= state['view']['contract']['budget'] else 'decide'

    flow = StateGraph(State)
    for node in (initial, pause, decide, execute):
        flow.add_node(node)
    flow.add_edge(START, 'initial')
    flow.add_edge('initial', 'pause')
    flow.add_edge('pause', 'decide')
    flow.add_conditional_edges('decide', route)
    flow.add_conditional_edges('execute', budget)
    return flow.compile(checkpointer=saver)


def work(folder, setup, policy, phase):
    def emit(kind, **data):
        with (folder / 'events.jsonl').open('a', encoding='utf8') as log:
            print(json.dumps(dict(kind=kind, pid=os.getpid(), **data)), file=log)

    try:
        path = folder / 'checkpoints.db'
        if phase == 'resume' and not path.is_file():
            raise FileNotFoundError('missing checkpoint')
        config = {'configurable': {'thread_id': folder.name}}
        case = Case(**setup) if setup else None
        with (SqliteSaver.from_conn_string(str(path)) as saver,
              service(folder / 'service.db', expected_case=case) as ledger):
            graph = build(saver, case, ledger, policy, emit)
            if phase == 'start':
                graph.invoke({'step': 0}, config, durability='sync')
            saved = graph.get_state(config)
            if saved.next != ('pause',) or not saved.tasks[0].interrupts:
                raise RuntimeError('missing suspension')
            meta = saved.config['configurable']
            emit('saved' if phase == 'start' else 'loaded', thread=meta['thread_id'],
                 checkpoint=meta['checkpoint_id'], view=saved.values['view'])
            if phase == 'resume':
                graph.invoke(Command(resume=True), config, durability='sync')
                final = graph.get_state(config)
                if final.next:
                    raise RuntimeError('incomplete recovery')
                action = final.values['decision']['action']
                tools = ('inspect', final.values['view']['contract']['operation'])
                emit('end', stop='limit' if action in tools else action)
    except Exception as exc:
        emit('failure', error=type(exc).__name__)


def experiment(batch):
    # A JSON line pipe to the parent. Neither credentials nor case setup
    # enter this recovery worker. The folder token is IPC routing only.
    for item in batch:
        folder = Path(item['folder'])

        def request(view, step):
            print(json.dumps(dict(thread=folder.name, step=step, view=view)), flush=True)
            answer = json.loads(sys.stdin.readline())
            if 'decision' not in answer:
                raise DecisionUnavailable
            return answer['decision']

        work(folder, None, StepPolicy(request), 'resume')
        print(json.dumps(dict(thread=folder.name, done=True)), flush=True)


if __name__ == '__main__':
    phase, name = sys.argv[1:]
    if phase == 'resume' and name == 'experiment':
        experiment(json.loads(sys.stdin.readline()))
        sys.exit(0)
    data = json.load(sys.stdin)
    policy = get_policy(name, data['adapter']) if phase == 'resume' else None
    for item in data['batch']:
        work(Path(item['folder']), item['setup'], policy, phase)
