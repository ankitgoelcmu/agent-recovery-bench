"""Synthetic pilot records only."""
import contextlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from examples import pilot_summary as pilot


def attempt(team, **changes):
    return dict(team=team, version="1.0.0rc4", minutes=12, result="fail", obstacle="none",
                help="docs", own_agent=True, consent=True, ci="not_run", regression="none",
                keep_ci="yes", reason="coverage") | changes


class PilotSummary(unittest.TestCase):
    def run_cli(self, raw):
        with TemporaryDirectory() as private:
            path = Path(private) / "secret-name"
            path.write_text(raw)
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = pilot.main([str(path)])
            self.assertNotIn(str(path), out.getvalue() + err.getvalue())
            return code, out.getvalue(), err.getvalue()

    def test_setup_stops_and_verified_failures(self):
        rows = [attempt(11), attempt(12, minutes=30, result="pass", ci="ran", keep_ci="no"),
                attempt(13, minutes=5, result="stopped", own_agent=False, obstacle="install")]
        summary = pilot.summarize(rows)
        self.assertEqual(summary["consented_teams"], 3)
        self.assertEqual(summary["valid_results"], 2)
        self.assertEqual(summary["own_agent_attempts"], 2)
        self.assertEqual(summary["valid_under_30_minutes"], 1)
        self.assertEqual(summary["categories"]["keep_ci"], {"yes": 2, "no": 1})
        self.assertEqual(summary["ran_ci"], 1)
        self.assertEqual(summary["blocked_promotion"], 0)

    def test_later_run_is_not_another_block(self):
        rows = [attempt(1, ci="later_rerun", regression="deliberate"),
                attempt(2, ci="cycle_repeated", regression="both"),
                attempt(3, ci="blocked", regression="unplanned")]
        summary = pilot.summarize(rows)
        self.assertEqual(summary["blocked_promotion"], 3)
        self.assertEqual(summary["verified_repair"], 2)
        self.assertEqual(summary["repeated_block_and_repair"], 1)
        self.assertEqual(summary, pilot.summarize(rows[::-1]))

    def test_consent_and_private_values(self):
        row = attempt(98765, version="a" * 40, minutes=17.38)
        hidden = attempt(2, consent=False, ci="cycle_repeated", regression="both")
        code, out, err = self.run_cli(json.dumps([row, hidden]))
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(json.loads(out), pilot.summarize([row]))
        for token in ("98765", "17.38", "a" * 40):
            self.assertNotIn(token, out)
        self.assertEqual(self.run_cli(json.dumps([hidden]))[:2], (2, ""))

    def test_invalid_records_suppress_partial_summary(self):
        for change in (dict(consent="false"), dict(team=True), dict(minutes=True),
                       dict(minutes=-1), dict(minutes=float("nan")), dict(minutes=float("inf")),
                       dict(ci="blocked"), dict(regression="unplanned"), dict(result="stopped"),
                       dict(own_agent=False), dict(company="secret-name"), dict(help="secret-name")):
            with self.subTest(change=change):
                code, out, err = self.run_cli(json.dumps([attempt(1), attempt(2) | change]))
                self.assertEqual((code, out), (2, ""))
                self.assertNotIn("secret-name", err)

    def test_no_duplicate_teams_or_fields(self):
        raw = json.dumps([attempt(1)])
        for bad in ("[]", "{}", "[{}]", json.dumps([attempt(1), attempt(1)]),
                    raw.replace('"consent": true', '"consent": false, "consent": true')):
            self.assertEqual(self.run_cli(bad)[:2], (2, ""))

    def test_template_requires_explicit_consent(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(pilot.main(["--template"]), 0)
        row, = json.loads(out.getvalue())
        self.assertEqual(set(row), set(attempt(1)))
        self.assertIs(row["consent"], False)
        self.assertIn("cycle_repeated", err.getvalue())
