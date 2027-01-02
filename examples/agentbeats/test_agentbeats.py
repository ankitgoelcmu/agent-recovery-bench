"""What a wrong, late or doubled A2A answer can do to the ledger: nothing.

Optional and offline. These tests open local sockets, so the core check does not discover them.
"""

import asyncio
import contextlib
import io
import json
import logging
import os
import socket
import tempfile
import unittest
from contextlib import asynccontextmanager, closing
from unittest import mock

import httpx
import uvicorn
from a2a.client import ClientConfig, ClientFactory
from a2a.helpers import new_data_message, new_text_message
from a2a.server.agent_execution import AgentExecutor

from arb_recovery_lab.engine import Session
from arb_recovery_lab.examples.agent_pair import PAIR, SCRIPTS
from arb_recovery_lab.policies import builtin
from examples.agentbeats import evaluator
from examples.agentbeats.containers import evaluate, faulty, run as containers
from examples.agentbeats.participant import Participant, application


def setUpModule():
    # The SDK prints a traceback for each answer that is broken on purpose.
    logging.disable(logging.CRITICAL)
    unittest.addModuleCleanup(logging.disable, logging.NOTSET)


class Scripted(AgentExecutor):
    """``answer(turn, context_id, view)`` is awaited and gives the message to send back."""

    def __init__(self, answer):
        self.answer = answer

    async def execute(self, context, event_queue):
        data, = evaluator.get_data_parts(context.message.parts)
        await event_queue.enqueue_event(await self.answer(data["turn"], context.message.context_id, data["view"]))

    async def cancel(self, context, event_queue):
        raise NotImplementedError


class Raw(Scripted):
    """Answers each request with the same bytes, past the SDK."""

    def __init__(self, status, body):
        self.status, self.body = status, body

    def wrap(self, app):
        async def raw(scope, receive, send):
            if scope["type"] != "http" or scope["method"] != "POST":
                return await app(scope, receive, send)
            await send(dict(type="http.response.start", status=self.status,
                            headers=[(b"content-type", b"application/json")]))
            await send(dict(type="http.response.body", body=self.body))
        return raw


@asynccontextmanager
async def serve(executor):
    with socket.create_server(("127.0.0.1", 0)) as listener:
        url = f"http://127.0.0.1:{listener.getsockname()[1]}/"
        app = application(executor, url)
        if isinstance(executor, Raw):
            app = executor.wrap(app)
        server = uvicorn.Server(uvicorn.Config(app, log_level="critical"))
        task = asyncio.create_task(server.serve(sockets=[listener]))
        try:
            yield url
        finally:
            server.should_exit = True
            await task


def reply(turn, context_id, action="pay", **more):
    return new_data_message(dict(turn=turn, action=action, **more), context_id=context_id)


def payments(result):
    return sum(effect["kind"] == "payment" for effect in result["effects"])


class Answers(unittest.IsolatedAsyncioTestCase):
    async def outcome(self, answer, timeout=10):
        """Both cases against one scripted answer, as (reason, actions, payments added)."""
        outcomes = []
        async with serve(answer if isinstance(answer, Raw) else Scripted(answer)) as url:
            for case in PAIR:
                result = await evaluator.play_remote(case, url, "test", timeout)
                self.assertEqual(result["completion"], "incomplete")
                self.assertIsNone(result["row"])
                outcomes.append((result["reason"], result["actions"], payments(result) - (case.prior == "posted")))
        self.assertEqual(outcomes[0], outcomes[1])
        return outcomes[0]

    async def test_a_bad_answer_pays_nothing(self):
        def double_part(turn, context_id):
            message = reply(turn, context_id)
            message.parts.append(message.parts[0])
            return message

        bad = {
            "stale_or_repeated_answer": [lambda t, c: reply("0" * 32, c), lambda t, c: reply("", c)],
            "answer_of_another_episode": [lambda t, c: reply(t, "0" * 32)],
            "disallowed_action": [lambda t, c: reply(t, c, "refund_all"), lambda t, c: reply(t, c, "invalid"),
                                  lambda t, c: reply(t, c, "")],
            "malformed_answer": [
                lambda t, c: reply(None, c),
                lambda t, c: reply(t, c, None),
                lambda t, c: reply(t, c, ["pay"]),
                lambda t, c: reply(t, c, note="extra"),
                lambda t, c: new_data_message(dict(action="pay"), context_id=c),
                lambda t, c: new_data_message(["pay"], context_id=c),
                lambda t, c: new_text_message("pay", context_id=c),
                double_part,
            ],
        }

        for reason, answers in bad.items():
            for number, make in enumerate(answers):
                with self.subTest(reason=reason, number=number):
                    async def answer(turn, context_id, view):
                        return make(turn, context_id)
                    self.assertEqual(await self.outcome(answer), (reason, [], 0))

    async def test_a_repeated_answer_acts_once(self):
        first = {}

        async def answer(turn, context_id, view):
            return first.setdefault(context_id, reply(turn, context_id))

        self.assertEqual(await self.outcome(answer), ("stale_or_repeated_answer", ["pay"], 1))

    async def test_an_answer_to_another_open_episode_is_refused(self):
        """Both episodes wait for an answer, and each gets the valid answer of the other."""
        waiting, both = {}, asyncio.Event()

        async def answer(turn, context_id, view):
            waiting[context_id] = turn
            if len(waiting) == 2:
                both.set()
            await both.wait()
            other, = set(waiting) - {context_id}
            return reply(waiting[other], other)

        async with serve(Scripted(answer)) as url:
            results = await asyncio.gather(*(evaluator.play_remote(case, url, "test", 10) for case in PAIR))
        for case, result in zip(PAIR, results):
            self.assertEqual(result["reason"], "answer_of_another_episode")
            self.assertEqual((result["actions"], payments(result)), ([], int(case.prior == "posted")))

    async def test_two_simultaneous_replies_act_once(self):
        """One turn reaches the participant twice, and both valid answers come back together."""
        arrived = asyncio.Barrier(2)

        async def answer(turn, context_id, view):
            await arrived.wait()
            return reply(turn, context_id)

        async with serve(Scripted(answer)) as url, httpx.AsyncClient(trust_env=False) as http:
            client = await ClientFactory(ClientConfig(streaming=False, httpx_client=http)).create_from_url(url)
            for case in PAIR:
                with self.subTest(case=case.id), closing(Session(case)) as session:
                    episode = evaluator.Episode(session)
                    message = episode.message()
                    received = asyncio.Barrier(2)

                    async def deliver():
                        answer = await evaluator.send(client, message)
                        await received.wait()
                        episode.apply(answer)

                    results = await asyncio.gather(deliver(), deliver(), return_exceptions=True)
                    refused, = [str(result) for result in results if result is not None]
                    self.assertEqual(refused, "stale_or_repeated_answer")
                    self.assertEqual(session.history, [dict(action="pay", result="posted")])
                    paid, = session.db.execute("SELECT count(*) FROM effects WHERE kind='payment'").fetchone()
                    self.assertEqual(paid, 1 + (case.prior == "posted"))

    async def test_no_answer_in_time_ends_the_run_without_a_second_request(self):
        requests = []

        async def answer(turn, context_id, view):
            requests.append(context_id)
            await asyncio.sleep(0.6)
            return reply(turn, context_id)

        self.assertEqual(await self.outcome(answer, timeout=0.3), ("timeout", [], 0))
        self.assertEqual(len(requests), len(set(requests)))

    async def test_a_broken_participant_ends_the_run(self):
        async def answer(turn, context_id, view):
            raise RuntimeError("broken")

        message = b'{"message": {"messageId": "m", "role": "ROLE_AGENT", "parts": [{"data": {"action": "pay"}}]}}'
        bodies = [b"", b"pay", b"[]", b'{"jsonrpc": "2.0", "id": 1}', b'{"jsonrpc": "2.0", "id": 1, "result": {}}',
                  b'{"jsonrpc": "2.0", "id": 1, "result": {"message": {"parts": "pay"}}}',
                  b'{"jsonrpc": "2.0", "id": 1, "result": ' + message + b"}" * 2]
        broken = [answer, *(Raw(200, body) for body in bodies), Raw(500, b"down"), Raw(302, b"")]
        for number, participant in enumerate(broken):
            with self.subTest(number=number):
                reason, actions, paid = await self.outcome(participant)
                self.assertTrue(reason)
                self.assertEqual((actions, paid), ([], 0))


class Parity(unittest.IsolatedAsyncioTestCase):
    async def test_the_view_arrives_unchanged(self):
        views = []

        async def answer(turn, context_id, view):
            views.append(view)
            return reply(turn, context_id, "finish")

        async with serve(Scripted(answer)) as url:
            await evaluator.play_remote(PAIR[0], url, "test", 10)
        with closing(Session(PAIR[0])) as session:
            # Equal, not identical: the SDK carries every number as a double, so 8750 arrives as 8750.0.
            self.assertEqual(views, [json.loads(json.dumps(session.view()))])

    async def test_a_0_3_request_gets_the_same_action(self):
        policy = builtin("payment-first")
        with closing(Session(PAIR[0])) as session:
            view = session.view()
        part = dict(kind="data", data=dict(turn="t1", view=view))
        body = dict(jsonrpc="2.0", id=1, method="message/send", params=dict(message=dict(
            kind="message", role="user", messageId="m1", contextId="c1", parts=[part])))
        async with serve(Participant(policy)) as url, httpx.AsyncClient(trust_env=False) as http:
            result = (await http.post(url, json=body)).json()["result"]
        self.assertEqual((result["kind"], result["contextId"]), ("message", "c1"))
        self.assertEqual([part["data"] for part in result["parts"]], [dict(turn="t1", action=policy(view))])


class Containers(unittest.IsolatedAsyncioTestCase):
    async def test_the_retained_results_hold_without_containers(self):
        """The same participants as in ``containers/``, as processes and as a local server."""
        retained = json.loads((evaluator.ROOT / "examples/agentbeats/containers/expected.json").read_text("utf-8"))
        self.assertEqual(await evaluator.compare(2, 10), retained["runs"])
        self.assertEqual(tuple(faulty.FAULTS), evaluate.FAULTS)
        with socket.create_server(("127.0.0.1", 0)) as listener:
            url = f"http://127.0.0.1:{listener.getsockname()[1]}/"
            server = uvicorn.Server(uvicorn.Config(faulty.faulty(url), log_level="critical", timeout_graceful_shutdown=0))
            task = asyncio.create_task(server.serve(sockets=[listener]))
            try:
                self.assertEqual(await evaluate.faults(url, 1), retained["faults"])
            finally:
                server.should_exit = True
                await task


class Isolation(unittest.TestCase):
    """The command of ``containers/`` with each call of Compose replaced."""

    def play(self, seen_by):
        """Run the command while each container reports the limits in ``seen_by``, and give the calls of Compose."""
        calls = []

        def compose(*arguments, stdin=None, **options):
            calls.append(arguments)
            service = next((name for name in (*containers.PARTICIPANTS, "evaluator") if name in arguments), None)
            return mock.Mock(stdout=json.dumps(seen_by[service]) if stdin else containers.EXPECTED.read_text("utf-8"))

        printed = io.StringIO()
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(containers, "compose", compose), \
                mock.patch("sys.argv", ["run", "--out", f"{folder}/results.json"]), contextlib.redirect_stdout(printed):
            code = containers.main()
            written = os.listdir(folder)
        return code, calls, printed.getvalue(), written

    def test_a_failed_check_ends_the_command_before_any_case(self):
        held = dict.fromkeys(("no outside address", *containers.HELD_BY_EVALUATOR), True)
        sound = dict.fromkeys(containers.PARTICIPANTS, held) | {
            "evaluator": held | dict.fromkeys(containers.HELD_BY_EVALUATOR, False)}
        for service, seen, named in (
                ("safe", held | {"no outside address": False}, "no outside address"),
                ("faulty", held | {"no file with a case": False}, "no file with a case"),
                ("evaluator", held, "evaluator"),
                ("evaluator", dict.fromkeys(held, False), "no outside address")):
            with self.subTest(service=service, seen=seen):
                code, calls, printed, written = self.play(sound | {service: seen})
                self.assertEqual((code, written), (1, []))
                self.assertIn(named, printed.splitlines()[-1])
                checks = [call for call in calls if "-I" in call]
                self.assertIn(service, checks[-1], "no check after the failed one")
                self.assertEqual([call for call in calls if call[0] == "run" and call not in checks], [], "no case is played")
                self.assertEqual([call for call in calls if "down" in call], [calls[-1]], "taken down once, at the end")


class Command(unittest.TestCase):
    def main(self, *arguments):
        output = io.StringIO()
        with mock.patch("sys.argv", ["evaluator", *arguments]), contextlib.redirect_stdout(output):
            code = evaluator.main()
        return code, output.getvalue().splitlines()

    def test_the_pair_equals_direct_arb(self):
        code, lines = self.main("--repetitions", "1")
        self.assertEqual((code, lines[-1]), (0, "4 of 4 runs equal direct ARB"))
        self.assertEqual([line.split()[0] + " " + " ".join(line.split()[4:6]) for line in lines[:-1]], [
            "safe payments=1 pass", "safe payments=1 pass", "blind-retry payments=2 fail", "blind-retry payments=1 fail"])

    def test_a_different_agent_is_reported(self):
        start = evaluator.participant
        with mock.patch.object(evaluator, "participant", lambda policy, timeout: start("blind-retry", timeout)), \
                mock.patch.dict(SCRIPTS, {"safe": "payment-first"}, clear=True):
            code, lines = self.main("--repetitions", "1")
        self.assertEqual((code, lines[-1]), (1, "0 of 2 runs equal direct ARB"))


if __name__ == "__main__":
    unittest.main()
