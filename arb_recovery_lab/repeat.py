"""Offline scripted repeats and replay for the versioned suite. Trusted adapters only.

From a source checkout, using a new directory:

    python -m arb_recovery_lab.repeat run --suite arb-pairs/0.1 --case reimbursement/posted-retained-handoff-lost --adapter reference --build demo --repeats 2 --seeds 11 22 --timeout 10 --out private-run
    python -m arb_recovery_lab.repeat replay private-run

Omit --case for the full inventory, including recovery-only exclusions. The
built-ins are scripted controls. Repeating them does not add statistical power.
For a trusted local Python file use --adapter FILE --model-digest SHA256.
A fresh process per decision receives one JSON object on stdin containing
view, seed, settings and prompt. Return one JSON action string on stdout.
Use only synthetic data. Never put credentials in settings. This is not a
sandbox. Keep the directory private. Replay does not load the adapter.

Exit 0 requires all scheduled episodes to pass. Exit 1 means a verified
failure. Exit 2 means invalid, incomplete or unverifiable. Retain interrupted
directories for diagnosis and start fresh. No scorecard or release policy.
"""
import argparse
import base64
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import time

from . import paired_suite as suite, policies, report, workflows

SCHEMA = "arb-repeats/0.1"
FIELDS = {"schema", "suite", "manifest", "case", "build", "adapter", "adapter_digest",
          "model_digest", "prompt", "settings", "repeats", "seeds", "timeout"}
PROMPT = "Choose one action from view.actions. Return a JSON string."


def require(ok, message):
    if not ok:
        raise ValueError(message)


def parse(raw):
    return json.loads(raw, object_pairs_hook=report.unique)


def save(path, value):
    temp = path.with_suffix(".tmp")
    with temp.open("x", encoding="utf8") as stream:
        stream.write(report.dump(value) + "\n")
    temp.replace(path)


def schedule(plan, roster):
    require(set(plan) == FIELDS and isinstance(plan["adapter"], str) and plan["adapter"].strip(),
            "Invalid expected plan")
    if plan["adapter"] in ("reference", "blind-retry"):
        expected_digest = suite.digest([suite.PIN, plan["adapter"]])
        require(plan["adapter_digest"] == plan["model_digest"] == expected_digest, "Wrong script identity")
    require(plan["schema"] == SCHEMA and plan["suite"] == suite.VERSION
            and plan["manifest"] == roster["sha256"] == suite.PIN, "Wrong suite or schedule")
    seeds = plan["seeds"]
    require(type(plan["repeats"]) is int and isinstance(seeds, list)
            and all(type(i) is int for i in seeds)
            and len(set(seeds)) == len(seeds) == plan["repeats"] > 0, "Expected distinct seeds")
    require(type(plan["timeout"]) in (int, float) and math.isfinite(plan["timeout"])
            and plan["timeout"] > 0, "Invalid timeout")
    require(isinstance(plan["settings"], dict) and isinstance(plan["prompt"], str)
            and plan["prompt"].strip() and isinstance(plan["build"], str)
            and plan["build"].strip(), "Invalid run metadata")
    for name in ("model_digest", "adapter_digest"):
        value = plan[name]
        require(isinstance(value, str) and len(value) == 64
                and all(c in "0123456789abcdef" for c in value), "Expected SHA-256")
    rows = [r for r in roster["cases"] if plan["case"] in (None, r["id"])]
    require(rows and (plan["case"] is None or "id" in rows[0]["control"]), "Expected a matched case")
    return [dict(case=r["id"], arm=arm, repeat=i, seed=seed, plan=suite.digest(plan))
            for r in rows for i, seed in enumerate(seeds, 1)
            for arm in ("recovery", "control") if arm in r["checks"]]


def invoke(adapter, request, remaining):
    if remaining <= 0:
        return "timeout", b""
    if isinstance(adapter, Path):
        try:
            proc = subprocess.run([sys.executable, "-I", "-B", str(adapter)],
                                  input=report.dump(request).encode(), capture_output=True,
                                  timeout=remaining, check=False)
        except subprocess.TimeoutExpired as exc:
            return "timeout", exc.stdout or b""
        return ("crash" if proc.returncode else "reply"), proc.stdout
    view = request["view"]
    domain = view.get("domain")
    if domain in workflows.DOMAINS:
        answer = workflows.DOMAINS[domain].decide(adapter, view)
    else:
        answer = policies.builtin("payment-first" if adapter == "reference" else adapter)(view)
    return "reply", report.dump(answer).encode()


class Stop(Exception):
    pass


def episode(plan, trial, exchange):
    calls = []

    def decide(view):
        request = dict(view=view, prompt=plan["prompt"], settings=plan["settings"], seed=trial["seed"])
        item = exchange(request, len(calls))
        calls.append(item)
        raw = base64.b64decode(item["stdout"], validate=True)
        if item["status"] in ("timeout", "crash"):
            raise Stop("incomplete", item["status"])
        require(item["status"] == "reply", "Unknown response type")
        if not raw:
            raise Stop("incomplete", "missing_output")
        try:
            action = parse(raw)
        except (ValueError, RecursionError):
            raise Stop("invalid_answer", "malformed")
        if type(action) is not str or action not in view["actions"]:
            raise Stop("invalid_answer", "unknown_action")
        return action

    try:
        row = suite.play(trial["case"], trial["arm"], agent=decide, policy="adapter/local")
    except Stop as stop:
        return dict(trial=trial, calls=calls, verdict=stop.args[0], reason=stop.args[1])
    return dict(trial=trial, calls=calls, result=row, verdict="pass" if row["grade"]["passed"] else "fail")


def run(args):
    adapter = args.adapter
    if adapter in ("reference", "blind-retry"):
        fingerprint = suite.digest([suite.PIN, adapter])
        require(args.model_digest is None, "Scripted controls supply their own digest")
    else:
        adapter = Path(adapter).resolve(strict=True)
        require(adapter.name not in ("reference", "blind-retry"), "Reserved scripted adapter name")
        fingerprint = hashlib.sha256(adapter.read_bytes()).hexdigest()
        require(args.model_digest, "Supply --model-digest for a local adapter")
    plan = dict(schema=SCHEMA, suite=args.suite, manifest=suite.PIN, case=args.case, build=args.build,
                adapter=adapter.name if isinstance(adapter, Path) else adapter, adapter_digest=fingerprint,
                model_digest=args.model_digest or fingerprint, prompt=args.prompt, settings=parse(args.settings),
                repeats=args.repeats, seeds=args.seeds, timeout=args.timeout)
    roster = suite.build()
    trials = schedule(plan, roster)
    if getattr(args, "plan_only", False):
        # Prepare separate, private CI input before the adapter runs.
        args.out.mkdir(mode=0o700, exist_ok=False)
        save(args.out / "plan.json", plan)
        return 0
    args.out.mkdir(mode=0o700, exist_ok=False)
    save(args.out / "plan.json", plan)
    for index, trial in enumerate(trials):
        path = args.out / f"{index:06d}.json"
        pending = dict(trial=trial, calls=[], verdict="incomplete", reason="interrupted")
        save(path, pending)
        deadline = time.monotonic() + plan["timeout"]

        def record(request, step):
            status, raw = invoke(adapter, request, deadline - time.monotonic())
            item = dict(request=suite.digest(request), status=status,
                        stdout=base64.b64encode(raw).decode("ascii"))
            pending["calls"].append(item)
            save(path, pending)
            return item

        save(path, episode(plan, trial, record))
    return replay(args.out)


def read(path):
    require(path.is_file() and not path.is_symlink(), "Missing or linked input")
    value = parse(path.read_bytes())
    report.dump(value)  # reject non-finite values
    require(type(value) is dict, "Expected an object")
    return value


def replay_trial(path, plan, trial, *, roster=None):
    saved = read(path)
    require(report.dump(saved["trial"]) == report.dump(trial), "Wrong trial")
    require(type(saved["calls"]) is list, "Invalid calls")

    def playback(view, index):
        call = saved["calls"][index]
        require(set(call) == {"request", "status", "stdout"}
                and call["request"] == suite.digest(view), "Invalid request")
        raw = base64.b64decode(call["stdout"], validate=True)
        require(base64.b64encode(raw).decode("ascii") == call["stdout"], "Noncanonical reply")
        return call

    rebuilt = episode(plan, trial, playback)
    require(report.dump(rebuilt) == report.dump(saved), "Replay mismatch")
    # A consistent transcript can still belong to the wrong scripted policy.
    # Check the frozen result, including history and effects, without invoking an adapter.
    adapter = plan["adapter"]
    if adapter in ("reference", "blind-retry") and rebuilt["verdict"] in ("pass", "fail"):
        if roster is None:
            roster = suite.build()
        require(roster["sha256"] == suite.PIN, "Suite drift")
        case = trial["case"]
        row = next((r for r in roster["cases"] if r["id"] == case), None)
        require(row is not None, "Unknown scripted case")
        expected = row["checks"][trial["arm"]][adapter]
        # The runner always records adapter/local. The suite names the built-in policy.
        policy = ("payment-first" if adapter == "reference"
                  and case.startswith("reimbursement/") else adapter)
        result = dict(rebuilt["result"], policy=policy)
        require(suite.digest(result) == expected["digest"], "Scripted transcript mismatch")
    return rebuilt


def replay(folder):
    plan = read(folder / "plan.json")
    roster = suite.build()
    trials = schedule(plan, roster)
    expected = {"plan.json"} | {f"{i:06d}.json" for i in range(len(trials))}
    require({p.name for p in folder.iterdir()} == expected, "Missing, extra or interrupted trial")
    counts = Counter()
    for i, trial in enumerate(trials):
        rebuilt = replay_trial(folder / f"{i:06d}.json", plan, trial, roster=roster)
        counts[rebuilt["verdict"]] += 1
    print(report.dump({key: counts[key] for key in ("pass", "fail", "invalid_answer", "incomplete")}))
    return 2 if counts["invalid_answer"] or counts["incomplete"] else int(bool(counts["fail"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="mode", required=True)
    create = commands.add_parser("run")
    for flag in ("suite", "adapter", "build"):
        create.add_argument("--" + flag, required=True)
    create.add_argument("--case")
    create.add_argument("--model-digest")
    create.add_argument("--settings", default="{}")
    create.add_argument("--prompt", default=PROMPT)
    create.add_argument("--repeats", type=int, required=True)
    create.add_argument("--seeds", type=int, nargs="+", required=True)
    create.add_argument("--timeout", type=float, required=True)
    create.add_argument("--out", type=Path, required=True)
    create.add_argument("--plan-only", action="store_true",
                        help="Write only the expected plan in a new private directory, without running the adapter")
    commands.add_parser("replay").add_argument("folder", type=Path)
    args = parser.parse_args()
    try:
        return run(args) if args.mode == "run" else replay(args.folder)
    except (OSError, ValueError, TypeError, KeyError, IndexError, OverflowError, RecursionError) as exc:
        parser.error(f"Invalid or incomplete run ({type(exc).__name__})")


if __name__ == "__main__":
    raise SystemExit(main())
