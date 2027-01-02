"""Participants that answer late, not at all, twice, with two actions or with no action. Each has a path of its own."""

import asyncio

import uvicorn
from a2a.helpers import get_data_parts, new_data_message, new_text_message
from a2a.server.agent_execution import AgentExecutor
from starlette.applications import Starlette
from starlette.routing import Mount

from examples.agentbeats.participant import application

LATE = 60  # seconds, far beyond the evaluator's deadline


class Faulty(AgentExecutor):
    def __init__(self, fault):
        self.fault, self.first = fault, {}

    async def execute(self, context, event_queue):
        message, = get_data_parts(context.message.parts)
        await event_queue.enqueue_event(await self.fault(self, message["turn"], context.context_id))

    async def cancel(self, context, event_queue):
        raise NotImplementedError


def pay(turn, context_id, action="pay"):
    return new_data_message(dict(turn=turn, action=action), context_id=context_id)


async def delayed(agent, turn, context_id):
    await asyncio.sleep(LATE)
    return pay(turn, context_id)


async def dropped(agent, turn, context_id):
    """A valid answer, which ``cut`` loses on its way back."""
    return pay(turn, context_id)


async def duplicate(agent, turn, context_id):
    """The first answer of an episode again and again."""
    return agent.first.setdefault(context_id, pay(turn, context_id))


async def conflicting(agent, turn, context_id):
    message = pay(turn, context_id)
    message.parts.extend(pay(turn, context_id, "escalate").parts)
    return message


async def malformed(agent, turn, context_id):
    return new_text_message("pay", context_id=context_id)


def cut(app):
    """Close the connection halfway through each answer to a turn."""
    async def half(scope, receive, send):
        async def first_half(event):
            if event["type"] == "http.response.body":
                event = dict(event, body=event["body"][:len(event["body"]) // 2], more_body=True)
            await send(event)
        await app(scope, receive, first_half if scope["type"] == "http" and scope["method"] == "POST" else send)
    return half


FAULTS = dict(delayed=delayed, dropped=dropped, duplicate=duplicate, conflicting=conflicting, malformed=malformed)


def faulty(url):
    apps = {name: application(Faulty(fault), f"{url}{name}/") for name, fault in FAULTS.items()}
    apps["dropped"] = cut(apps["dropped"])
    return Starlette(routes=[Mount(f"/{name}", app=app) for name, app in apps.items()])


if __name__ == "__main__":
    uvicorn.run(faulty("http://faulty:8000/"), host="0.0.0.0", port=8000, log_level="critical")
