import json
from pathlib import Path
import tempfile
import unittest

from examples.incident_replay import SAMPLE, convert, replay


class Replay(unittest.TestCase):
    def test_unknown_and_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "safe.json"
            convert(json.dumps(SAMPLE), path)
            result = json.loads(path.read_text())
            self.assertEqual(result["events"], SAMPLE)
            self.assertEqual(result["unsafe_retries"], [2])
            self.assertEqual(result["observed_credits"], 1)
            self.assertIsNone(result["total_credits"])
            rows = [SAMPLE[0] | dict(credits=0), SAMPLE[1] | dict(reply="absent"), SAMPLE[2]]
            result = replay(json.dumps(rows))
            self.assertEqual((result["total_credits"], result["unsafe_retries"]), (1, []))

    def test_reject_before_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "invalid"
            for edit in (dict(credential="private"), dict(action="private"), dict(reply="private"),
                         dict(step=True), dict(step=2), dict(credits="private"), dict(credits=False)):
                with self.assertRaises(ValueError):
                    convert(json.dumps([SAMPLE[0] | edit]), path)
                self.assertFalse(path.exists())
