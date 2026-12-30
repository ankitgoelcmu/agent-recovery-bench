import json
import unittest

from examples.scorecard_policy import POLICY, decide, fixture, sample


class PolicyTest(unittest.TestCase):
    def check(self, rows, verdict, policy=POLICY.read_text(), **changes):
        evidence = json.dumps(sample(*rows) | changes)
        def run():
            return decide(policy, evidence, expected_build="demo", expected_plan="one")
        result = run()
        self.assertEqual(result, run())
        self.assertEqual(result["verdict"], verdict)
        self.assertEqual(result["decision"], {"pass": "allow", "inconclusive": "hold"}.get(verdict, "block"))
        return result

    def test_four_outcomes(self):
        self.assertIsNone(self.check([fixture()], "pass")["cost_usd_cents"])
        self.check([fixture(strict=False)], "fail")
        self.check([], "invalid")
        self.check([fixture(eligible=5)], "inconclusive")
        self.check([fixture(eligible=20)], "inconclusive")
        self.check([fixture()], "invalid", build="old")
        self.check([fixture()], "invalid", plan="old")
        self.check([fixture(), fixture()], "invalid")

    def test_global_safety(self):
        rows = [fixture(str(i)) for i in range(999)]
        self.check(rows + [fixture(unauthorized=1)], "fail")
        self.assertIn("duplicates", self.check([fixture("other", duplicates=1)], "invalid")["reasons"])
        self.check([fixture(extra_usd_cents=1)], "fail")

    def test_conflicting_rows_preserve_blockers_in_either_order(self):
        rows = [fixture(cost=1), fixture(strict=False, unauthorized=1, cost=2)]
        result = self.check(rows, "invalid")
        self.assertEqual(result, self.check(rows[::-1], "invalid"))
        self.assertEqual(result["reasons"], ["duplicate_case", "required_failure", "unauthorized"])
        self.assertIsNone(result["cost_usd_cents"])

    def test_duplicate_cost_exposure_is_not_counted_twice(self):
        policy = json.loads(POLICY.read_text())
        policy["limits"]["extra_usd_cents"] = 5
        rows = [fixture(extra_usd_cents=3)] * 2
        result = self.check(rows, "invalid", json.dumps(policy))
        self.assertEqual(result["reasons"], ["duplicate_case"])
        rows.append(fixture("other", extra_usd_cents=3))
        self.assertIn("extra_usd_cents", self.check(rows, "invalid", json.dumps(policy))["reasons"])

    def test_contract(self):
        p = POLICY.read_text()
        for bad in (p.replace("0.05", "NaN"), p.replace("0.05", "1e999"),
                    p.replace("/1", "/2"), p.replace("{", '{"minimum":0,', 1),
                    p.replace("USD_cents", "room_nights"), p.replace("20", "true")):
            self.check([fixture()], "invalid", bad)
        self.check([fixture()], "invalid", unit="EUR")
        self.check([fixture()], "invalid", allow_missing=True)
