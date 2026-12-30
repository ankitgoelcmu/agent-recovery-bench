"""Offline rc3 review. A trusted job must independently retain the manifest digest."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from recovery_bench import gate
from recovery_bench.validation import decode, require


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(data):
    return sha256(data).hexdigest()


def read(path):
    require(path.is_file() and not path.is_symlink(), "invalid input")
    data = path.read_bytes()
    value = decode(data.decode("utf8"))
    canonical(value)
    return data, value


def rebuild(directory, expected, plan_path):
    """Trust the job identity, simulator policy and plan supplied outside the evidence."""
    require(set(expected) == {"revision", "run", "attempt", "policy"}, "identity")
    require(re.fullmatch("[0-9a-f]{40}", expected["revision"])
            and all(re.fullmatch("[1-9][0-9]*", expected[k]) for k in ("run", "attempt"))
            and expected["policy"] in ("reference", "blind-retry"), "identity")
    _, plan = read(plan_path)
    require(type(plan) is dict and "schema" not in plan, "rc3 only")
    data, report = read(directory / "report.json")
    code, summary = gate.check(plan, report)
    require(code in (0, 1) and summary["policy"] == expected["policy"], "verification")
    return dict(schema="arb-demo-manifest/1", job_sha256=digest(canonical(expected)),
                policy=expected["policy"], plan_sha256=digest(canonical(plan)),
                versions=plan["versions"], report_sha256=digest(data),
                verdict=summary["verdict"], failed=sorted(summary["failed"]))


def review(directory, expected, plan_path, manifest, pin=None):
    try:
        current = rebuild(directory, expected, plan_path)
        encoded = canonical(current)
        seal = digest(encoded)
        if pin is None:
            with manifest.open("xb") as out:
                out.write(encoded)
        else:
            raw, _ = read(manifest)
            require(raw == encoded and seal == pin, "mismatch")
        return int(current["verdict"] == "fail"), dict(
            verdict=current["verdict"], failed=current["failed"], sha256=seal)
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError,
            OSError, RecursionError, AssertionError):
        return 2, dict(verdict="invalid", reason="invalid_or_unverified_evidence")


class ReviewParser(argparse.ArgumentParser):
    def error(self, message):
        # argparse may include private paths and unexpected values in message.
        self.exit(2, "Invalid manifest arguments. Use --help for usage.\n")


class Once(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest) is not None:
            parser.error("duplicate argument")
        setattr(namespace, self.dest, values)


if __name__ == "__main__":
    # A verification command must never exit successfully just by showing help.
    parser = ReviewParser(description=__doc__, allow_abbrev=False,
                          add_help=sys.argv[1:] in (["-h"], ["--help"]))
    parser.add_argument("mode", choices=("create", "verify"))
    for field in ("revision", "run", "attempt", "policy"):
        parser.add_argument("--" + field, action=Once, required=True)
    for field in ("directory", "plan", "manifest"):
        parser.add_argument("--" + field, action=Once, required=True, type=Path)
    parser.add_argument("--pin", action=Once)
    args = parser.parse_args()
    if (args.mode == "verify") != (args.pin is not None):
        parser.error("supply --pin only for verify")
    job = {k: vars(args)[k] for k in ("revision", "run", "attempt", "policy")}
    status, result = review(args.directory, job, args.plan, args.manifest, args.pin)
    print(canonical(result).decode())
    raise SystemExit(status)
