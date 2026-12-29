from unittest import TestCase

from arb_recovery_lab.diagnose import EXAMPLES, compare
from arb_recovery_lab.report import run, verify
from arb_recovery_lab.scenarios import Case


class Diagnosis(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = run("all", policies=sorted({x[0] for x in EXAMPLES}))
        verify(cls.report)

    def test_hidden_extra_payment(self):
        s = compare(self.report, *EXAMPLES[4])
        self.assertIn("Identical recovery actions and tool replies", s)
        self.assertIn("duplicate_payment", s)
        self.assertIn("2 paid by C,B", s)

    def test_cache_changes_the_reply(self):
        s = compare(self.report, *EXAMPLES[1])
        self.assertIn("First different reply", s)
        self.assertIn("cached", s)
        self.assertIn("duplicate_payment", s)

    def test_different_decision(self):
        s = compare(self.report, *EXAMPLES[0])
        self.assertIn("First different action at recovery step 1", s)
        self.assertIn("notify", s)

    def test_unavailable_trial_names_the_request_and_choices(self):
        for trial in (0, 2):
            with self.subTest(trial=trial), self.assertRaisesRegex(
                ValueError, rf"Trial {trial} .*available trials.*[(]1[)]"
            ):
                compare(self.report, *EXAMPLES[2], trial=trial)

    def test_multiple_trials_come_from_the_report(self):
        policy, before, after = EXAMPLES[2]
        report = run("all", policies=[policy], trials=3)
        verify(report)
        self.assertEqual(compare(report, policy, before, after, 3), compare(self.report, *EXAMPLES[2]))
        with self.assertRaisesRegex(ValueError, r"Trial 4 .*available trials.*[(]1, 2, 3[)]"):
            compare(report, policy, before, after, 4)

    def test_missing_policy_or_case_is_not_a_trial_error(self):
        policy, before, after = EXAMPLES[2]
        with self.assertRaisesRegex(ValueError, "Unknown policy.*missing"):
            compare(self.report, "missing", before, after, 2)
        with self.assertRaisesRegex(KeyError, "missing"):
            compare(self.report, policy, "missing", after, 2)

    def test_mismatched_pairs_rejected(self):
        with self.assertRaises(ValueError):
            compare(
                self.report, "payment-first", "posted-retained-same-lost", "absent-revoked-same-lost"
            )

    def test_custom_cases_with_another_difference_cannot_measure_receipt_effects(self):
        data = run(
            cases=[Case("original", receipt="delivered"), Case("other", request="cancel")],
            policies=["ignore-user"],
        )
        self.assertIsNone(verify(data)[0]["new_failures"])
