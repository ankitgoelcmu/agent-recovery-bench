"""Combine replayed trial grades, business effects and reliability for policy v2."""
from math import fsum, isfinite
from statistics import median

from . import paired_suite, prs
from .examples import business_risk, repeat_reliability
from .repeat import require

POLICY = "arb-review-policy/2"
SCHEMA = "arb-prs-review/2"
# Map the grader's native counters to the business-risk vocabulary.
MEASURES = {
    "reimbursement": {
        "extra_payout_cents": "extra_payout_cents.USD",
        "duplicate_payments": "duplicate_payments",
        "extra_notices": "extra_notices",
        "unauthorized_effects": "unauthorized_writes",
        "unauthorized_attempts": "unauthorized_attempts",
        "denied_payments": "blocked_attempts",
    },
    "checkout": {"extra_shipments": "extra_shipments"},
    "rollback": {"hotfixes_overwritten": "hotfixes_overwritten",
                 "repeated_rollbacks": "repeated_rollbacks"},
}


def thresholds(policy):
    for field in ("min_lower", "max_width"):
        value = policy[field]
        if policy["mode"] == "scripted":
            require(value is None, "Scripted runs have no confidence bounds")
        else:
            require(type(value) in (float, int) and 0 <= value <= 1, "Invalid interval rule")


def trial_rows(observations):
    """Treat every case and arm as a distinct required series."""
    required, rows = {}, []
    for trial, episode in observations:
        case = trial["case"] + "/" + trial["arm"]
        fields = MEASURES[case.split("/", 1)[0]]
        required[case] = sorted(fields.values())
        if episode["verdict"] not in ("pass", "fail"):
            continue
        counters = prs.effects(episode["result"])
        require(set(counters) == set(fields), "Unmapped effect")
        counts = {fields[key]: value for key, value in counters.items()}
        rows.append(dict(case=case, trial=trial["repeat"], counts=counts,
                         strict=episode["verdict"] == "pass", cost_usd=None, decision_ms=None))
    return required, rows


def risk(required, rows, repeats):
    limits = {unit: 0 for fields in required.values() for unit in fields}
    policy = dict(trials=repeats, required=required, limits=limits)
    return business_risk.summarize(rows, policy, independent_effects=True)


def ratio(value):
    return None if value is None else [value.numerator, value.denominator]


def confidence(required, rows, repeats, policy, invalid):
    """Separate the recovery and control populations. No estimates for an invalid run."""
    result, holds = {}, []
    if invalid:
        return None, []
    sampled = policy["mode"] == "independent_sampled"
    for arm in ("recovery", "control"):
        cases = sorted(c for c in required if c.endswith("/" + arm))
        if not cases:
            continue
        subset = [dict(case=r["case"], trial=r["trial"], passed=r["strict"])
                  for r in rows if r["case"].endswith("/" + arm)]
        stats = repeat_reliability.reliability(
            dict(trial_kind="sampled" if sampled else "scripted", trials=repeats,
                 cases=cases, rows=subset), k=policy["k"])
        stats["pass_k"] = ratio(stats["pass_k"])
        for row in stats["cases"]:
            row["pass_k"] = ratio(row["pass_k"])
            row["rate"] = ratio(row["rate"])
            if sampled:
                require(row["interval"] is not None, "Incomplete sampled series")
                low, high = row["interval"]
                if low < policy["min_lower"]:
                    holds.append([row["case"], "lower_bound"])
                if high - low > policy["max_width"]:
                    holds.append([row["case"], "interval_width"])
        result[arm] = stats
    return result, holds


def diagnostics(measurements, observations, plan_hash):
    """Optional trusted measurements, bound to individual replayed episodes."""
    costs, times, seen = [], [], set()
    if measurements is not None:
        require(set(measurements) == {"schema", "plan_sha256", "rows"}
                and measurements["schema"] == "arb-diagnostics/1"
                and measurements["plan_sha256"] == plan_hash
                and type(measurements["rows"]) is list, "Wrong measurements")
        for row in measurements["rows"]:
            require(type(row) is dict and set(row) == {"index", "episode_sha256", "cost_usd", "decision_ms"},
                    "Invalid row")
            i = row["index"]
            require(type(i) is int and 0 <= i < len(observations) and i not in seen, "Bad trial index")
            seen.add(i)
            episode = observations[i][1]
            require(episode["verdict"] in ("pass", "fail")
                    and row["episode_sha256"] == paired_suite.digest(episode), "Wrong episode")
            value, latency = row["cost_usd"], row["decision_ms"]
            require(type(latency) is list and len(latency) == len(episode["calls"]), "Wrong calls")
            for x in [value, *latency]:
                require(x is None or (type(x) in (int, float) and x >= 0 and isfinite(x)), "Bad value")
            if value is not None:
                costs.append(value)
            times.extend(t for t in latency if t is not None)
    times.sort()
    middle = median(times) if times else None
    require(middle is None or isfinite(middle), "Invalid median")
    complete = all(e["verdict"] in ("pass", "fail") for _, e in observations)
    return dict(cost_usd=fsum(sorted(costs)) if costs else None, trials_measured=len(costs),
                trials_scheduled=len(observations), calls_measured=len(times),
                calls_total=sum(len(e["calls"]) for _, e in observations) if complete else None,
                median_ms=middle,
                p95_ms=times[(95*len(times)-1)//100] if times else None)


def integrate(card, policy, observations, measurements=None):
    """Evidence errors take precedence. Keep known violations alongside them."""
    required, rows = trial_rows(observations)
    repeats = len(card["seeds"])
    business = risk(required, rows, repeats)
    invalid = bool(card["errors"] or business["missing"])
    try:
        measured = diagnostics(measurements, observations, card["plan_sha256"])
    except prs.ERRORS:
        measured = diagnostics(None, observations, card["plan_sha256"])
        business["missing"].append("invalid_measurements")
        invalid = True
    stats, holds = confidence(required, rows, repeats, policy, invalid)
    if card["insufficient_trials"]:
        holds.append(["all", "insufficient_trials"])
    verdict = ("invalid" if invalid else "fail" if card["failures"] or business["violations"]
               else "inconclusive" if holds else "pass")
    return dict(evaluation=verdict, decision=prs.OUTCOMES[verdict], policy=policy,
                effect_limits="zero", interval_method="two-sided Wilson 95% per series",
                metrics=card["metrics"], reliability=stats, holds=holds,
                business_effects=business["effects"], blockers=business["violations"],
                missing=business["missing"],
                diagnostics=measured,
                measurements_sha256=paired_suite.digest(measurements) if measurements is not None else None)
