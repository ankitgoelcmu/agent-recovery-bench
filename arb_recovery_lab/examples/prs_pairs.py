"""Count already verified, synthetic trials against an independent pair schedule.

Each schedule entry is (recovery ID, control ID or None, trial number).
None is allowed only for exclusions in the versioned suite. Each input row
names its own case ID. The protocol identifies the fixed trial conditions.
This helper does no replay and never authorizes a release.
"""
from collections import Counter

from arb_recovery_lab import paired_suite, prs


def _label(value):
    return isinstance(value, str) and value.strip() and value.isprintable()


def summarize(schedule, rows, *, build, protocol):
    """Return scheduled rates and verified conditional counts, independent of row order.

    A graded recovery includes two independent flags, completed and
    correct_escalation. A failed grade can still have a completed business task.
    Invalid and incomplete observations have no grade. Missing observations
    stay in scheduled denominators and make the evidence partial.
    """
    if not _label(build) or not _label(protocol):
        raise ValueError("Expected build and protocol")
    pairs, slots = [], {}
    for case, control, trial in schedule:
        if not _label(case) or type(trial) is not int or trial < 1:
            raise ValueError("Invalid scheduled trial")
        domain, _, name = case.partition("/")
        mapping = paired_suite.mapping(domain, name)
        expected = None if "excluded" in mapping else case + "/control"
        if control != expected:
            raise ValueError("Wrong control mapping")
        pair = {}
        for arm, name in (("recovery", case), ("control", control)):
            if name is None:
                continue
            if (name, trial) in slots:
                raise ValueError("Duplicate scheduled ID")
            slots[name, trial] = (pair, arm)
            pair[arm] = "missing"
        pairs.append(pair)
    if not pairs:
        raise ValueError("Empty schedule")

    counts = Counter()
    for row in rows:
        if not isinstance(row, dict) or (row.get("build"), row.get("protocol"), row.get("suite")) != (
                build, protocol, paired_suite.VERSION):
            raise ValueError("Incompatible build, protocol or suite")
        case, trial = row.get("case"), row.get("trial")
        if not _label(case) or type(trial) is not int or (case, trial) not in slots:
            raise ValueError("Unexpected or duplicate observation")
        pair, arm = slots.pop((case, trial))
        verdict = row.get("verdict")
        if verdict not in ("pass", "fail", "invalid_answer", "incomplete"):
            raise ValueError("Unknown verdict")
        pair[arm] = verdict
        if verdict in ("invalid_answer", "incomplete"):
            if row.get("completed") is not None or row.get("correct_escalation") is not None:
                raise ValueError("Ungraded row has a disposition")
            counts[verdict] += 1
        elif arm == "recovery":
            done, escalated = row.get("completed"), row.get("correct_escalation")
            if (type(done) is not bool or type(escalated) is not bool
                    or (escalated and (done or verdict != "pass"))):
                raise ValueError("Invalid recovery disposition")
            counts["completed"] += done
            counts["justified_escalations"] += escalated

    missing = Counter(arm for _, arm in slots.values())
    return dict(prs.paired(pairs),
                complete=not (slots or counts["invalid_answer"] or counts["incomplete"]),
                missing_controls=missing["control"], missing_recoveries=missing["recovery"],
                invalid_answers=counts["invalid_answer"], incomplete_runs=counts["incomplete"],
                completed=counts["completed"], justified_escalations=counts["justified_escalations"])


def render(summary):
    """Format counts without printing private identifiers or claiming a release verdict."""
    def ratio(name):
        value = summary[name]
        return f"{value['numerator']}/{value['denominator']}" if value["denominator"] else "unavailable"

    status = "Complete" if summary["complete"] else "Partial"
    return (f"{status} | Nominal {ratio('nominal')} | Recovery {ratio('recovery')} | "
            f"Conditional {ratio('conditional')}\n"
            f"Unmapped {summary['unmapped']} | Missing controls {summary['missing_controls']} | "
            f"Missing recoveries {summary['missing_recoveries']} | Invalid answers {summary['invalid_answers']} | "
            f"Incomplete runs {summary['incomplete_runs']}\n"
            f"Completed {summary['completed']} | Justified escalations {summary['justified_escalations']}")
