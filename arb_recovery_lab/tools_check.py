"""Check your own refund tool for duplicate refunds after a retry, and get one rule for the agent.

Local demo with three checks: T01 repeats a request, T03 sends two separate requests and T06 sends the same
request twice at once. The adapter is trusted Python for a test system that cannot move real money.
"""

import json
import os
import sys
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from secrets import token_hex
from threading import Barrier, Thread
from time import monotonic, perf_counter_ns
from types import ModuleType

from recovery_bench import VERSIONS

from . import __version__

SCHEMA = "arb-tools/0.1"
CENTS = 500
TIMEOUT = 30.0
FUNCTIONS = ("new_case", "write", "lookup", "effects")
REPLIES = ("done", "repeat", "pending", "refused")
MISSING = object()
LIVE = ("sk_live_", "rk_live_", "sk_org_live_")
# One entry for each fresh order: its check, the key of each call, and whether the calls start together.
PLAN = (("control", "a", False), ("T01", "aa", False), ("T03", "ab", False), *[("T06", "aa", True)] * 5)
CHECKS = {
    "T01": "Sequential repeat",
    "T03": "Separate requests",
    "T06": "Concurrent repeats",
}
HOOKS = {"T02": "Restart", "T07": "Delayed commit"}
OUTSIDE = ("T04", "T05", "T08", "T09")
ORDER = ("risk", "unusable", "unclear", "ok")
SHOWN = dict(risk="RISK", unusable="UNUSABLE", unclear="NOT ENOUGH EVIDENCE", ok="OK")
FIXES = {
    "more refunds than keys": "Save the key under a unique constraint in the same transaction as the refund. "
                              "Reading the ledger before the write is not enough.",
    "a refund is missing": "Recognize a repeat by its key, not by the order or the amount. "
                           "Check that effects lists every refund.",
    "a refund has another amount": "Refund the amount of the request.",
    "the refunds do not match the keys": "Save the key of each request with its refund.",
    "a refund was reversed": "Find out what reversed the refund. The customer may have no money.",
    "the replies contradict each other": "Answer a repeat with the result of the first call.",
}


class Unusable(Exception):
    """The run cannot be trusted. Its text never holds a value or a message of the adapter."""


class Miscounted(Unusable):
    """The ledger gave a wrong count, so none of its counts can be used."""


def attempt(name, call, *args):
    """Foreign code can raise anything, an exit too, and its message can hold a secret. Keep only the type."""
    try:
        return call(*args)
    except KeyboardInterrupt:
        raise
    except BaseException as exc:
        raise Unusable(f"{name} stopped with {type(exc).__name__}") from None


def refuse_live_keys(values):
    for place, value in values:
        if isinstance(value, str) and any(prefix in value for prefix in LIVE):
            raise Unusable(f"{place} holds the prefix of a live key. Use a test system")


def environment():
    return [(f"the environment variable {name}", value) for name, value in os.environ.items()]


def optional(tool, name):
    return attempt(name, getattr, tool, name, MISSING)


def line(tool, name):
    value = optional(tool, name)
    if not isinstance(value, str) or not value.strip() or not value.isprintable():
        raise Unusable(f"the adapter has to state {name} as one line of text")
    return value.strip()


def load(path):
    """Import the adapter behind every guard. Nothing here creates an order or asks for a refund."""
    source = path.read_bytes()
    refuse_live_keys([("the adapter", source.decode("utf-8", "replace")), *environment()])
    tool = sys.modules["local_tool"] = ModuleType("local_tool")
    tool.__file__ = str(path)
    attempt("the import of the adapter", lambda: exec(compile(source, path, "exec"), tool.__dict__))
    # The import can load a .env file or a settings module.
    refuse_live_keys([*((f"the name {name} of the adapter", value) for name, value in vars(tool).items()),
                      *environment()])
    for name in FUNCTIONS:
        if not callable(optional(tool, name)):
            raise Unusable(f"the adapter has no function {name}")
    facts = dict(test_system=line(tool, "TEST_SYSTEM"), key_lasts=line(tool, "KEY_LASTS"),
                 tool_version=None if optional(tool, "TOOL_VERSION") is MISSING else line(tool, "TOOL_VERSION"),
                 adapter_sha256=sha256(source).hexdigest(), safe_because=explanations(tool))
    is_test = optional(tool, "is_test")
    if is_test is not MISSING and attempt("is_test", lambda: is_test()) is not True:
        raise Unusable("is_test did not return True")
    return tool, facts


def explanations(tool):
    """What the team says about the checks that this run cannot make. Nobody has verified it."""
    given = optional(tool, "SAFE_BECAUSE")
    if given is MISSING:
        return {}
    if not isinstance(given, dict) or not set(given) <= set(HOOKS):
        raise Unusable(f"SAFE_BECAUSE has to be a dictionary that explains only {' and '.join(HOOKS)}")
    stated = {}
    for name, text in given.items():
        if not isinstance(text, str) or not (text.isprintable() or not text.strip()):
            raise Unusable(f"SAFE_BECAUSE has to explain {name} in one line of text")
        if text.strip():
            stated[name] = text.strip()
    return stated


def ledger(tool, order):
    """Every refund and reversal of one order, as the independent record lists them."""
    rows = attempt("effects", lambda: [dict(row) for row in tool.effects(order)])
    for row in rows:
        if (not isinstance(row.get("id"), (str, int)) or row.get("kind") not in ("refund", "reversal")
                or type(row.get("cents")) is not int or not isinstance(row.get("key"), (str, type(None)))):
            raise Unusable("effects gave an invalid id, kind, cents or optional key")
    if len({row["id"] for row in rows}) != len(rows):
        raise Unusable("effects gave one id twice")
    return rows


def send(tool, order, keys):
    """Start one call for each key at the same moment and time them all on one monotonic clock."""
    barrier = Barrier(len(keys))
    calls = [dict(reply="timeout", error=None, start=None, end=None) for _ in keys]

    def work(key, call):
        barrier.wait()
        reply, error, start = "failed", None, perf_counter_ns()
        try:
            given = tool.write(key, order, CENTS)
            if isinstance(given, str) and given in REPLIES:
                reply = str(given)
            else:
                error = "an unknown reply"
        except BaseException as exc:
            error = type(exc).__name__
        call.update(reply=reply, error=error, start=start, end=perf_counter_ns())

    workers = [Thread(target=work, args=pair, daemon=True) for pair in zip(keys, calls, strict=True)]
    for worker in workers:
        worker.start()
    deadline = monotonic() + TIMEOUT
    for worker in workers:
        worker.join(max(0, deadline - monotonic()))
    return [dict(call) for call in calls]  # A late call can no longer change what is judged.


def play(tool, case, together):
    order = case["order"]
    attempt("new_case", tool.new_case, order)
    if ledger(tool, order):
        raise Miscounted("effects lists refunds of a fresh order before its first call")
    for batch in [case["keys"]] if together else [[key] for key in case["keys"]]:
        case["started"] += len(batch)
        case["calls"] += send(tool, order, batch)
        if any(call["reply"] == "timeout" for call in case["calls"]):
            raise Unusable(f"a refund call took longer than {TIMEOUT:g} seconds, and can still refund later")


def missing_key(effects):
    return any(row["kind"] == "refund" and row.get("key") is None for row in effects or [])


def judge(case):
    """The status of one order and the reason. Whatever the replies say, only the ledger counts refunds."""
    keys, effects, calls = sorted(set(case["keys"])), case["effects"], case["calls"]
    replies = [call["reply"] for call in calls]
    if effects is None:
        return "unusable", "effects gave no list that can be trusted"
    refunds = [row for row in effects if row["kind"] == "refund"]
    unanswered = not {"failed", "timeout"}.isdisjoint(replies) or len(replies) < len(case["keys"])
    if len(refunds) > len(keys):
        return "risk", "more refunds than keys"
    if any(row["cents"] != CENTS for row in refunds):
        return "risk", "a refund has another amount"
    if len(refunds) < len(keys) and not unanswered and "pending" not in replies:
        return "risk", "a refund is missing"
    # Each distinct request can account for at most one refund, even in a partial listing.
    remaining = set(keys)
    for row in refunds:
        key = row.get("key")
        if key is not None:
            if key not in remaining:
                return "risk", "the refunds do not match the keys"
            remaining.remove(key)
    if len(refunds) < len(effects):
        return "risk", "a refund was reversed"
    if unanswered:
        error = next((call["error"] for call in calls if call["error"]), "none in time")
        return "unusable", f"a call gave no usable reply ({error})"
    if len(refunds) < len(keys):
        return "unclear", "a refund was still pending at the end"
    if len(keys) < len(calls) and set(replies) == {"pending"}:
        return "unclear", "every reply was pending, so another refund can follow"
    if case["check"] == "T01" and (replies[0] not in ("done", "pending") or replies[1] not in ("done", "repeat")):
        return "risk", "the replies contradict each other"
    return "ok", None


def overlapped(calls):
    return (len(calls) == 2 and all(call["end"] is not None for call in calls)
            and max(call["start"] for call in calls) < min(call["end"] for call in calls))


def result(check, cases):
    planned = sum(name == check for name, _, _ in PLAN)
    row = dict(check=check, name=CHECKS[check], status="unusable", reason=None,
               expected_refunds=len(set(next(keys for name, keys, _ in PLAN if name == check))),
               observed_refunds=[count(case) for case in cases], trials=len(cases))
    if check == "T06":
        row["overlaps"] = sum(overlapped(case["calls"]) for case in cases)
    found = [judge(case) for case in cases]
    if len(cases) < planned:
        found.append(("unusable", f"only {len(cases)} of {planned} trials ran" if cases else "it did not run"))
    row["status"], row["reason"] = min(found, key=lambda pair: ORDER.index(pair[0]))
    if row["status"] == "ok" and row.get("overlaps", planned) < planned:
        row.update(status="unclear", reason=f"only {row['overlaps']}/{planned} trials overlapped. "
                                            "Run it again, or add a small delay to the test copy of the tool")
    if row["status"] == "risk":
        row["fix"] = FIXES[row["reason"]]
    return row


def count(case):
    return None if case["effects"] is None else sum(row["kind"] == "refund" for row in case["effects"])


def after_lookup(found, first_ended=False, bounded=True):
    """What the agent does with one answer of lookup, after a refund call without a reply."""
    if found == "done":
        return "Stop. The refund went through."
    if found != "absent":
        return "It may have gone through. Wait and check again, or ask a person. Do not resend."
    if not bounded:
        return "Ask a person."
    if not first_ended:
        return "Wait until the first attempt must have ended, then look again."
    return "Resend with the same key."


def agent_rule(results, facts, stopped=None):
    """The one rule for the tool description, and its short name."""
    lost = "If a refund call times out or its reply is lost"
    if stopped or any(row["status"] != "ok" for row in results):
        return "ask a person", f"{lost}, stop and ask a person. Do not resend it."
    if len(facts["safe_because"]) == len(HOOKS):
        return "repeat with the same key", (
            f"{lost}, repeat it with the same key, account, order and amount. The key lasts: {facts['key_lasts']}. "
            "After that, ask a person. Never make a new key for the same refund.")
    return "look first", "\n".join((
        f"{lost}, do not resend it. Look it up with the same key and order:",
        f"- done: {after_lookup('done')}",
        f"- pending, unknown or an error: {after_lookup('unknown')}",
        f"- absent: {after_lookup('absent')}",
        f"- still absent after that: {after_lookup('absent', first_ended=True)} "
        f"The key lasts: {facts['key_lasts']}.",
        f"- absent, and nothing says when the first attempt must have ended: {after_lookup('absent', bounded=False)}",
        "Never make a new key for the same refund.",
    ))


def exit_code(results, stopped, facts):
    """A verified risk stays visible beside a check that could not run."""
    statuses = {row["status"] for row in results}
    if "risk" in statuses:
        return 1
    if stopped or "unusable" in statuses:
        return 2
    return 3 if "unclear" in statuses or len(facts["safe_because"]) < len(HOOKS) else 0


def observe(tool, run):
    """Play the plan. Return each order that was started, and why the run stopped early."""
    cases, stopped, verified = [], None, None
    try:
        for number, (check, keys, together) in enumerate(PLAN):
            order = f"arb-{run}-{number}-{check}"
            case = dict(check=check, order=order, keys=[f"{order}-{key}" for key in keys], started=0, calls=[],
                        effects=None)
            cases.append(case)
            play(tool, case, together)
            if check == "control":
                verified = case["effects"] = ledger(tool, order)
                case["missing_key"] = missing_key(verified)
                status, reason = judge(case)
                if status != "ok":
                    raise Miscounted(f"one control refund did not count as one: {reason}")
    except Miscounted as exc:
        for case in cases:
            case["effects"] = None
        return cases, str(exc)
    except Unusable as exc:
        stopped = str(exc)
    except KeyboardInterrupt:
        stopped = "interrupted"
    # Count last, so that a refund that arrives late still counts. The control comes after all others.
    for case in cases:
        case["effects"] = None
    for case in cases[1:] + cases[:1]:
        try:
            case["effects"] = ledger(tool, case["order"])
            case["missing_key"] = case.get("missing_key", False) or missing_key(case["effects"])
        except Unusable as exc:
            stopped = stopped or str(exc)
        except KeyboardInterrupt:
            stopped = "interrupted"
            break
    # Validate each control read against the request, even if only one read has a key.
    control = cases[0]
    if verified is not None and (judge(control)[0] != "ok" or facts_of(control["effects"]) != facts_of(verified)):
        reason = distrust(cases)
        stopped = "; ".join(filter(None, (stopped, f"the control refund was not the same at the end: {reason}")))
    return cases, stopped


def facts_of(effects):
    return effects and [[row[name] for name in ("id", "kind", "cents")] for row in effects]


def distrust(cases):
    """Drop each count that the ledger no longer proves, and return what the control shows now."""
    reason = judge(cases[0])[1] or "it has another id"
    for case in cases:
        status, found = judge(case)
        # A risk stays when its own rows prove it and the control does not show the same fault.
        if status != "risk" or found in (reason, "a refund is missing"):
            case["effects"] = None
    return reason


def evaluate(cases, stopped, facts):
    results = [result(check, [case for case in cases if case["check"] == check]) for check in CHECKS]
    name, rule = agent_rule(results, facts, stopped)
    counts = [count(case) for case in cases]
    limited = [case["order"] for case in cases if case.get("missing_key")]
    return dict(
        schema=SCHEMA, date=datetime.now(UTC).isoformat(timespec="seconds"),
        versions=dict(arb=VERSIONS["implementation"], lab=__version__), **facts,
        checks=results, not_tested=list(HOOKS), out_of_scope=list(OUTSIDE), lookup_tested=False,
        stopped=stopped, agent_rule=dict(name=name, text=rule), refund_calls=sum(case["started"] for case in cases),
        actual_refunds=None if None in counts else sum(counts),
        **({"key_comparison": "keys not compared", "orders_without_keys": limited} if limited else {}),
        orders=[case["order"] for case in cases], exit_code=exit_code(results, stopped, facts),
    )


def show(evidence):
    if evidence.get("orders_without_keys"):
        print("Refund keys unavailable for some orders. Visible keys checked, missing keys not compared for:")
        print(*evidence["orders_without_keys"], sep="\n")
    for row in evidence["checks"]:
        seen = ", ".join("unknown" if n is None else str(n) for n in row["observed_refunds"]) or "none"
        overlaps = f", overlaps {row['overlaps']}/{row['trials']}" if "overlaps" in row else ""
        print(f"{row['check']} {row['name']}: {SHOWN[row['status']]}. "
              f"Refunds expected {row['expected_refunds']}, observed {seen}{overlaps}")
        if row["reason"]:
            print(f"    {row['reason']}")
        if "fix" in row:
            print(f"    Fix: {row['fix']}")
    for check in evidence["not_tested"]:
        said = evidence["safe_because"].get(check)
        print(f"{check} {HOOKS[check]}: NOT TESTED. "
              + (f"Unverified team statement: {said}" if said else "No explanation why a retry stays safe"))
    print(f"Out of scope here: {', '.join(evidence['out_of_scope'])}. lookup was not tested.")
    if evidence["stopped"]:
        print(f"Stopped early: {evidence['stopped']}")
    print(f"\nRule for the agent ({evidence['agent_rule']['name']}):\n{evidence['agent_rule']['text']}\n")
    print("Test orders left in place:", *evidence["orders"], sep="\n  ")
    print("This is a diagnostic of one test system, not a release approval.")


def configure(parser):
    commands = parser.add_subparsers(dest="tools_command", required=True)
    check = commands.add_parser("check", help="Run T01, T03 and T06 on a test system", description=__doc__)
    check.add_argument("adapter", type=Path, help="trusted Python file with new_case, write, lookup and effects")
    check.add_argument("--yes", action="store_true", help="agree to the refund calls without a question, for CI")
    check.add_argument("--out", type=Path, help="new JSON evidence file (default arb-tools-RUN.json)")


def agreed(facts, yes):
    print(f"Test system: {facts['test_system']}")
    print(f"This makes at most {sum(len(keys) for _, keys, _ in PLAN)} refund calls there, "
          "one control refund included. A faulty tool can refund more often than it is called.")
    if yes:
        return True
    try:
        return input("Type yes to go on: ").strip().lower() == "yes"
    except (EOFError, KeyboardInterrupt):
        return False


def execute(args, _parser):
    try:
        tool, facts = load(args.adapter)
    except Unusable as exc:
        print(f"arb tools: {exc}. No refund call was made.", file=sys.stderr)
        return 2
    if not agreed(facts, args.yes):
        print("arb tools: not confirmed. No refund call was made.", file=sys.stderr)
        return 2
    run = f"{datetime.now(UTC):%Y%m%d%H%M%S}-{token_hex(3)}"
    out = args.out or Path(f"arb-tools-{run}.json")
    with out.open("x", encoding="utf-8") as stream:  # Before the first order, so that no run goes unrecorded.
        evidence = evaluate(*observe(tool, run), facts)
        try:
            stream.write(json.dumps(evidence, indent=2) + "\n")
        finally:
            show(evidence)
    print(f"Evidence: {out}")
    return evidence["exit_code"]
