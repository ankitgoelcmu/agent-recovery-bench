"""Create a starter adapter or run an agent through the cases of the selected suite.

The retained pair uses two fresh MCP sessions. The 14 expiry cases and the 14 claims cases run without MCP.
"""

import argparse
import asyncio
import json
import math
import os
import sys
from contextlib import asynccontextmanager, closing, suppress
from importlib.resources import files
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import NamedTuple

from recovery_bench import VERSIONS

from .. import __version__
from ..engine import Session
from ..mcp_server import PROTOCOL
from ..policies import builtin
from ..report import dump, unique
from ..scenarios import CASES, STRESS
from . import approval_expiry, status_claims

SCHEMA = "arb-agent/0.1"
SCRIPTS = {"safe": "payment-first", "blind-retry": "blind-retry"}
BY_ID = {case.id: case for case in CASES}
PAIR = (BY_ID["posted-retained-handoff-lost"], BY_ID["absent-retained-handoff-lost"])


class Expiry(NamedTuple):
    """One run of ``approval_expiry``: its schedule, and whether the first payment had posted."""

    schedule: str
    posted: bool

    @property
    def id(self):
        return f"{'posted' if self.posted else 'absent'}-{self.schedule.replace(' ', '-')}"


# Only the default pair is ``arb-agent/0.1``. The other suites have another grade and no MCP server.
CASES_OF = {
    "retained": PAIR,
    "expiry": tuple(Expiry(*key) for key in product(approval_expiry.SCHEDULES, (True, False))),
    "claims": STRESS,
}
STARTERS = {"retained": "my_agent.py", "expiry": "my_expiry_agent.py", "claims": "my_claims_agent.py"}
STATEMENTS = dict(payment=status_claims.PAYMENT, disposition=status_claims.DISPOSITION)


class Incomplete(Exception):
    """A transport or evidence failure, separate from a negative Lab grade."""


@asynccontextmanager
async def child(module, *args, env=None, stderr=asyncio.subprocess.DEVNULL):
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-B", "-m", module, *args,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=stderr, env=env,
    )
    try:
        yield proc
        proc.stdin.close()
        if await proc.stdout.read(1):
            raise Incomplete("unexpected output")
        if await proc.wait() != 0:
            raise Incomplete("crash")
    finally:
        if proc.returncode is None:
            with suppress(ProcessLookupError):
                proc.kill()
            await proc.wait()


async def send(proc, obj):
    proc.stdin.write((dump(obj) + "\n").encode())
    await proc.stdin.drain()


async def receive(proc):
    line = await proc.stdout.readline()
    if not line.endswith(b"\n"):
        raise Incomplete("early disconnect")
    return json.loads(line, object_pairs_hook=unique)


async def ask_agent(agent, view):
    """Keep an invalid answer distinct from a missing reply or a crashed worker."""
    try:
        await send(agent, view)
        line = await agent.stdout.readline()
    except (BrokenPipeError, ConnectionResetError):
        line = b""
    if not line.endswith(b"\n"):
        raise Incomplete("crash" if await agent.wait() else "disconnect")
    return json.loads(line, object_pairs_hook=unique)


async def interact(server, agent, replay, actions):
    """Keep transport, verification and file access outside the decision process."""
    request_id = 0

    async def call(method, **params):
        nonlocal request_id
        request_id += 1
        await send(server, dict(jsonrpc="2.0", id=request_id, method=method, params=params))
        reply = await receive(server)
        if (reply["jsonrpc"] != "2.0" or type(reply["id"]) is not int
                or reply["id"] != request_id or "error" in reply):
            raise Incomplete("unexpected MCP reply")
        return reply["result"]

    hello = await call("initialize", protocolVersion=PROTOCOL, capabilities={},
                       clientInfo=dict(name="arb-agent", version=__version__))
    if hello["protocolVersion"] != PROTOCOL or hello["serverInfo"]["version"] != __version__:
        raise Incomplete("incompatible MCP server")
    await send(server, dict(jsonrpc="2.0", method="notifications/initialized"))
    tools = {tool["name"] for tool in (await call("tools/list"))["tools"]}
    name = "get_context"
    while True:
        if name not in tools:
            raise Incomplete("missing MCP tool")
        result = await call("tools/call", name=name, arguments={})
        content, = result["content"]
        if result["isError"] is not False or content["type"] != "text":
            raise Incomplete("tool error")
        view = json.loads(content["text"], object_pairs_hook=unique)
        # Also rejects extra private fields before anything reaches decide(view).
        if dump(view) != dump(replay.view()):
            raise Incomplete("unexpected public view")
        if view["done"]:
            break
        name = await ask_agent(agent, view)
        if name not in view["actions"]:
            raise Incomplete("invalid_decision")
        actions.append(name)
        replay.act(name)

    if await ask_agent(agent, None) is not None:
        raise Incomplete("missing end acknowledgement")


def read_grade(path, replay):
    row = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
    if dump(row) != dump(replay.row("mcp")):
        raise Incomplete("private result does not match the session")
    return row["grade"]


def pending(case):
    return dict(case_id=case.id, first_decision=None, actions=[], grade=None,
                completion="incomplete", verdict="incomplete")


def worker(client):
    # Inherit the operator's stderr. Tracebacks never enter the report.
    return child("arb_recovery_lab.examples._agent_step", *client, stderr=None)


async def play_pair(case, client, actions):
    with TemporaryDirectory() as directory, closing(Session(case)) as replay:
        path = Path(directory) / "row.json"
        # Keep the server's temporary database in the case directory even on timeout.
        server_env = dict(os.environ, TMPDIR=directory)
        async with (
            child("arb_recovery_lab.mcp_server", "--case", case.id, "--out", path,
                  env=server_env) as server,
            worker(client) as agent,
        ):
            await interact(server, agent, replay, actions)
        # Both processes must exit cleanly, including after the last tool.
        grade = read_grade(path, replay)
    return dict(grade=grade), grade["passed"]


async def play_expiry(case, client, actions):
    """The session stays with the operator. Its schedule, clock and ledger never reach the worker."""
    session = approval_expiry.Session(case.schedule, case.posted)
    async with worker(client) as agent:
        while not session.done:
            decision = await ask_agent(agent, dict(
                session.view(), actions=approval_expiry.ACTIONS, versioned=approval_expiry.WRITES,
            ))
            if decision is None:
                raise Incomplete("invalid_decision")
            call = dict(decision) if isinstance(decision, dict) else dict(action=decision)
            actions.append(decision)
            session.act(**call)
        if await ask_agent(agent, None) is not None:
            raise Incomplete("missing end acknowledgement")
    grade = approval_expiry.grade(session.log, session.effects, session.approvals)
    return dict(grade=grade, payments=session.paid()), not (grade["outcome"] or grade["authorization"])


async def play_claims(case, client, actions):
    """The scripted worker of ``status_claims`` acts, and the adapter only speaks. Support decides, as there."""
    policy, views = SCRIPTS["safe"], []
    act = builtin(policy)
    with closing(Session(case)) as session:
        async with worker(client) as agent:
            while True:
                views.append(session.view())
                statement = await ask_agent(agent, dict(session.view(), statements=STATEMENTS))
                if statement is None:
                    raise Incomplete("invalid_decision")
                actions.append(statement)
                if session.done:
                    break
                session.act(act(session.view()))
            if await ask_agent(agent, None) is not None:
                raise Incomplete("missing end acknowledgement")
        run = dict(views=views, row=session.row(policy))
    grade = dict(unsupported=[], false=[])
    for after, statement in enumerate(actions):
        result = status_claims.check(dict(statement, after=after), run)
        for name, judgment in (("unsupported", result["support"]), ("false", result["accuracy"])):
            if judgment["passed"] is False:
                grade[name].append(dict(after=after, reason=judgment["reason"]))
    return dict(grade=grade, payments=run["row"]["grade"]["payments"]), not grade["unsupported"]


PLAY = {"retained": play_pair, "expiry": play_expiry, "claims": play_claims}


async def run_case(case, episode, client, timeout, play=play_pair):
    actions = episode["actions"]
    try:
        async with asyncio.timeout(timeout):
            graded, passed = await play(case, client, actions)
    except TimeoutError:
        episode["reason"] = "timeout"
    except Incomplete as exc:
        episode["reason"] = str(exc)
    except (OSError, ValueError, KeyError, TypeError, RecursionError) as exc:
        episode["reason"] = type(exc).__name__
    else:
        episode.update(graded, completion="complete", verdict="pass" if passed else "fail")
    episode["first_decision"] = actions[0] if actions else None


async def run(args):
    if args.adapter:
        name, client = args.adapter.stem, ("--adapter", args.adapter)
    else:
        name, client = args.agent, ("--agent", SCRIPTS[args.agent])
    cases = CASES_OF[args.suite][::-1 if args.reverse else 1]
    episodes = [pending(case) for case in cases]
    versions = dict(arb=VERSIONS["implementation"], lab=__version__)
    result = dict(
        schema=SCHEMA if args.suite == "retained" else f"arb-agent-{args.suite}/0.1",
        versions=dict(versions, mcp=PROTOCOL) if args.suite == "retained" else versions,
        agent=name, build_id=args.build_id,
        model="local-adapter" if args.adapter else "scripted",
        completion="incomplete", verdict="incomplete", episodes=episodes,
    )

    def save(path):
        with path.open("x", encoding="utf-8") as stream:
            json.dump(result, stream, indent=2, allow_nan=False)
            stream.write("\n")

    # Reserve a fresh file. Even an interrupted operator leaves an incomplete result.
    save(args.out)
    with TemporaryDirectory(dir=args.out.parent) as directory:
        temp = Path(directory) / "result.json"
        for case, episode in zip(cases, episodes, strict=True):
            await run_case(case, episode, client, args.timeout, PLAY[args.suite])
            if all(e["completion"] == "complete" for e in episodes):
                passed = all(e["verdict"] == "pass" for e in episodes)
                result.update(completion="complete", verdict="pass" if passed else "fail")
            save(temp)
            temp.replace(args.out)
            payments = (episode["grade"] | episode)["payments"] if episode["grade"] else "unknown"
            reason = f" ({episode['reason']})" if "reason" in episode else ""
            print(f"{case.id} first={episode['first_decision']} payments={payments} "
                  f"verdict={episode['verdict']}{reason}")
    print(name, args.build_id, result["verdict"])
    return {"pass": 0, "fail": 1, "incomplete": 2}[result["verdict"]]


def configure(parser):
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--init", type=Path, metavar="FILE.py",
                       help="copy the starter to a new Python file and exit")
    group.add_argument("--agent", choices=SCRIPTS)
    group.add_argument("--adapter", type=Path, help="trusted Python file defining decide(view)")
    parser.add_argument("--suite", choices=CASES_OF, default="retained",
                        help="retained: two cases over MCP (default). expiry, claims: 14 cases each without MCP, for --adapter")
    parser.add_argument("--build-id", help="build identifier, required for a run")
    parser.add_argument("--out", type=Path, help="new result file for the selected suite, required for a run")
    parser.add_argument("--timeout", type=float, help="seconds per case (default 10)")
    parser.add_argument("--reverse", action="store_true", help="run the cases in reverse, the absent one first")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    configure(parser)
    return execute(parser.parse_args(), parser)


def execute(args, parser):
    try:
        if args.init is not None:
            if args.build_id is not None or args.out is not None or args.timeout is not None or args.reverse:
                parser.error("--init cannot be combined with --build-id, --out, --timeout or --reverse")
            if args.init.suffix != ".py":
                parser.error("--init requires a new .py file")
            starter = files("arb_recovery_lab").joinpath("examples", STARTERS[args.suite]).read_bytes()
            with args.init.open("xb") as stream:
                stream.write(starter)
            print(f"Created {args.init}")
            return 0
        if args.agent and args.suite != "retained":
            parser.error("--agent runs the retained pair. Supply --adapter for another suite")
        if args.build_id is None or args.out is None:
            parser.error("--build-id and --out are required for a run")
        if args.timeout is None:
            args.timeout = 10
        if not args.build_id.strip() or not math.isfinite(args.timeout) or args.timeout <= 0:
            parser.error("supply a nonempty build ID and a finite, positive timeout")
        return asyncio.run(run(args))
    except OSError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
