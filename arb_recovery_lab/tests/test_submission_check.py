import copy
import json
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from arb_recovery_lab.examples import submission_check
from arb_recovery_lab.examples.my_agent import decide
from arb_recovery_lab.examples.submission_check import Expected, check, describe, main
from arb_recovery_lab.report import dump, run, verify
from arb_recovery_lab.scenarios import SUITES, Case

SAMPLE = json.loads(Path(submission_check.__file__).with_name("submission.json").read_text(encoding="utf-8"))
REVISION = SAMPLE["arb_revision"]
ALL = Expected("all", REVISION)
MODEL = {"name": "synthetic-model", "temperature": 1}


def report(**options):
    return run(**{"suite": "all", "adapter": decide, "label": "my-agent", **options})


class SubmissionCheck(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.whole = report()
        cls.pair = report(trials=2, sampled=True)

    def refused(self, answer, *words):
        """The evidence holds, and the comparison stops with these reasons and without a score."""
        self.assertEqual(answer["evidence"], [])
        self.assertIsNone(answer["result"])
        self.assertEqual(len(answer["comparison"]), len(words), answer["comparison"])
        for reason, word in zip(answer["comparison"], words):
            self.assertIn(word, reason)

    def rejected(self, answer, *words):
        """The evidence fails, and no comparison is attempted."""
        self.assertIsNone(answer["comparison"])
        self.assertIsNone(answer["result"])
        for word in words:
            self.assertIn(word, "\n".join(answer["evidence"]))

    def test_a_valid_custom_report_that_leaves_one_case_out_is_not_compared(self):
        for left_out in (SUITES["all"][0], SUITES["all"][16], SUITES["all"][-1]):
            custom = report(cases=[case for case in SUITES["all"] if case != left_out])
            answer = check(SAMPLE | {"suite": "custom"}, custom, ALL)
            self.refused(answer, f"1 missing from the 30 cases of all: {left_out.id}")
        text = describe(SAMPLE | {"suite": "custom"}, custom, answer)
        self.assertIn("Evidence: consistent, 29 episodes", text)
        self.assertNotIn("strict passes", text)

    def test_the_sample_submission_is_comparable(self):
        answer = check(SAMPLE, self.whole, ALL)
        self.assertEqual((answer["evidence"], answer["comparison"]), ([], []))
        self.assertEqual((answer["result"]["passes"], answer["result"]["rows"]), (30, 30))
        text = describe(SAMPLE, self.whole, answer)
        self.assertIn("regression control", text)
        self.assertNotIn("pass^", text)
        self.assertIn("Reproduction: NOT SHOWN", text)

    def test_the_same_cases_under_another_label_are_comparable(self):
        custom = report(cases=SUITES["all"][::-1])
        self.assertEqual(check(SAMPLE | {"suite": "custom"}, custom, ALL)["comparison"], [])

    def test_a_trimmed_suite_cannot_keep_its_name(self):
        for relabel in ("all", "custom"):
            trimmed = copy.deepcopy(self.whole)
            trimmed["manifest"]["suite"] = relabel
            gone = trimmed["manifest"]["cases"].pop()
            trimmed["manifest"]["fixtures"].pop()
            trimmed["rows"] = [row for row in trimmed["rows"] if row["case"] != gone]
            self.rejected(check(SAMPLE, trimmed, ALL), f"1 missing from the 30 cases of all: {gone}")

    def test_other_versions_of_the_cases_are_named(self):
        cases = [Case("stale", stale_reads=3) if case.id == "stale" else case for case in SUITES["all"]]
        cases.append(Case("extra", stale_reads=3))
        custom = report(cases=cases)
        self.refused(check(SAMPLE | {"suite": "custom"}, custom, ALL), "not part of", "changed from")
        custom["manifest"]["suite"] = "all"
        self.rejected(check(SAMPLE, custom, ALL), "all: extra", "all: stale", "does not replay")

    def test_the_reviewer_selects_the_configuration(self):
        for expected, word in [
            (Expected("core", REVISION), "14 not part of the 16 cases of core"),
            (Expected("all", "0" * 40), "arb_revision"),
            (Expected("all", REVISION, trials=3), "trials"),
            (Expected("all", REVISION, kind="sampled"), "trial_kind"),
            (Expected("all", REVISION, budget=20), "budget"),
        ]:
            self.refused(check(SAMPLE, self.whole, expected), word)
        for bad in [dict(suite="custom"), dict(revision="main"), dict(trials=0), dict(kind="lucky")]:
            with self.assertRaises(ValueError):
                Expected(**{"suite": "all", "revision": REVISION, **bad})

    def test_another_claim_amount_is_another_task(self):
        other = report(domain=type(ALL.domain)("travel", "BAG-99", 12000, 13300, "baggage claim"))
        self.refused(check(SAMPLE, other, ALL), "domain")

    def test_changed_evidence_is_rejected(self):
        def duplicate(r):
            r["rows"][1] = copy.deepcopy(r["rows"][0])

        for change, word in [
            (duplicate, "duplicate"),
            (lambda r: r["rows"].pop(), "incomplete"),
            (lambda r: r["rows"][0]["effects"].clear(), "Unverified evidence"),
            (lambda r: r["rows"][0]["effects"][0].update(amount_cents=1), "Unverified evidence"),
            (lambda r: r["manifest"].update(budget=20), "budget"),
            (lambda r: r.update(schema="arb-lab/0.2"), "schema"),
        ]:
            changed = copy.deepcopy(self.whole)
            change(changed)
            self.rejected(check(SAMPLE, changed, ALL), word)

    def test_a_submission_cannot_say_more_than_its_report(self):
        blind = run("all", ["blind-retry"])
        both = run("all", ["blind-retry", "payment-first"])
        builtin = SAMPLE | {"policy": "blind-retry"}
        self.assertEqual(check(builtin, blind, ALL)["result"], verify(blind)[0])
        for submission, evidence, word in [
            (SAMPLE | {"trials": 3}, self.whole, "trials is 3"),
            (SAMPLE | {"trials": True}, self.whole, "trials is true"),
            (SAMPLE | {"suite": "core"}, self.whole, "suite"),
            (SAMPLE | {"trial_kind": "sampled", "model": MODEL}, self.whole, "trial_kind"),
            (SAMPLE | {"policy": "adapter/other"}, self.whole, "adapter/other"),
            (builtin, both, "payment-first"),
            (builtin | {"model": MODEL}, blind, "calls no model"),
        ]:
            self.rejected(check(submission, evidence, ALL), word)

    def test_only_a_declared_model_run_gets_a_reliability_estimate(self):
        twice = Expected("all", REVISION, trials=2, kind="sampled")
        sampled = SAMPLE | {"trial_kind": "sampled", "trials": 2}
        self.rejected(check(sampled, self.pair, twice), "cannot claim sampled reliability")
        sampled["model"] = MODEL
        text = describe(sampled, self.pair, check(sampled, self.pair, twice))
        self.assertIn("pass^2 100.00%, if", text)
        self.assertIn("All 2 made the same decisions in 30 of 30 cases", text)

        mixed = report(trials=2, sampled=True, adapter=iter_agent())
        text = describe(sampled, mixed, check(sampled, mixed, twice))
        self.assertIn("in 0 of 30 cases", text)

        scripted = report(trials=2)
        text = describe(
            SAMPLE | {"trials": 2}, scripted, check(SAMPLE | {"trials": 2}, scripted, Expected("all", REVISION, 2))
        )
        self.assertNotIn("pass^", text)

    def test_malformed_input_is_rejected_with_a_reason(self):
        for name in SAMPLE:
            self.rejected(check({k: v for k, v in SAMPLE.items() if k != name}, self.whole, ALL), f"lacks {name}")
        for change, word in [
            ({"api_url": "x"}, "unknown submission field api_url"),
            ({"arb_revision": "main"}, "arb_revision"),
            ({"command": ""}, "command"),
            ({"version": 1}, "version"),
            ({"suite": ["all"]}, "suite"),
            ({"model": {}}, "model name"),
            ({"model": MODEL | {"temperature": float("nan")}}, "JSON"),
        ]:
            self.rejected(check(SAMPLE | change, self.whole, ALL), word)
        for value in (None, [], "text"):
            self.rejected(check(value, self.whole, ALL))
        for value in (None, [], {}, {"manifest": None}, {"manifest": self.whole["manifest"]}):
            self.rejected(check(SAMPLE, value, ALL), "the report")

    def test_command_line_reads_and_never_runs_the_submission(self):
        with TemporaryDirectory() as folder:
            marker, one, two = (Path(folder) / name for name in ("ran", "submission.json", "report.json"))
            two.write_text(dump(self.whole), encoding="utf-8")

            def call(submission, *options):
                one.write_text(submission if type(submission) is str else json.dumps(submission), encoding="utf-8")
                out, err = StringIO(), StringIO()
                forbidden = AssertionError("a submission is data")
                with (
                    redirect_stdout(out),
                    redirect_stderr(err),
                    patch("subprocess.Popen", side_effect=forbidden),
                    patch("os.system", side_effect=forbidden),
                    patch("socket.socket", side_effect=forbidden),
                    patch("importlib.util.spec_from_file_location", side_effect=forbidden),
                ):
                    code = main([str(one), str(two), "--suite", "all", "--revision", REVISION, *options])
                return code, out.getvalue(), err.getvalue()

            command = f"touch {marker} # https://example.invalid/agent.py"
            code, out, _ = call(SAMPLE | {"command": command})
            self.assertEqual(code, 0)
            self.assertIn(command, out)
            self.assertFalse(marker.exists())
            self.assertEqual(call(SAMPLE, "--trials", "2")[0], 1)
            code, out, _ = call(SAMPLE | {"command": "\x1b[2Jcleared", "\x1b[31m": 1})
            self.assertEqual(code, 2)
            self.assertNotIn("\x1b", out)
            code, _, err = call('{"schema": 1, "schema": 2}')
            self.assertEqual((code, err), (2, "Submission unavailable: Duplicate key schema\n"))


def iter_agent():
    """An agent whose second trial of a case checks the request first."""
    starts = 0

    def agent(view):
        nonlocal starts
        if not view["history"]:
            starts += 1
            if starts % 2:
                return "check_request"
        return decide(view)

    return agent
