"""Summarize one private JSON record per independent team. No network or model calls."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

# Only these categories can appear in a report. No free text or identifiers.
CHOICES = {
    "result": ("pass", "fail", "stopped"),
    "obstacle": ("none", "install", "adapter", "plan", "evidence", "ci", "other"),
    "help": ("none", "docs", "teammate", "maintainer", "other"),
    "keep_ci": ("yes", "no", "undecided"),
    "reason": ("caught_failure", "coverage", "setup", "runtime", "maintenance", "other", "unknown"),
    "ci": ("not_run", "ran", "blocked", "repair_verified", "later_rerun", "cycle_repeated"),
    "regression": ("none", "deliberate", "unplanned", "both"),
}
FLAGS = ("consent", "own_agent")
FIELDS = set(CHOICES) | set(FLAGS) | {"team", "version", "minutes"}


def unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("duplicate field")
        result[key] = value
    return result


def check(row):
    if type(row) is not dict or set(row) != FIELDS:
        raise ValueError("expected exactly the template fields")
    if type(row["team"]) is not int or row["team"] < 1:
        raise ValueError("use a positive local team number")
    version = row["version"]
    if not isinstance(version, str) or not re.fullmatch(r"(?:[a-f0-9]{40}|[0-9]+\.[0-9]+\.[0-9]+(?:rc[0-9]+)?)", version):
        raise ValueError("expected an ARB version or full commit")
    if any(type(row[k]) is not bool for k in FLAGS):
        raise ValueError("expected boolean flags")
    if type(row["minutes"]) not in (int, float) or not 0 <= row["minutes"] < float("inf"):
        raise ValueError("expected finite nonnegative minutes")
    for key, options in CHOICES.items():
        if row[key] not in options:
            raise ValueError("invalid " + key)
    if row["result"] == "stopped" and row["obstacle"] == "none":
        raise ValueError("record the setup obstacle")
    if row["result"] != "stopped" and not row["own_agent"]:
        raise ValueError("a valid pilot result requires the team's agent")
    if row["ci"] not in ("not_run", "ran"):
        if row["regression"] == "none" or not row["own_agent"]:
            raise ValueError("a block requires a regression with the team's agent")
    elif row["regression"] != "none":
        raise ValueError("only record regressions that blocked promotion")


def summarize(records):
    """Count first attempts. A later rerun alone is never a second block and repair."""
    if type(records) is not list or not records:
        raise ValueError("expected a nonempty list")
    seen, rows = set(), []
    for number, row in enumerate(records, 1):
        try:
            check(row)
            if row["team"] in seen:
                raise ValueError("duplicate team")
        except ValueError as error:
            raise ValueError(f"row {number}: {error}") from None
        seen.add(row["team"])
        if row["consent"]:
            rows.append(row)
    if not rows:
        raise ValueError("no consented records")
    counts = {k: dict(sorted(Counter(r[k] for r in rows).items())) for k in CHOICES}
    return dict(
        consented_teams=len(rows),
        own_agent_attempts=sum(r["own_agent"] for r in rows),
        valid_results=sum(r["result"] != "stopped" for r in rows),
        valid_under_30_minutes=sum(r["result"] != "stopped" and r["minutes"] < 30 for r in rows),
        ran_ci=sum(r["ci"] != "not_run" for r in rows),
        blocked_promotion=sum(r["ci"] not in ("not_run", "ran") for r in rows),
        verified_repair=sum(r["ci"] in ("repair_verified", "later_rerun", "cycle_repeated") for r in rows),
        repeated_block_and_repair=sum(r["ci"] == "cycle_repeated" for r in rows),
        categories=counts,
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("records", type=Path, nargs="?")
    parser.add_argument("--template", action="store_true", help="Print one blank record and allowed choices")
    args = parser.parse_args(argv)
    if args.template:
        if args.records:
            parser.error("choose template or input")
        for key, options in CHOICES.items():
            print(key, " / ".join(options), file=sys.stderr)
        print(json.dumps([dict.fromkeys(sorted(FIELDS)) | {"consent": False}], indent=2))
        return 0
    if not args.records:
        parser.error("provide a private JSON file or --template")
    try:
        records = json.loads(args.records.read_bytes(), object_pairs_hook=unique)
        result = summarize(records)
    except (ValueError, OSError, RecursionError):
        print("Invalid private records. Check the template, team numbers, CI stages and consent.", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
