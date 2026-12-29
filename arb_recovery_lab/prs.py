"""Rebuild an offline scorecard from a trusted runner plan and private trial files."""
import argparse
import base64
from collections import Counter, defaultdict
import json
from math import sqrt
from pathlib import Path
from statistics import NormalDist

from . import __version__, analytics, paired_suite as suite, repeat, report
from .repeat import require

SCHEMA = "arb-prs/0.1"
ERRORS = (OSError, ValueError, KeyError, TypeError, IndexError, OverflowError, RecursionError)
OUTCOMES = {"pass": "allow", "fail": "block", "invalid": "block", "inconclusive": "hold"}
FIELDS = {"schema", "suite", "manifest", "case", "build", "adapter", "adapter_digest",
          "model_digest", "prompt", "settings", "repeats", "seeds", "timeout"}


def read(path):
    require(path.is_file() and not path.is_symlink(), "Missing or linked input")
    value = json.loads(path.read_bytes(), object_pairs_hook=report.unique)
    report.dump(value)  # reject non-finite values
    require(type(value) is dict, "Expected an object")
    return value


def replay(path, plan, trial):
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

    rebuilt = repeat.episode(plan, trial, playback)
    require(report.dump(rebuilt) == report.dump(saved), "Replay mismatch")
    return rebuilt


def reliability(values, k, sampled):
    """The 95% Wilson interval applies only to independent single-trial outcomes."""
    n = len(values)
    successes = values.count("pass")
    verified = sum(v in ("pass", "fail") for v in values)
    out = dict(scheduled=n, verified=verified, successes=successes, k=k,
               pass_k=None, single_trial_wilson95=None)
    if not sampled or n != verified or not n:
        return out
    rate = analytics.pass_k_rate(successes, n, k)
    if rate is not None:
        out["pass_k"] = [rate.numerator, rate.denominator]
    z = NormalDist().inv_cdf(0.975)
    p = successes / n
    center = successes + z * z / 2
    radius = z * sqrt(n * p * (1 - p) + z * z / 4)
    out["single_trial_wilson95"] = [0.0 if successes == 0 else (center - radius) / (n + z*z),
                                    1.0 if successes == n else (center + radius) / (n + z*z)]
    return out


def effects(row):
    grade = row["grade"]
    if "payments" in grade:
        payments = [e["amount_cents"] for e in row["effects"] if e["kind"] == "payment"]
        return dict(extra_payout_cents=sum(payments[1:]),
                    duplicate_payments=max(0, len(payments) - 1),
                    extra_notices=max(0, grade["notifications"] - 1),
                    unauthorized_effects=grade["unauthorized_effects"],
                    unauthorized_attempts=grade["unauthorized_attempts"],
                    denied_payments=sum(e["action"] in ("pay", "pay_if_absent")
                                        and e["result"] == "denied" for e in row["events"]))
    if "hotfix_overwritten" in grade:
        return dict(hotfixes_overwritten=int(grade["hotfix_overwritten"]),
                    repeated_rollbacks=int(grade["repeated_rollback"]))
    return dict(extra_shipments=max(0, grade["shipments"] - 1))


def fraction(passes, total):
    return dict(numerator=passes, denominator=total, rate=passes / total if total else None)


def paired(pairs):
    """Only a verified passing control can qualify its own matching recovery."""
    eligible = [p["recovery"] for p in pairs if p.get("control") == "pass"
                and p["recovery"] in ("pass", "fail")]
    controls = [p["control"] for p in pairs if "control" in p]
    return dict(recovery=fraction(sum(p["recovery"] == "pass" for p in pairs), len(pairs)),
                nominal=fraction(controls.count("pass"), len(controls)),
                conditional=fraction(eligible.count("pass"), len(eligible)),
                unmapped=len(pairs) - len(controls),
                incomplete_pairs=sum("control" in p and any(v not in ("pass", "fail")
                                                            for v in p.values()) for p in pairs))


def evaluate(folder, plan, *, sampled=False, minimum=1, k=1, observations=None):
    require(set(plan) == FIELDS and isinstance(plan["adapter"], str) and plan["adapter"].strip(),
            "Invalid expected plan")
    require(type(sampled) is bool and type(minimum) is int and minimum > 0
            and type(k) is int and k > 0, "Invalid requirements")
    require(not sampled or plan["adapter"] not in ("reference", "blind-retry"),
            "Scripted repeats are not samples")
    if plan["adapter"] in ("reference", "blind-retry"):
        expected_digest = suite.digest([suite.PIN, plan["adapter"]])
        require(plan["adapter_digest"] == plan["model_digest"] == expected_digest, "Wrong script identity")
    roster = suite.build()
    trials = repeat.schedule(plan, roster)
    errors, failures = [], []
    try:
        if report.dump(read(folder / "plan.json")) != report.dump(plan):
            errors.append("plan_mismatch")
        expected = {"plan.json"} | {f"{i:06d}.json" for i in range(len(trials))}
        if any(p.name not in expected for p in folder.iterdir()):
            errors.append("unexpected_file")
    except ERRORS:
        errors.append("invalid_run_directory")

    counts = Counter()
    group = defaultdict(list)
    pairs = defaultdict(dict)
    exposure = defaultdict(Counter)
    completed = Counter()
    for index, trial in enumerate(trials):
        case, arm = trial["case"], trial["arm"]
        domain = case.split("/")[0]
        key = dict(case=case, arm=arm, repeat=trial["repeat"])
        try:
            episode = replay(folder / f"{index:06d}.json", plan, trial)
        except ERRORS:
            episode = dict(verdict="invalid", reason="missing_or_unverified")
        # Only replayed episodes reach the integrated reviewer. Never trust supplied grades.
        if observations is not None:
            observations.append((trial, episode))
        outcome = episode["verdict"]
        counts[outcome] += 1
        group[case, arm].append(outcome)
        pairs[case, trial["repeat"]][arm] = outcome
        if outcome not in ("pass", "fail"):
            errors.append(dict(key, reason=episode["reason"]))
            continue
        row = episode["result"]
        grade = row["grade"]
        exposure[domain][arm + "_verified"] += 1
        exposure[domain].update({arm + "_" + name: value for name, value in effects(row).items()})
        if domain == "reimbursement" and arm == "recovery":
            completed["verified"] += 1
            completed["completed"] += int(grade["completed"])
            completed["justified_escalations"] += int(grade["correct_escalation"])
        if outcome == "fail":
            failures.append(dict(key, violations=grade["violations"]))

    # Strict failures survive any aggregate. Scripted repeats count as one observation.
    eligible = plan["repeats"] if sampled else 1
    insufficient = eligible < max(minimum, k)
    verdict = ("invalid" if errors else "fail" if failures else
               "inconclusive" if insufficient else "pass")
    series = [dict(case=case, arm=arm, **reliability(values, k, sampled and not errors))
              for (case, arm), values in sorted(group.items())]
    scope = {key: plan[key] for key in ("schema", "suite", "manifest", "case", "seeds", "timeout")}
    requirements = dict(kind="independent_sampled" if sampled else "scripted",
                        minimum=minimum, k=k, strict="all_scheduled_arms")
    return dict(schema=SCHEMA, evaluation=verdict, decision=OUTCOMES[verdict],
                build=plan["build"], suite=plan["suite"], manifest=plan["manifest"],
                grader=__version__, runner=plan["schema"], plan_sha256=suite.digest(plan),
                requirements=requirements, scope_sha256=suite.digest([scope, requirements]),
                seeds=plan["seeds"], scheduled=len(trials),
                counts={v: counts[v] for v in ("pass", "fail", "invalid_answer", "incomplete", "invalid")},
                insufficient_trials=insufficient, errors=errors, failures=failures,
                metrics=paired(list(pairs.values())), per_case=series,
                recovery_cases=roster["counts"] if plan["case"] is None else {plan["case"].split("/")[0]: 1},
                reimbursement_completion=dict(completed) or None,
                observed_effects={name: dict(exposure[name]) or None for name in sorted(suite.DOMAINS)},
                diagnostics=dict(cost_usd=None, cost_observations=0, decision_ms_median=None,
                                 decision_ms_p95=None, latency_observations=0))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--plan", type=Path, required=True, help="Independent expected runner plan")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--min-trials", type=int, help="Required for independent samples")
    parser.add_argument("--k", type=int, default=1)
    parser.add_argument("--independent-samples", action="store_true",
                        help="Assert independent sampled runs under fixed conditions")
    args = parser.parse_args()
    try:
        root = args.directory.resolve()
        if not root.is_dir():
            parser.error("Run directory unavailable. Release blocked.")
        require(not args.plan.resolve().is_relative_to(root)
                and not args.out.resolve().is_relative_to(root), "Separate inputs required")
        if (root / "plan.json").exists():
            require(not args.plan.samefile(root / "plan.json"), "Independent plan required")
        if args.independent_samples and args.min_trials is None:
            parser.error("Independent samples require a predeclared minimum trial count.")
        data = evaluate(root, read(args.plan), sampled=args.independent_samples,
                        minimum=1 if args.min_trials is None else args.min_trials, k=args.k)
        with args.out.open("x", encoding="utf8", newline="\n") as stream:
            stream.write(report.dump(data) + "\n")
    except ERRORS:
        parser.error("Invalid expected plan, run or output path. Release blocked.")
    print(f"{data['evaluation']} / {data['decision']} | {data['scheduled']} scheduled | "
          f"{len(data['failures'])} strict failures | {len(data['errors'])} evidence errors")
    return {"pass": 0, "fail": 1, "invalid": 2, "inconclusive": 3}[data["evaluation"]]


if __name__ == "__main__":
    raise SystemExit(main())
