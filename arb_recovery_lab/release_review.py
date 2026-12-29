"""Create or verify a private-evidence scorecard receipt. No adapter is executed."""
import argparse
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from . import paired_suite, prs, repeat, report
from .repeat import require

SCHEMA = "arb-prs-review/1"
CODES = {"pass": 0, "fail": 1, "invalid": 2, "inconclusive": 3}


def settings(policy, plan):
    require(set(policy) == {"schema", "suite", "case", "mode", "minimum", "k"},
            "Unexpected policy fields")
    require(policy["schema"] == "arb-review-policy/1"
            and policy["suite"] == plan["suite"] == paired_suite.VERSION
            and policy["case"] == plan["case"], "Scope mismatch")
    require(policy["mode"] in ("scripted", "independent_sampled"), "Unknown sampling mode")
    require(all(type(policy[k]) is int and policy[k] > 0 for k in ("minimum", "k")),
            "Positive integers required")
    return dict(sampled=policy["mode"] == "independent_sampled",
                minimum=policy["minimum"], k=policy["k"])


def snapshot(root, target, count):
    """Replay exactly the bytes committed to the receipt. Never follow a linked trial."""
    expected = ["plan.json"] + [f"{i:06d}.json" for i in range(count)]
    extra = set(p.name for p in root.iterdir()) - set(expected)
    hashes = []
    for name in expected:
        path = root / name
        try:
            require(not path.is_symlink() and path.is_file(), "Missing or linked file")
            raw = path.read_bytes()
        except (OSError, ValueError):
            hashes.append(None)
            continue
        (target / name).write_bytes(raw)
        hashes.append(sha256(raw).hexdigest())
    if extra:
        # Let the existing scorer report the unexpected input without copying its name.
        (target / "unexpected").touch()
    return paired_suite.digest(hashes)


def rebuild(root, expected, policy, build):
    """The plan, policy and expected build come from the reviewer, never the run."""
    require(type(build) is str and build.strip() and build == expected["build"], "Wrong build")
    options = settings(policy, expected)
    schedule = repeat.schedule(expected, paired_suite.build())
    with TemporaryDirectory() as tmp:
        files = snapshot(root, Path(tmp), len(schedule))
        card = prs.evaluate(Path(tmp), expected, **options)
    # Keep free text, build identifiers, user settings and raw replies out of the receipt.
    fields = ("suite", "manifest", "runner", "grader", "plan_sha256", "scope_sha256",
              "scheduled", "counts", "requirements", "evaluation", "decision",
              "insufficient_trials", "failures", "errors", "observed_effects")
    return dict(schema=SCHEMA, scorecard_schema=card["schema"], scorecard_sha256=paired_suite.digest(card),
                build_sha256=paired_suite.digest(build), policy_sha256=paired_suite.digest(policy),
                evidence_sha256=files, **{k: card[k] for k in fields})


def review(args):
    root = args.directory.resolve(strict=True)
    require(root.is_dir() and not args.directory.is_symlink(), "Invalid evidence root")
    for path in (args.plan, args.policy, args.receipt):
        require(not path.resolve().is_relative_to(root), "Keep trusted inputs outside the run")
    if (root / "plan.json").exists():
        require(not args.plan.samefile(root / "plan.json"), "Independent plan required")
    data = rebuild(root, prs.read(args.plan), prs.read(args.policy), args.build)
    raw = (report.dump(data) + "\n").encode()
    pin = sha256(raw).hexdigest()
    if args.mode == "create":
        require(args.pin is None, "Unexpected pin")
        with args.receipt.open("xb") as out:
            out.write(raw)
    else:
        require(args.pin == pin and not args.receipt.is_symlink() and args.receipt.is_file()
                and args.receipt.read_bytes() == raw, "Review mismatch")
    print(f"{data['evaluation']} / {data['decision']} | {len(data['failures'])} failures | "
          f"{len(data['errors'])} evidence errors | sha256={pin}")
    return CODES[data["evaluation"]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("create", "verify"))
    parser.add_argument("directory", type=Path)
    for key in ("plan", "policy", "receipt"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--build", required=True)
    parser.add_argument("--pin", help="Independent SHA-256 from the original job, required for verify")
    args = parser.parse_args()
    try:
        return review(args)
    except prs.ERRORS:
        print("invalid / block | unable to verify protected inputs, evidence or receipt")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
