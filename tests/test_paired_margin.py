import unittest
from examples.paired_margin import compare


class Margin(unittest.TestCase):
    def setUp(self):
        self.p = dict(metric="conditional", direction="higher", confidence="0.95", margin="0.02",
                      protocol="v1", unit="rate", pairs=[["a", "1", "control", True]])
        self.a = dict(self.p, build="a")
        self.b = dict(self.p, build="b")
        self.i = dict(self.p, builds=["a", "b"], sufficient=True, bounds=["0", "0.01"])

    def test_edges(self):
        for lo, hi, result in [("-0.01", "0.01", "meets_margin"), ("-0.03", "0.01", "inconclusive"),
                               ("-0.05", "-0.03", "regression"), ("-0.02", "0", "inconclusive"),
                               ("-0.04", "-0.02", "inconclusive"), ("NaN", "0", "invalid"),
                               ("-0.019999999999999999999", "0", "meets_margin")]:
            got = compare(self.p, self.a, self.b, dict(self.i, bounds=[lo, hi]))
            self.assertEqual(got["finding"], result)
            self.assertNotIn("decision", got)

    def test_alignment(self):
        for update in (dict(pairs=[]), dict(pairs=self.p["pairs"]*2), dict(protocol="v2"),
                       dict(direction="lower"), dict(pairs=[["a", "1", "other", True]])):
            self.assertEqual(compare(self.p, self.a, self.b | update, self.i)["finding"], "invalid")
        self.b["pairs"] = [["a", "1", "control", False]]
        change = compare(self.p, self.a, self.b, self.i)
        self.assertEqual((change["finding"], change["lost"]), ("inconclusive", 1))
        self.assertEqual(compare(self.p, self.a, self.a, self.i)["finding"], "invalid")
