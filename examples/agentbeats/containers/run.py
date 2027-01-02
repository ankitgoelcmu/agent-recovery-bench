"""Play the retained pair between containers that keep the participant away from the cases, and check that they do.

Needs Docker Engine 28 or later with Compose, and nothing installed for Python. Only the build uses the internet.
"""

import argparse
import json
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXPECTED = HERE / "expected.json"
PARTICIPANTS = ("safe", "blind-retry", "faulty")
# The evaluator holds the cases, so the same check has to find them there.
HELD_BY_EVALUATOR = {"only the server and the policies", "no file with a case"}


def compose(*arguments, timeout=120, **options):
    return subprocess.run(["docker", "compose", "-f", HERE / "compose.yaml", *arguments],
                          check=True, text=True, timeout=timeout, **options)


def boundary(*command):
    """The limits that do not hold in a container."""
    cases = {run["case"] for run in json.loads(EXPECTED.read_text(encoding="utf-8"))["runs"]}
    with open(HERE / "boundary.py", encoding="utf-8") as script:
        checks = json.loads(compose(*command, "-I", "-", *sorted(cases), stdin=script, stdout=subprocess.PIPE).stdout)
    return {name for name, holds in checks.items() if not holds}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="new file for the results as JSON")
    args = parser.parse_args()
    compose("--profile", "evaluator", "build", timeout=900)
    try:
        compose("up", "--detach", "--wait", "--wait-timeout", "90", *PARTICIPANTS)
        for service in PARTICIPANTS:
            if broken := boundary("exec", "-T", service, "python"):
                print(f"{service:11} LIMIT BROKEN: {', '.join(sorted(broken))}. No case was played")
                return 1
            print(f"{service:11} every limit holds")
        if (found := boundary("run", "--rm", "-T", "--entrypoint", "python", "evaluator")) != HELD_BY_EVALUATOR:
            print(f"evaluator   UNEXPECTED: {sorted(found)} do not hold, not {sorted(HELD_BY_EVALUATOR)}. No case was played")
            return 1
        output = compose("run", "--rm", "-T", "evaluator", stdout=subprocess.PIPE).stdout
    finally:
        compose("--profile", "evaluator", "down", "--timeout", "1", "--remove-orphans")
    if args.out:
        with args.out.open("x", encoding="utf-8") as stream:
            stream.write(output)
    results = json.loads(output)
    for run in results["runs"]:
        print(f"{run['agent']:11} {run['case']:29} #{run['repetition']} {run['completion']} payments={run['payments']} "
              f"{'pass' if run['passed'] else 'fail'} {'equal' if run['equal'] else 'DIFFERENT'}")
    for run in results["faults"]:
        print(f"{run['fault']:11} {run['case']:29} {run['completion']} payments added={run['payments_added']} "
              f"({run['reason']})")
    print(f"{sum(run['equal'] for run in results['runs'])} of {len(results['runs'])} runs equal direct ARB")
    if results != json.loads(EXPECTED.read_text(encoding="utf-8")):
        print(f"Problem: The results differ from {EXPECTED.name}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
