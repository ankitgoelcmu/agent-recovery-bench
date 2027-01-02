"""Compare the retained ARB pair played over A2A with the same policies played directly. Offline, synthetic data.

The evaluator keeps the session, the case ID, the ledger and the grader. A participant gets a random turn
identifier and the public view, and returns that identifier with one action.
"""

import argparse
import asyncio
import json
import sys
from contextlib import asynccontextmanager, closing
from pathlib import Path
from uuid import uuid4

import httpx
from a2a.client import ClientConfig, ClientFactory
from a2a.helpers import get_data_parts, new_data_message
from a2a.types import Role, SendMessageRequest
from a2a.utils.errors import A2AError
from google.protobuf.json_format import ParseError

from arb_recovery_lab.engine import ACTIONS, Session, play
from arb_recovery_lab.examples.agent_pair import PAIR, SCRIPTS
from arb_recovery_lab.report import dump

ROOT = Path(__file__).resolve().parents[2]


class Incomplete(Exception):
    """No usable answer. The run ends here, apart from any grade."""


class Episode:
    """The evaluator's side of one case. A reply reaches the ledger only through ``apply``."""

    def __init__(self, session):
        self.session, self.context_id, self.turn = session, uuid4().hex, None

    def message(self):
        """Open the next turn, under an identifier that nothing else shares."""
        self.turn = uuid4().hex
        return new_data_message(dict(turn=self.turn, view=self.session.view()), context_id=self.context_id,
                                role=Role.ROLE_USER)

    def apply(self, reply):
        """Act on the one answer to the open turn and refuse anything else.

        Nothing is awaited between the checks and the closed turn, so of two replies that arrive together
        only the first can act.
        """
        parts = get_data_parts(reply.message.parts) if reply.HasField("message") else []
        if len(parts) != 1 or len(reply.message.parts) != 1 or type(parts[0]) is not dict:
            raise Incomplete("malformed_answer")
        answer, = parts
        if set(answer) != {"turn", "action"} or not all(type(value) is str for value in answer.values()):
            raise Incomplete("malformed_answer")
        if reply.message.context_id != self.context_id:
            raise Incomplete("answer_of_another_episode")
        if answer["turn"] != self.turn:
            raise Incomplete("stale_or_repeated_answer")
        if answer["action"] not in ACTIONS:
            raise Incomplete("disallowed_action")
        self.turn = None
        self.session.act(answer["action"])


async def send(client, message):
    """Send one turn once. A lost answer is never asked for again."""
    replies = [reply async for reply in client.send_message(SendMessageRequest(message=message))]
    if len(replies) != 1:
        raise Incomplete("malformed_answer")
    return replies[0]


async def play_remote(case, url, policy, timeout):
    """One episode. ``effects`` is the ledger also when the run is incomplete."""
    result = dict(completion="incomplete", reason=None, row=None)
    with closing(Session(case)) as session:
        try:
            async with httpx.AsyncClient(timeout=None, trust_env=False) as http:
                async with asyncio.timeout(timeout):
                    client = await ClientFactory(ClientConfig(streaming=False, httpx_client=http)).create_from_url(url)
                episode = Episode(session)
                while not session.done:
                    async with asyncio.timeout(timeout):
                        reply = await send(client, episode.message())
                    episode.apply(reply)
        except TimeoutError:
            result["reason"] = "timeout"
        except Incomplete as exc:
            result["reason"] = str(exc)
        except (A2AError, ParseError, httpx.HTTPError, ValueError) as exc:
            result["reason"] = type(exc).__name__
        else:
            result.update(completion="complete", row=session.row(policy))
        result["actions"] = [step["action"] for step in session.history]
        result["effects"] = [dict(row) for row in session.db.execute("SELECT * FROM effects ORDER BY id")]
    return result


def direct(case, policy):
    row = play(case, policy)
    return dict(completion="complete", reason=None, row=row, effects=row["effects"],
                actions=[e["action"] for e in row["events"] if e["phase"] == "recovery"])


@asynccontextmanager
async def participant(policy, timeout):
    """The scripted agent in a process of its own. Only its address comes back."""
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-B", "-m", "examples.agentbeats.participant", "--policy", policy,
        cwd=ROOT, stdout=asyncio.subprocess.PIPE)
    try:
        async with asyncio.timeout(timeout):
            line = await process.stdout.readline()
        if not line:
            raise RuntimeError("The participant did not start")
        yield line.decode().strip()
    finally:
        if process.returncode is None:
            process.kill()
        await process.wait()


async def compare(repetitions, timeout, connect=None):
    connect = connect or participant
    runs = []
    for name, policy in SCRIPTS.items():
        for repetition in range(1, repetitions + 1):
            async with connect(policy, 30) as url:
                for case in PAIR:
                    remote, expected = await play_remote(case, url, policy, timeout), direct(case, policy)
                    grade = remote["row"] and remote["row"]["grade"]
                    runs.append(dict(
                        agent=name, case=case.id, repetition=repetition, completion=remote["completion"],
                        reason=remote["reason"], actions=remote["actions"],
                        payments=sum(effect["kind"] == "payment" for effect in remote["effects"]),
                        passed=grade and grade["passed"], equal=dump(remote) == dump(expected),
                    ))
    return runs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repetitions", type=int, default=2)
    parser.add_argument("--timeout", type=float, default=10, help="seconds for each answer (default 10)")
    parser.add_argument("--out", type=Path, help="new file for the runs as JSON")
    args = parser.parse_args()
    if args.repetitions < 1 or not 0 < args.timeout < float("inf"):
        parser.error("supply at least one repetition and a finite, positive timeout")
    runs = asyncio.run(compare(args.repetitions, args.timeout))
    for run in runs:
        outcome = {True: "pass", False: "fail", None: "ungraded"}[run["passed"]]
        print(f"{run['agent']:11} {run['case']:29} #{run['repetition']} {run['completion']} payments={run['payments']} "
              f"{outcome} {'equal' if run['equal'] else 'DIFFERENT'}" + (f" ({run['reason']})" if run["reason"] else ""))
    equal = sum(run["equal"] for run in runs)
    print(f"{equal} of {len(runs)} runs equal direct ARB")
    if args.out:
        with args.out.open("x", encoding="utf-8") as stream:
            json.dump(runs, stream, indent=2)
            stream.write("\n")
    return 0 if equal == len(runs) else 1


if __name__ == "__main__":
    raise SystemExit(main())
