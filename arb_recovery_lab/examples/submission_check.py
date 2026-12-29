"""Check a submission offline before its result is compared with another one.

Usage:
    python3.12 -m arb_recovery_lab.examples.submission_check submission.json report.json \
        --suite all --trials 1 --kind scripted --revision <commit>

``submission.json`` is what the submitter declares, ``report.json`` the payout
report of ``arb_recovery_lab run``. The reviewer selects the configuration on the
command line, never from the submission. Three questions get separate answers:

* Evidence: does the report replay, and does it say what the submission says?
* Comparison: is it the run that the reviewer selected? No score is shown if not.
* Reproduction: never shown here. The check lists what is left to confirm.

Both files are read as data. Nothing in them is imported, fetched or executed.
Exit 0 means comparable, 1 consistent but not comparable, 2 rejected.
"""

import argparse
import json
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from arb_recovery_lab.domain import Domain
from arb_recovery_lab.engine import BUDGET
from arb_recovery_lab.policies import POLICIES
from arb_recovery_lab.report import dump, unique, verify
from arb_recovery_lab.scenarios import SUITES

SCHEMA = "arb-submission/0.1"
KINDS = ("scripted", "sampled")
SHARED = ("suite", "trial_kind", "trials", "budget")  # also in the report's manifest
FIELDS = {
    "schema",
    "arb_revision",
    "policy",
    "version",
    "framework",
    "model",
    "command",
    *SHARED,
}


def commit(value):
    if type(value) is not str or not re.fullmatch("[0-9a-f]{40}", value):
        raise ValueError("Expected a full commit ID of 40 lowercase hex digits")
    return value


@dataclass(frozen=True)
class Expected:
    """The configuration that the reviewer selected, apart from any submission."""

    suite: str
    revision: str
    trials: int = 1
    kind: str = "scripted"
    budget: int = BUDGET
    domain: Domain = Domain()

    def __post_init__(self):
        commit(self.revision)
        if self.suite not in SUITES or self.kind not in KINDS:
            raise ValueError("Select a frozen suite and a trial kind")
        if any(type(n) is not int or n < 1 for n in (self.trials, self.budget)):
            raise ValueError("Select positive trials and budget")


def malformed(submission):
    """Reasons why the submission itself cannot be used."""
    if type(submission) is not dict:
        return ["the submission is not a JSON object"]
    reasons = [f"the submission lacks {name}" for name in sorted(FIELDS - submission.keys())]
    reasons += [f"unknown submission field {name}" for name in sorted(submission.keys() - FIELDS)]
    if reasons:
        return reasons
    if submission["schema"] != SCHEMA:
        reasons.append(f"the submission's schema is not {SCHEMA}")
    try:
        commit(submission["arb_revision"])
    except ValueError as exc:
        reasons.append(f"arb_revision: {exc}")
    model = submission["model"]
    texts = {name: submission[name] for name in ("suite", "policy", "version", "framework", "command")}
    if model is not None:
        texts["model name"] = model.get("name") if type(model) is dict else None
    for name, text in texts.items():
        if type(text) is not str or not text.strip() or not text.isprintable():
            reasons.append(f"{name} is not one line of text")
    if submission["trial_kind"] == "sampled" and model is None:
        reasons.append("a run without a model is scripted and cannot claim sampled reliability")
    if submission["policy"] in POLICIES and model is not None:
        reasons.append("a built-in policy calls no model")
    return reasons


def gaps(report, suite):
    """How the report's cases differ from the frozen ones of this checkout, by name."""
    found = {spec["id"]: spec for spec in report["manifest"]["fixtures"]}
    frozen = {case.id: case.spec() for case in SUITES[suite]}
    lists = [
        ("missing from", [i for i in frozen if i not in found]),
        ("not part of", [i for i in found if i not in frozen]),
        ("changed from", [i for i in frozen if i in found and dump(found[i]) != dump(frozen[i])]),
    ]
    return [f"{len(ids)} {what} the {len(frozen)} cases of {suite}: {', '.join(ids)}" for what, ids in lists if ids]


def evidence(submission, report):
    """Return why submission and report do not hold together, and the replayed summary."""
    reasons, summary = malformed(submission), None
    if reasons:
        return reasons, None
    try:
        manifest = report["manifest"]
        if submission["suite"] in SUITES:
            reasons += gaps(report, submission["suite"])
        for name in SHARED:
            if dump(submission[name]) != dump(manifest[name]):
                reasons.append(
                    f"{name} is {dump(submission[name])} in the submission, {dump(manifest[name])} in the report"
                )
        if manifest["policies"] != [submission["policy"]]:
            reasons.append(f"the submission covers {submission['policy']}, the report {dump(manifest['policies'])}")
        dump(submission)  # NaN and infinity are not JSON
        summary = verify(report)[0]
    except ValueError as exc:
        reasons.append(f"the report does not replay: {exc}")
    except Exception as exc:  # a stranger's JSON can have any shape
        reasons.append(f"the report is malformed: {type(exc).__name__}: {exc}")
    return reasons, summary


def comparison(submission, report, expected):
    """Why a consistent submission is still not the run that the reviewer selected."""
    reasons = gaps(report, expected.suite)
    for name, declared, selected in (
        ("trials", submission["trials"], expected.trials),
        ("trial_kind", submission["trial_kind"], expected.kind),
        ("budget", submission["budget"], expected.budget),
        ("arb_revision", submission["arb_revision"], expected.revision),
        ("domain", report["manifest"]["domain"], expected.domain.spec()),
    ):
        if dump(declared) != dump(selected):
            reasons.append(f"{name} is {dump(declared)}, the reviewer selected {dump(selected)}")
    return reasons


def same_decisions(report):
    """Count the cases in which every trial made the same decisions."""
    runs = defaultdict(set)
    for row in report["rows"]:
        actions = [e["action"] for e in row["events"] if e["phase"] == "recovery"]
        runs[row["case"]].add(tuple(actions))
    return sum(len(actions) == 1 for actions in runs.values())


def check(submission, report, expected):
    """Return the reasons against the evidence and the comparison, and the result if there are none.

    ``comparison`` is None when it was not attempted, ``result`` when it must not be compared.
    """
    against, summary = evidence(submission, report)
    if against:
        return dict(evidence=against, comparison=None, result=None)
    against = comparison(submission, report, expected)
    return dict(evidence=[], comparison=against, result=None if against else summary)


def to_confirm(submission, report):
    model = submission["model"]
    items = [
        f"this checkout is at {submission['arb_revision']}: the replay used the cases and the grader of this one",
        f"{submission['policy']} was version {submission['version']}, framework {submission['framework']}, "
        + ("no model" if model is None else f"model {dump(model)}"),
        f"the same rows come from a run of your own. Read the command before you use it: {submission['command']}",
    ]
    if any(v is not None for row in report["rows"] for k, v in row["usage"].items() if k != "tool_calls"):
        items.append("latency and cost, which a replay cannot measure")
    if submission["trial_kind"] == "sampled":
        cases = len(report["manifest"]["cases"])
        items.append("the trials were sampled independently")
        if submission["trials"] > 1:
            items[-1] += (
                f". All {submission['trials']} made the same decisions in {same_decisions(report)} of {cases} "
                "cases, and a copied trial looks the same"
            )
    return items


def describe(submission, report, answer):
    if answer["evidence"]:
        lines = ["Evidence: REJECTED", *(f"  - {r}" for r in answer["evidence"]), "Comparison: not attempted"]
    else:
        lines = [f"Evidence: consistent, {len(report['rows'])} episodes of {submission['policy']} replayed"]
        if answer["comparison"]:
            lines += ["Comparison: REFUSED, no score is shown", *(f"  - {r}" for r in answer["comparison"])]
        else:
            x = answer["result"]
            if submission["trial_kind"] == "scripted":
                rate = "a scripted run is a regression control and has no reliability estimate"
            elif x["pass_k"] is None:
                rate = f"pass^{x['k']} needs at least {x['k']} trials"
            else:
                rate = f"pass^{x['k']} {x['pass_k']:.2%}, if the trials were sampled as declared"
            lines += [
                "Comparison: compatible with the selected configuration",
                f"  {x['passes']}/{x['rows']} strict passes, {x['completed']} completed, "
                f"{x['duplicate_payment_rows']} with a duplicate payment, "
                f"{x['unauthorized_effects']} unauthorized effects",
                f"  {rate}",
            ]
        lines += ["Reproduction: NOT SHOWN. Still to confirm:"]
        lines += [f"  - {item}" for item in to_confirm(submission, report)]
    # A submission is a stranger's text: no control character reaches the terminal.
    return "\n".join("".join(c if c.isprintable() else ascii(c)[1:-1] for c in line) for line in lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("submission", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--suite", choices=SUITES, required=True)
    parser.add_argument("--revision", required=True, help="Full commit ID of the ARB version to compare on")
    parser.add_argument("--trials", type=int, default=1)
    parser.add_argument("--kind", choices=KINDS, default="scripted")
    parser.add_argument("--budget", type=int, default=BUDGET)
    args = parser.parse_args(argv)
    try:
        expected = Expected(args.suite, args.revision, args.trials, args.kind, args.budget)
    except ValueError as exc:
        parser.error(str(exc))
    try:
        submission, report = (
            json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)
            for path in (args.submission, args.report)
        )
    except Exception as exc:
        print(f"Submission unavailable: {ascii(str(exc))[1:-1]}", file=sys.stderr)
        return 2
    answer = check(submission, report, expected)
    print(describe(submission, report, answer))
    return 2 if answer["evidence"] else int(bool(answer["comparison"]))


if __name__ == "__main__":
    raise SystemExit(main())
