"""Advisory paired comparison. Only a trusted analyst supplies the interval."""
from decimal import Decimal, InvalidOperation


def number(value):
    if type(value) is not str:
        raise ValueError
    n = Decimal(value)
    if not n.is_finite() or not -1 <= n <= 1:
        raise ValueError
    return n


def index(rows):
    result = {}
    for case, trial, control, eligible in rows:
        if (not all(type(x) is str and x for x in (case, trial, control))
                or type(eligible) is not bool or (case, trial) in result):
            raise ValueError
        result[case, trial] = (control, eligible)
    return result


def compare(plan, baseline, candidate, interval):
    """Precomputed two-sided paired CI in rate units, candidate minus baseline."""
    def result(finding, reason, **info):
        return dict(finding=finding, reason=reason, **info)

    try:
        if (set(plan) != {"metric", "unit", "direction", "confidence", "margin", "protocol", "pairs"}
                or plan["metric"] not in ("strict", "conditional")
                or plan["unit"] != "rate" or plan["direction"] != "higher"
                or not 0 < number(plan["confidence"]) < 1
                or not isinstance(plan["protocol"], str) or not plan["protocol"]):
            raise ValueError
        margin = number(plan["margin"])
        keys = index(plan["pairs"])
        if margin < 0 or not keys:
            raise ValueError
        for data in (baseline, candidate, interval):
            if any(data[k] != plan[k] for k in plan if k != "pairs"):
                raise ValueError
        if (interval["builds"] != [baseline["build"], candidate["build"]]
                or interval["pairs"] != plan["pairs"]):
            raise ValueError
        a, b = index(baseline["pairs"]), index(candidate["pairs"])
        for rows in (a, b):
            if rows.keys() != keys.keys() or any(rows[k][0] != keys[k][0] for k in keys):
                raise ValueError
        if plan["metric"] == "conditional":
            before, after = ({k for k in rows if rows[k][1]} for rows in (a, b))
            if before != after or not before:
                return result("inconclusive", "control_population", lost=len(before-after),
                              gained=len(after-before), common=len(before & after))
        if interval["sufficient"] is not True:
            return result("inconclusive", "insufficient_information")
        low, high = map(number, interval["bounds"])
        if low > high:
            raise ValueError
        if low > margin.copy_negate():
            return result("meets_margin", "lower_bound_above_threshold")
        if high < margin.copy_negate():
            return result("regression", "upper_bound_below_threshold")
        return result("inconclusive", "touches_or_crosses_threshold")
    except (InvalidOperation, ValueError, TypeError, KeyError, AttributeError):
        return result("invalid", "incompatible_inputs")


if __name__ == "__main__":
    spec = dict(metric="conditional", direction="higher", confidence="0.95", margin="0.02",
                protocol="fixture/1", unit="rate", pairs=[["refund", "1", "clear", True]])
    for left, right in [("-0.01", "0.01"), ("-0.03", "0.01"), ("-0.05", "-0.03")]:
        print(compare(spec, dict(spec, build="a"), dict(spec, build="b"),
                      dict(spec, builds=["a", "b"], sufficient=True, bounds=[left, right])))
