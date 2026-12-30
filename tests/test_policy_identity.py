import json
import unittest
from unittest.mock import patch

from examples.policy_identity import REGISTRY, decision, verify
from examples.scorecard_policy import POLICY, fixture, sample


class PolicyIdentity(unittest.TestCase):
    def setUp(self):
        self.meta = dict(build="demo", plan="one")
        self.data = json.dumps(sample(fixture()))
        self.key = ("strict-refund", "1.0.0")

    def test_same_verdict_different_identity(self):
        first, second = [decision(*key, self.data, **self.meta) for key in REGISTRY]
        self.assertEqual([first["decision"], second["decision"]], ["allow", "allow"])
        self.assertNotEqual(first["policy_sha256"], second["policy_sha256"])
        self.assertEqual(first, verify(json.dumps(first), *self.key, self.data, **self.meta))
        for key in (("unknown", "1.0.0"), ("strict-refund", "2"), ("high-volume-refund", "1.0.0")):
            with self.assertRaises(ValueError):
                verify(json.dumps(first), *key, self.data, **self.meta)

    def test_weakening_and_substitution(self):
        altered = json.loads(POLICY.read_text())
        altered["limits"]["duplicates"] = 1
        with patch.object(type(POLICY), "read_text", return_value=json.dumps(altered)):
            with self.assertRaises(ValueError):
                decision(*self.key, self.data, **self.meta)
        for key in REGISTRY:
            bad = json.dumps(sample(fixture(duplicates=1)))
            record = decision(*key, bad, **self.meta)
            self.assertEqual(record["decision"], "block")
            for changes in (dict(decision="allow"), dict(policy_sha256="0"*64), dict(version="0")):
                with self.assertRaises(ValueError):
                    verify(json.dumps(record | changes), *key, bad, **self.meta)
            with self.assertRaises(ValueError):
                verify(json.dumps(record), *key, json.dumps(sample(fixture(duplicates=2))), **self.meta)
