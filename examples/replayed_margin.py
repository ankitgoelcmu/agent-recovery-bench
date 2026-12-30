"""Advisory #154 comparison of two independently planned v2 runs.

Supply protected plans, policy, ordered receipt pins and a trusted analyst's
interval. The analyst estimates candidate minus baseline on the matched
recovery rows, accounting for shared fixtures. Seeds within a fixture are
not independent fixtures. This adapter checks provenance and eligibility,
not the analyst's method. It never grants release or changes a native verdict.
"""
from hashlib import sha256

from arb_recovery_lab import decision, paired_suite, prs, release_review, repeat, report
from .paired_margin import compare


def _replay(run, policy):
    folder, plan, build = run
    card = release_review.rebuild(folder, plan, policy, build)
    if card["schema"] != decision.SCHEMA or card["evaluation"] == "invalid":
        raise ValueError
    pin = sha256((report.dump(card) + "\n").encode()).hexdigest()
    failed = {(f["case"], f["repeat"], f["arm"]) for f in card["failures"]}
    roster = paired_suite.build()
    controls = {r["id"]: r["control"].get("id") for r in roster["cases"]}
    pairs = []
    for row in repeat.schedule(plan, roster):
        if row["arm"] == "recovery":
            case, i = row["case"], row["repeat"]
            control = controls[case]
            eligible = control is not None and (case, i, "control") not in failed
            pairs.append([case, str(row["seed"]), control or "unmapped", eligible])
    return card, pin, pairs


def assess(spec, baseline, candidate, policy, interval):
    """Each run is (directory, independent expected plan, expected build ID).

    spec fixes metric, unit, direction, confidence, margin, protocol and
    plan_sha256 (ordered list of two digests). interval repeats those fields
    and adds receipt_sha256 (same order), sufficient and bounds.
    """
    try:
        a, b = (_replay(run, policy) for run in (baseline, candidate))
        fields = {"metric", "unit", "direction", "confidence", "margin", "protocol"}
        if (set(spec) != fields | {"plan_sha256"}
                or set(interval) != set(spec) | {"receipt_sha256", "sufficient", "bounds"}
                or any(spec[k] != interval[k] for k in spec)
                or spec["plan_sha256"] != [r[0]["plan_sha256"] for r in (a, b)]
                or interval["receipt_sha256"] != [a[1], b[1]]
                or a[0]["scope_sha256"] != b[0]["scope_sha256"]
                or a[0]["build_sha256"] == b[0]["build_sha256"]
                or type(interval["sufficient"]) is not bool
                or not isinstance(interval["bounds"], list) or len(interval["bounds"]) != 2):
            raise ValueError
        common = {k: spec[k] for k in fields}
        plan = dict(common, pairs=a[2])
        rows = [dict(common, build=r[1], pairs=r[2]) for r in (a, b)]
        sufficient = (interval["sufficient"] and policy["mode"] == "independent_sampled"
                      and all(not r[0]["holds"] and not r[0]["insufficient_trials"]
                              for r in (a, b)))
        result = compare(plan, *rows, dict(plan, builds=[a[1], b[1]], sufficient=sufficient,
                                           bounds=interval["bounds"]))
        return dict(result, native_evaluations=[r[0]["evaluation"] for r in (a, b)])
    except prs.ERRORS:
        return dict(finding="invalid", reason="incompatible_evidence")
