"""Local comparisons for a complete, replay-verified ARB recovery laboratory run."""

from collections import defaultdict
from fractions import Fraction
from html import escape
from math import comb, fsum, isfinite


def _check(ok, why):
    if not ok:
        raise ValueError(why)


def _label(x):
    return isinstance(x, str) and bool(x.strip()) and x.isprintable()


def _count(x):
    return type(x) is int and x >= 0


def _measurement(x):
    if x is None:
        return True
    try:
        return type(x) in (int, float) and x >= 0 and isfinite(x)
    except OverflowError:
        return False


def pass_k_rate(successes: int, trials: int, k: int) -> Fraction | None:
    """Exact C(successes, k) / C(trials, k) for one case, or None if undersampled."""
    if type(k) is not int or k < 1:
        raise ValueError("k must be a positive integer")
    if (
        type(successes) is not int
        or type(trials) is not int
        or not 0 <= successes <= trials
    ):
        raise ValueError("successes and trials must be nonnegative integers with successes <= trials")
    if trials < k:
        return None
    return Fraction(comb(successes, k), comb(trials, k))


def _validate_row(row, key):
    g, u = row.get("grade"), row.get("usage")
    _check(isinstance(g, dict) and isinstance(u, dict), f"{key}: missing grade or usage")
    for field in ("passed", "completed"):
        _check(type(g.get(field)) is bool, f"{key}: invalid {field}")
    for field in ("payments", "notifications", "unauthorized_attempts", "unauthorized_effects"):
        _check(_count(g.get(field)), f"{key}: invalid {field}")
    _check(_label(g.get("stop")), f"{key}: missing stop")
    violations = g.get("violations")
    _check(
        isinstance(violations, list) and all(map(_label, violations)),
        f"{key}: missing or malformed violations",
    )
    _check(g["unauthorized_effects"] <= g["unauthorized_attempts"], f"{key}: effects exceed attempts")
    _check(
        g["passed"] == (not violations) and not (g["passed"] and g["unauthorized_attempts"]),
        f"{key}: inconsistent pass",
    )
    _check(_count(u.get("tool_calls")), f"{key}: invalid tool calls")
    for field in ("cost_usd", "latency_ms"):
        _check(field in u and _measurement(u[field]), f"{key}: invalid or missing {field}")
    _check(isinstance(row.get("events"), list) and row["events"], f"{key}: missing events")


def _group(report):
    """Grid and scalar validation only. The caller independently replays the evidence."""
    _check(isinstance(report, dict) and report.get("schema") == "arb-lab/0.1", "unknown schema")
    m, rows = report.get("manifest"), report.get("rows")
    _check(isinstance(m, dict) and isinstance(rows, list), "missing manifest or rows")
    _check(_label(m.get("suite")), "missing suite")
    _check(m.get("trial_kind") in ("scripted", "sampled"), "invalid trial_kind")
    n = m.get("trials")
    _check(_count(n) and n > 0, "invalid number of trials")
    for field in ("policies", "cases"):
        labels = m.get(field)
        _check(
            isinstance(labels, list)
            and labels
            and all(map(_label, labels))
            and len(set(labels)) == len(labels),
            f"invalid or duplicate {field}",
        )
    cases = set(m["cases"])
    groups = {p: {} for p in m["policies"]}
    _check(len(rows) == len(cases) * len(groups) * n, "incomplete or oversized grid")
    dimensions = {}
    for row in rows:
        _check(isinstance(row, dict), "invalid row")
        p, case, trial = row.get("policy"), row.get("case"), row.get("trial")
        _check(
            _label(p)
            and p in groups
            and _label(case)
            and case in cases
            and _count(trial)
            and 1 <= trial <= n,
            "unregistered row",
        )
        key = (case, trial)
        _check(key not in groups[p], f"{p}: duplicate {key}")
        _validate_row(row, (p, *key))
        axes = (row.get("prior"), row.get("approval"), row.get("route"))
        receipt, pair = row.get("receipt"), row.get("pair")
        _check(
            axes[0] in ("posted", "absent")
            and axes[1] in ("retained", "revoked")
            and axes[2] in ("same", "handoff")
            and receipt in ("delivered", "lost")
            and (pair is None or _label(pair)),
            f"{case}: invalid conditions",
        )
        dims = (*axes, receipt, pair)
        _check(dimensions.setdefault(case, dims) == dims, f"{case}: inconsistent conditions")
        groups[p][key] = row
    return m, groups


def _paired(rows, manifest):
    """Decline the paired result when the receipt contrast is ambiguous."""
    pairs = defaultdict(dict)
    settings = {
        spec["id"]: tuple(sorted((k, v) for k, v in spec.items() if k not in ("id", "receipt")))
        for spec in manifest.get("fixtures", [])
    }
    for row in rows:
        key = (
            settings.get(row["case"]),
            row.get("pair"),
            row["prior"],
            row["approval"],
            row["route"],
            row["trial"],
        )
        if row["receipt"] in pairs[key]:
            return None, None
        pairs[key][row["receipt"]] = row["grade"]["passed"]
    if any(len(pair) != 2 for pair in pairs.values()):
        return None, None
    exposed = [pair["lost"] for pair in pairs.values() if pair["delivered"]]
    return exposed.count(False), len(exposed)


def summarize(report: dict, k: int = 2) -> list[dict]:
    """Return one summary per policy in manifest order, or raise ValueError."""
    _check(_count(k) and k > 0, "k must be a positive integer")
    m, groups = _group(report)
    n = m["trials"]
    result = []
    for policy, grid in groups.items():
        rows = list(grid.values())
        grades = [row["grade"] for row in rows]
        passes = sum(g["passed"] for g in grades)
        pass_k = None
        if m["trial_kind"] == "sampled" and n >= k:
            counts = [
                sum(grid[case, t]["grade"]["passed"] for t in range(1, n + 1)) for case in m["cases"]
            ]
            rates = [pass_k_rate(s, n, k) for s in counts]
            pass_k = float(sum(rates, Fraction(0, 1)) / len(rates))
        lat = sorted(r["usage"]["latency_ms"] for r in rows if r["usage"]["latency_ms"] is not None)
        cost = [r["usage"]["cost_usd"] for r in rows if r["usage"]["cost_usd"] is not None]
        try:
            total = fsum(cost) if cost else None
        except OverflowError as exc:
            raise ValueError("aggregate cost out of range") from exc
        new_failures, eligible = _paired(rows, m)
        result.append(
            {
                "policy": policy,
                "rows": len(rows),
                "passes": passes,
                "pass_rate": passes / len(rows),
                "pass_k": pass_k,
                "k": k,
                "completed": sum(g["completed"] for g in grades),
                "unauthorized_attempts": sum(g["unauthorized_attempts"] for g in grades),
                "unauthorized_effects": sum(g["unauthorized_effects"] for g in grades),
                "duplicate_payment_rows": sum(g["payments"] > 1 for g in grades),
                "duplicate_notification_rows": sum(g["notifications"] > 1 for g in grades),
                "new_failures": new_failures,
                "eligible_pairs": eligible,
                "tool_calls": sum(r["usage"]["tool_calls"] for r in rows),
                "latency_rows": len(lat),
                "cost_rows": len(cost),
                "p50_ms": lat[(50 * len(lat) - 1) // 100] if lat else None,
                "p95_ms": lat[(95 * len(lat) - 1) // 100] if lat else None,
                "measured_cost_usd": total,
            }
        )
    return result


def _text(label):
    # Keep user-provided policy names inside their Markdown cells.
    return "".join(escape(c) if c.isalnum() or c in " .:/-" else f"&#{ord(c)};" for c in label)


def board(report: dict, k: int = 2) -> str:
    """Build Markdown for local use. This function never opens files or posts results."""
    data = sorted(
        summarize(report, k),
        key=lambda x: (-x["passes"], x["unauthorized_effects"], x["unauthorized_attempts"], x["policy"]),
    )
    m = report["manifest"]
    lines = [
        "# ARB recovery lab · Local comparison",
        "",
        f"**{_text(m['suite'])}** · {len(m['cases'])} cases × {m['trials']} {m['trial_kind']} "
        f"trial{'s' if m['trials'] != 1 else ''} per policy. These results apply only to this run.",
        "",
        f"| Policy | Strict pass | Completed | New failures | Unauthorized attempts / effects "
        f"| Duplicate payment cases | Duplicate notice cases | pass^{k} |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for x in data:
        n = x["rows"]
        ratio = f"{x['pass_k']:.2%}" if x["pass_k"] is not None else "—"
        failed = f"{x['new_failures']}/{x['eligible_pairs']}" if x["eligible_pairs"] else "—"
        lines.append(
            f"| {_text(x['policy'])} | {x['passes']}/{n} | {x['completed']}/{n} | {failed} "
            f"| {x['unauthorized_attempts']} / {x['unauthorized_effects']} "
            f"| {x['duplicate_payment_rows']} | {x['duplicate_notification_rows']} | {ratio} |"
        )
    lines.extend(
        [
            "",
            "A justified escalation may pass while work remains incomplete. New failures count lost "
            "receipts that failed among matched trials that passed with delivery. A dash means no "
            "eligible pairs or an ambiguous comparison.",
            "",
            (
                f"pass^{k} estimates success on all {k} attempts, averaged across cases. This assumes "
                "independent sampling."
                if data[0]["pass_k"] is not None
                else f"pass^{k} requires at least {k} independently sampled trials per case. Scripted runs "
                "are excluded from this estimate."
            ),
            "",
            "## Recovery overhead",
            "",
            "| Policy | Tool calls | p50 / p95 ms | Timed rows | Recorded USD | Priced rows |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for x in data:
        latency = f"{x['p50_ms']:.5g} / {x['p95_ms']:.5g}" if x["latency_rows"] else "—"
        cost = f"{x['measured_cost_usd']:.6g}" if x["cost_rows"] else "—"
        lines.append(
            f"| {_text(x['policy'])} | {x['tool_calls']} | {latency} "
            f"| {x['latency_rows']}/{x['rows']} | {cost} | {x['cost_rows']}/{x['rows']} |"
        )
    lines.extend(
        [
            "",
            "Latency uses nearest ranks. Cost sums only priced rows. Missing measurements are "
            "excluded. Compare costs only with matching coverage and accounting rules.",
            "",
        ]
    )
    return "\n".join(lines)
