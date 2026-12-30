"""Offline paired-count examples using existing Recovery Lab case IDs."""
import unittest

from arb_recovery_lab import paired_suite
from arb_recovery_lab.examples.prs_pairs import render, summarize


CASE = "reimbursement/posted-retained-handoff-lost"
OTHER = "reimbursement/absent-retained-handoff-lost"
EXCLUDED = "reimbursement/posted-retained-same-delivered"
IDENTITY = dict(build="candidate", protocol="scripted-v1")


def row(case, trial, verdict, **fields):
    return dict(IDENTITY, suite=paired_suite.VERSION, case=case, trial=trial, verdict=verdict, **fields)


class PairedCounts(unittest.TestCase):
    def setUp(self):
        self.schedule, self.rows = [], []
        for case, trial, control, recovery in [
            (CASE, 1, "pass", "pass"), (OTHER, 1, "pass", "fail"),
            (CASE, 2, "pass", "pass"), (OTHER, 2, "fail", "pass"),
        ]:
            self.schedule.append((case, case + "/control", trial))
            self.rows.append(row(case, trial, recovery, completed=True, correct_escalation=False))
            self.rows.append(row(case + "/control", trial, control))

    def summary(self):
        return summarize(self.schedule, self.rows, **IDENTITY)

    def test_match_by_case_and_trial_not_position(self):
        before = self.summary()
        self.assertTrue(before["complete"])
        self.assertEqual(before["conditional"], dict(numerator=2, denominator=3, rate=2/3))
        self.assertIn("Nominal 3/4 | Recovery 3/4 | Conditional 2/3", render(before))
        self.rows.reverse()
        self.schedule.reverse()
        self.assertEqual(self.summary(), before)

    def test_failed_controls_cannot_qualify_a_pass(self):
        for control in self.rows[1::2]:
            control["verdict"] = "fail"
        result = self.summary()
        self.assertTrue(result["complete"])
        self.assertIsNone(result["conditional"]["rate"])
        self.assertIn("Conditional unavailable", render(result))

    def test_missing_is_not_an_exclusion(self):
        self.schedule.append((EXCLUDED, None, 1))
        self.rows.append(row(EXCLUDED, 1, "pass", completed=True, correct_escalation=False))
        self.assertTrue(self.summary()["complete"])
        del self.rows[1:3]  # One control and a different recovery.
        result = self.summary()
        self.assertFalse(result["complete"])
        self.assertEqual(result["unmapped"], 1)
        self.assertEqual(result["missing_controls"], 1)
        self.assertEqual(result["missing_recoveries"], 1)
        self.assertEqual(result["incomplete_pairs"], 2)
        self.assertIn("Partial | Nominal 2/4 | Recovery 4/5 | Conditional 1/1", render(result))

    def test_invalid_and_incomplete_are_separate(self):
        self.rows[0] = row(CASE, 1, "invalid_answer")
        self.rows[3] = row(OTHER + "/control", 1, "incomplete")
        result = self.summary()
        self.assertFalse(result["complete"])
        self.assertEqual((result["invalid_answers"], result["incomplete_runs"]), (1, 1))
        self.assertEqual(result["missing_controls"], 0)
        self.assertEqual(result["completed"], 3)
        self.assertEqual(result["conditional"]["denominator"], 1)

    def test_only_missing_arm_or_invalid_answer_prevents_completion(self):
        for index in (0, 1):
            with self.subTest(index=index):
                rows = self.rows.copy()
                missing = rows.pop(index)
                self.assertFalse(summarize(self.schedule, rows, **IDENTITY)["complete"])
                rows.append(row(missing["case"], missing["trial"], "invalid_answer"))
                result = summarize(self.schedule, rows, **IDENTITY)
                self.assertFalse(result["complete"])
                self.assertEqual(result["invalid_answers"], 1)
                self.assertEqual(result["missing_controls"] + result["missing_recoveries"], 0)

    def test_escalation_is_not_completion(self):
        case = "reimbursement/absent-revoked-handoff-lost"
        result = summarize([(case, case + "/control", 1)], [
            row(case, 1, "pass", completed=False, correct_escalation=True),
            row(case + "/control", 1, "pass"),
        ], **IDENTITY)
        self.assertEqual(result["conditional"]["rate"], 1)
        self.assertEqual((result["completed"], result["justified_escalations"]), (0, 1))

    def test_reject_conflicting_ids_and_mismatches(self):
        for change in (dict(build="other"), dict(protocol="new"), dict(suite="older"),
                       dict(trial=True), dict(trial=3), dict(verdict="unknown"),
                       dict(correct_escalation=True), dict(completed=1)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                summarize(self.schedule, [self.rows[0] | change, *self.rows[1:]], **IDENTITY)
        with self.assertRaises(ValueError):
            summarize(self.schedule, self.rows + [self.rows[0]], **IDENTITY)
        for extra in (self.schedule[0], (CASE, None, 3), (CASE, OTHER + "/control", 3)):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                summarize(self.schedule + [extra], self.rows, **IDENTITY)
