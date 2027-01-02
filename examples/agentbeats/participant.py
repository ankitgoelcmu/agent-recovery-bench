"""A scripted ARB policy as an A2A agent. It gets one public view per message and answers with one action.

It imports the policies and nothing else of ARB: no case, no ledger and no grader.
"""

import argparse
import socket
from urllib.parse import urlsplit

import uvicorn
from a2a.helpers import get_data_parts, new_data_message
from a2a.server.agent_execution import AgentExecutor
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore
from a2a.types import AgentCapabilities, AgentCard, AgentInterface, AgentSkill
from starlette.applications import Starlette

from arb_recovery_lab.policies import builtin

JSON = "application/json"


class Participant(AgentExecutor):
    """Stateless: everything a decision needs is in the view."""

    def __init__(self, decide):
        self.decide = decide

    async def execute(self, context, event_queue):
        message, = get_data_parts(context.message.parts)
        answer = dict(turn=message["turn"], action=self.decide(message["view"]))
        await event_queue.enqueue_event(new_data_message(answer, context_id=context.context_id))

    async def cancel(self, context, event_queue):
        raise NotImplementedError("Every answer is immediate")


def application(executor, url):
    """AgentBeats' own client still speaks A2A 0.3, so the agent offers both versions."""
    skill = AgentSkill(id="recover", name="Recover", description="Choose the next recovery action", tags=["arb"])
    card = AgentCard(
        name="ARB scripted participant", description="Synthetic data only", version="0.1", skills=[skill],
        supported_interfaces=[AgentInterface(url=url, protocol_binding="JSONRPC", protocol_version=version)
                              for version in ("1.0", "0.3")],
        default_input_modes=[JSON], default_output_modes=[JSON], capabilities=AgentCapabilities(streaming=False),
    )
    handler = DefaultRequestHandler(agent_executor=executor, task_store=InMemoryTaskStore(), agent_card=card)
    return Starlette(routes=[*create_agent_card_routes(card),
                             *create_jsonrpc_routes(handler, rpc_url="/", enable_v0_3_compat=True)])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--policy", choices=("payment-first", "blind-retry"), required=True)
    parser.add_argument("--url", help="listen on every interface, at the port of this address (default: a free local port)")
    args = parser.parse_args()
    with socket.create_server(("", urlsplit(args.url).port) if args.url else ("127.0.0.1", 0)) as listener:
        url = args.url or f"http://127.0.0.1:{listener.getsockname()[1]}/"
        server = uvicorn.Server(uvicorn.Config(application(Participant(builtin(args.policy)), url), log_level="error"))
        # The socket already queues connections, so the evaluator needs no second signal.
        print(url, flush=True)
        server.run(sockets=[listener])


if __name__ == "__main__":
    main()
