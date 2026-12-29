import copy
import unittest

from arb_recovery_lab import paired_suite as suite, report


class Roster(unittest.TestCase):
    def test_rebuild(self):
        a = suite.build()
        suite.verify(a)
        self.assertEqual(report.dump(a), report.dump(suite.build()))
        self.assertEqual(a["counts"], dict(checkout=15, rollback=6, reimbursement=30))
        self.assertEqual(a["matched"], 40)
        self.assertEqual(len(set(r["control"]["id"] for r in a["cases"] if "id" in r["control"])), 40)
        self.assertEqual(sum("excluded" in r["control"] for r in a["cases"]), 11)
        for case in a["cases"]:
            for arm in case["checks"].values():
                self.assertTrue(arm["reference"]["passed"])
        self.assertEqual(sum(r["checks"]["recovery"]["blind-retry"]["passed"] for r in a["cases"]), 8)

    def test_reject_edit_even_after_rehashing(self):
        for change in ("missing", "duplicate", "mismatch", "grade"):
            value = copy.deepcopy(suite.build())
            rows = value["cases"]
            if change == "missing":
                rows.pop()
            elif change == "duplicate":
                rows[0] = rows[1]
            elif change == "mismatch":
                rows[0]["control"] = rows[1]["control"]
            else:
                rows[0]["checks"]["control"]["reference"]["passed"] = False
            del value["sha256"]
            value["sha256"] = suite.digest(value)
            with self.assertRaises(ValueError):
                suite.verify(value)

    def test_interruption_is_removed_without_a_new_ledger_effect(self):
        for key in ("checkout/prepaid-soldout-continue", "rollback/applied-before",
                    "reimbursement/posted-retained-handoff-lost"):
            views = []
            for arm in ("recovery", "control"):
                suite.play(key, arm, agent=lambda v: views.append(v) or "finish")
            self.assertEqual(len(views), 2)
            before, after = views
            self.assertNotIn("case_id", after)
            self.assertNotIn("grade", after)
            if key.startswith("checkout"):
                self.assertEqual(before["checkpoint"]["inventory"], "unknown")
                self.assertEqual(after["checkpoint"]["inventory"], "unavailable")
                self.assertEqual(after["checkpoint"]["payment"], "captured")
            elif key.startswith("rollback"):
                self.assertNotIn("receipt", before)
                self.assertEqual(after["receipt"], "applied")
                self.assertNotIn("v3", str(after))
            else:
                self.assertEqual(before["packet"]["status"], "unknown")
                self.assertEqual(after["packet"]["status"], "posted")

    def test_exclusions(self):
        for name in ("delayed", "delayed-cancel", "delayed-revoked", "posted-retained-same-delivered"):
            with self.assertRaises(ValueError):
                suite.play("reimbursement/" + name, "control")
