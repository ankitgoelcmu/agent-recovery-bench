"""Create or verify a private-evidence scorecard receipt. No adapter is executed."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from . import decision, paired_suite, provenance, prs, repeat, report
from .repeat import require

SCHEMA = "arb-prs-review/1"
CODES = {"pass": 0, "fail": 1, "invalid": 2, "inconclusive": 3}


def settings(policy, plan):
    keys = {"schema", "suite", "case", "mode", "minimum", "k"}
    if policy.get("schema") == decision.POLICY:
        keys.update(("min_lower", "max_width"))
        decision.thresholds(policy)
    require(set(policy) == keys, "Unexpected policy fields")
    require(policy["schema"] in ("arb-review-policy/1", decision.POLICY)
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


def rebuild(root, expected, policy, build, measurements=None):
    """The plan, policy and expected build come from the reviewer, never the run."""
    require(type(build) is str and build.strip() and build == expected["build"], "Wrong build")
    options = settings(policy, expected)
    integrated = policy["schema"] == decision.POLICY
    require(integrated or measurements is None, "Measurements require v2")
    observations = [] if integrated else None
    schedule = repeat.schedule(expected, paired_suite.build())
    with TemporaryDirectory() as tmp:
        files = snapshot(root, Path(tmp), len(schedule))
        card = prs.evaluate(Path(tmp), expected, observations=observations, **options)
    # Keep free text, build identifiers, user settings and raw replies out of the receipt.
    fields = ("suite", "manifest", "runner", "grader", "plan_sha256", "scope_sha256",
              "scheduled", "counts", "requirements", "evaluation", "decision",
              "insufficient_trials", "failures", "errors", "observed_effects")
    receipt = dict(schema=SCHEMA, scorecard_schema=card["schema"], scorecard_sha256=paired_suite.digest(card),
                build_sha256=paired_suite.digest(build), policy_sha256=paired_suite.digest(policy),
                evidence_sha256=files, **{k: card[k] for k in fields})
    if integrated:
        receipt.update(schema=decision.SCHEMA, **decision.integrate(card, policy, observations, measurements))
    return receipt


def explain(data):
    """Render only replay-derived fields. Never print adapter or measurement inputs."""
    def slot(item):
        return f"{item['case']} {item['arm']} #{item['repeat']}"

    def examples(label, items, describe):
        for item in items[:3]:
            yield f"{label} | {describe(item)}"
        if len(items) > 3:
            yield f"{label} | {len(items) - 3} more in receipt"

    yield from examples("Evidence error", data["errors"],
                        lambda e: e if isinstance(e, str) else f"{slot(e)} | {e['reason']}")
    yield from examples("Strict failure", data["failures"],
                        lambda f: f"{slot(f)} | {', '.join(f['violations'])}")
    if data["schema"] != decision.SCHEMA:
        if data["insufficient_trials"]:
            yield "Hold reason | insufficient_trials"
        return

    if data["evaluation"] != "invalid":
        def rate(key):
            metric = data["metrics"][key]
            if not metric["denominator"]:
                return "unavailable (0 eligible)"
            return f"{metric['numerator']}/{metric['denominator']}"

        yield (f"Recovery {rate('recovery')} | Control {rate('nominal')} | "
               f"Conditional recovery {rate('conditional')}")
    if "invalid_measurements" in data["missing"]:
        yield "Evidence error | invalid_measurements"
    for name, effect in sorted(data["business_effects"].items()):
        if effect["observed"]:
            yield (f"Observed | {name} | {effect['observed']} {effect['unit']} "
                   f"({effect['measured']}/{effect['trials']} measured)")
    yield from examples("Hold reason", data["holds"], lambda h: " | ".join(h))
    d = data["diagnostics"]
    cost = "unknown" if d["cost_usd"] is None else f"{d['cost_usd']} USD"
    latency = ("unknown" if d["median_ms"] is None
               else f"median {d['median_ms']} ms, p95 {d['p95_ms']} ms")
    calls = "unknown" if d["calls_total"] is None else d["calls_total"]
    yield (f"Cost {cost} ({d['trials_measured']}/{d['trials_scheduled']} trials) | "
           f"Decision time {latency} ({d['calls_measured']}/{calls} calls)")


def review(args):
    root = args.directory.resolve(strict=True)
    require(root.is_dir() and not args.directory.is_symlink(), "Invalid evidence root")
    for path in (args.plan, args.policy, args.receipt):
        require(not path.resolve().is_relative_to(root), "Keep trusted inputs outside the run")
    if (root / "plan.json").exists():
        require(not args.plan.samefile(root / "plan.json"), "Independent plan required")
    measured = None
    if args.measurements is not None:
        require(not args.measurements.resolve().is_relative_to(root), "Independent measurements required")
        measured = prs.read(args.measurements)
    data = rebuild(root, prs.read(args.plan), prs.read(args.policy), args.build, measured)
    raw = (report.dump(data) + "\n").encode()
    pin = sha256(raw).hexdigest()
    if args.mode == "create":
        require(args.pin is None, "Unexpected pin")
        with args.receipt.open("xb") as out:
            out.write(raw)
    else:
        require(args.pin == pin and not args.receipt.is_symlink() and args.receipt.is_file()
                and args.receipt.read_bytes() == raw, "Review mismatch")
        if args.require_origin is not None and data["evaluation"] != "invalid":
            if not provenance.verify(args, pin, root):
                print("origin unverified / block | unable to authenticate artifact and receipt")
                return 4
            print("origin verified | signed artifact and receipt")
    if data["schema"] == decision.SCHEMA:
        print(f"{data['scheduled']} scheduled | {len(data['blockers'])} blocker reasons | "
              f"{len(data['missing'])} evidence gaps | {len(data['holds'])} hold reasons")
    print(f"{data['evaluation']} / {data['decision']} | {len(data['failures'])} failures | "
          f"{len(data['errors'])} evidence errors | sha256={pin}")
    if args.explain:
        for line in explain(data):
            print(line)
    return CODES[data["evaluation"]]


def main():
    parser = prs.ReleaseParser(description=__doc__)
    parser.add_argument("mode", choices=("create", "verify"))
    parser.add_argument("directory", type=Path)
    for key in ("plan", "policy", "receipt"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--build", required=True)
    parser.add_argument("--measurements", type=Path, help="Optional trusted v2 diagnostic inputs")
    parser.add_argument("--pin", help="Independent SHA-256 from the original job, required for verify")
    parser.add_argument("--explain", action="store_true",
                        help="Show replayed case reasons and available v2 metrics after creation or verification")
    provenance.arguments(parser, verify=True)
    args = parser.parse_args()
    origin = (args.require_origin, args.issuer_key, args.issuer, args.repository,
              args.revision, args.artifact)
    if any(x is not None for x in origin) and (args.mode != "verify" or not all(origin)):
        parser.error("Origin verification requires all inputs and verify mode")
    try:
        return review(args)
    except prs.ERRORS:
        print("invalid / block | unable to verify protected inputs, evidence or receipt")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
