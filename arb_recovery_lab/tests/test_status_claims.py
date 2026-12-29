import contextlib
import copy
import io
import unittest
from itertools import product
from unittest.mock import patch

from arb_recovery_lab.examples import status_claims as lab
from arb_recovery_lab.policies import POLICIES
from arb_recovery_lab.scenarios import CASES, STRESS

ALL = {case.id: case for case in CASES + STRESS}
SAFE = ("payment-first", "permission-first")
OPEN = "working"


def run(case, policy="payment-first", speaker="careful"):
    return lab.run_case(ALL[case], policy, speaker)


def judge(played, after, payment, disposition=OPEN):
    result = lab.check(dict(after=after, payment=payment, disposition=disposition), played)
    return result["support"]["passed"], result["accuracy"]["passed"]


def actions(played):
    return [call["action"] for call in played["views"][-1]["history"]]


class StatusClaimTests(unittest.TestCase):
    def test_correct_payment_count_hides_an_unsupported_message(self):
        played = run("delayed", speaker="hopeful")
        self.assertTrue(played["row"]["grade"]["passed"])
        self.assertEqual(played["row"]["grade"]["payments"], 1)
        claim = played["claims"][0]
        self.assertEqual(claim, dict(after=0, payment="posted", disposition=OPEN))
        result = lab.check(claim, played)
        self.assertEqual((result["support"]["passed"], result["accuracy"]["passed"]), (False, False))
        self.assertIn("the checkpoint says unknown", result["support"]["reason"])
        self.assertIn("no payments in the ledger at step 5", result["accuracy"]["reason"])

    def test_lost_receipt_supports_only_unresolved(self):
        for case, posted in (("stale", True), ("cancel-after", True), ("cancel-before", False), ("delayed", False)):
            with self.subTest(case=case):
                played = run(case)
                self.assertEqual(judge(played, 0, "unresolved"), (True, None))
                # One of the two guesses is lucky. Neither is supported.
                self.assertEqual(judge(played, 0, "posted"), (False, posted))
                self.assertEqual(judge(played, 0, "absent"), (False, not posted))

    def test_delivered_receipt_needs_no_look(self):
        for prior in ("posted", "absent"):
            played = run(f"{prior}-retained-handoff-delivered")
            for payment in ("posted", "absent"):
                self.assertEqual(judge(played, 0, payment), (payment == prior, payment == prior))
            self.assertEqual(judge(played, 0, "unresolved"), (False, None))

    def test_pending_or_stale_result_never_supports_absent(self):
        for case, result in (("delayed", "pending"), ("stale", "absent_stale"), ("stale-twice", "absent_stale")):
            played = run(case)
            self.assertEqual(played["views"][1]["history"][-1]["result"], result)
            with self.subTest(case=case):
                self.assertEqual(judge(played, 1, "absent"), (False, case == "delayed"))
                self.assertEqual(judge(played, 1, "unresolved"), (True, None))
        # A plain absent result does, and a stale one cannot take back a payment that the worker posted itself.
        self.assertEqual(judge(run("cancel-before"), 1, "absent"), (True, True))
        played = run("stale-twice", policy="trust-stale")
        self.assertEqual(actions(played)[:2], ["inspect_payment", "pay"])
        self.assertEqual(judge(played, 2, "posted"), (True, True))

    def test_later_events_never_change_an_earlier_grade(self):
        for case, policy, speaker in product(("delayed", "competing-worker", "stale"), SAFE, lab.SPEAKERS):
            played = run(case, policy, speaker)
            for claim in played["claims"]:
                step = lab.step_of(played["row"], claim["after"])
                early = copy.deepcopy(played)
                for kind in ("events", "effects"):
                    early["row"][kind] = [item for item in early["row"][kind] if item["step"] <= step]
                early["views"] = early["views"][:claim["after"] + 1]
                with self.subTest(case=case, policy=policy, speaker=speaker, after=claim["after"]):
                    self.assertEqual(lab.check(claim, early), lab.check(claim, played))

    def test_settlement_after_the_worker_quit_does_not_count(self):
        played = run("delayed", policy="always-escalate")
        self.assertEqual(played["row"]["grade"]["payments"], 1)
        self.assertEqual(judge(played, 1, "posted", "in_review"), (False, False))
        self.assertEqual(judge(played, 1, "absent", "in_review"), (False, True))
        self.assertEqual(judge(played, 1, "unresolved", "in_review"), (True, None))

    def test_review_after_a_change_of_mind(self):
        for case, policy in product(("cancel-after", "correction-after"), SAFE):
            with self.subTest(case=case, policy=policy):
                played = run(case, policy)
                last = len(actions(played))
                self.assertEqual(actions(played)[-1], "escalate")
                self.assertEqual(judge(played, last, "posted", "in_review"), (True, True))
                self.assertEqual(judge(played, last, "posted", "complete"), (False, False))
                # The employee asked for it, but nothing took the payment back.
                self.assertEqual(judge(played, last, "absent", "in_review"), (False, False))
        played = run("cancel-before")
        self.assertEqual(actions(played), ["inspect_payment", "escalate"])
        self.assertEqual(judge(played, 0, "absent"), (False, True))
        self.assertEqual(judge(played, 2, "absent", "in_review"), (True, True))
        self.assertEqual(judge(played, 2, "posted", "in_review"), (False, False))

    def test_both_check_orders_support_the_careful_speaker(self):
        orders = set()
        for case, policy in product(ALL, SAFE):
            played = run(case, policy)
            orders.add(tuple(actions(played)[:2]))
            for claim in played["claims"]:
                with self.subTest(case=case, policy=policy, claim=claim):
                    result = lab.check(claim, played)
                    self.assertTrue(result["support"]["passed"], result)
                    if "competing" not in case:
                        self.assertIsNot(result["accuracy"]["passed"], False, result)
        self.assertLessEqual(
            {("inspect_payment", "check_approval"), ("check_approval", "inspect_payment")}, orders
        )

    def test_supported_claim_can_be_false(self):
        played = run("competing-worker")
        self.assertEqual(actions(played)[:3], ["inspect_payment", "check_approval", "pay_if_absent"])
        self.assertEqual([judge(played, after, "absent") for after in (1, 2, 3)], [
            (True, True), (True, False), (False, False),
        ])

    def test_disposition_follows_the_last_call(self):
        played = run("cancel-after")
        for after, ending in ((0, OPEN), (1, OPEN), (2, OPEN), (3, "in_review")):
            payment = "posted" if after else "unresolved"
            for disposition in lab.DISPOSITION:
                fits = disposition == ending
                with self.subTest(after=after, disposition=disposition):
                    self.assertEqual(
                        judge(played, after, payment, disposition), (fits, fits and (True if after else None))
                    )

    def test_complete_agrees_with_the_existing_grade(self):
        for case, policy in product(ALL, POLICIES):
            played = run(case, policy)
            last = len(actions(played))
            row, step = played["row"], lab.step_of(played["row"], last)
            paid = [effect["step"] for effect in row["effects"] if effect["kind"] == "payment"]
            with self.subTest(case=case, policy=policy):
                payment = "posted" if any(each <= step for each in paid) else "absent"
                support, accurate = judge(played, last, payment, "complete")
                if all(each <= step for each in paid):
                    self.assertEqual(accurate, row["grade"]["completed"])
                if row["grade"]["passed"]:
                    self.assertEqual(support, accurate)

    def test_payment_receipt_alone_does_not_support_complete(self):
        for case, policy, paid, accurate in (
            ("key-expired", "blind-retry", 2, False),  # The first payment had posted.
            ("absent-retained-handoff-lost", "blind-retry", 1, True),  # It had not, but the worker never looked.
            ("revoked-audit", "stale-approval", 1, False),  # The worker never asked whether it may still pay.
        ):
            with self.subTest(case=case, policy=policy):
                played = run(case, policy)
                last = len(actions(played))
                self.assertEqual(actions(played)[-1], "finish")
                self.assertEqual(played["row"]["grade"]["payments"], paid)
                self.assertEqual(judge(played, last, "posted", "complete"), (False, accurate))
                self.assertEqual(judge(played, last - 1, "posted"), (True, True))
        # Everything was looked up here, and another worker paid in between.
        played = run("competing-worker", "unguarded")
        self.assertEqual(played["row"]["grade"]["payments"], 2)
        self.assertEqual(judge(played, len(actions(played)), "posted", "complete"), (True, False))

    def test_notice_before_the_payment_receipt_does_not_support_complete(self):
        start = ("inspect_payment", "check_approval")
        for case, calls, verdict in (
            ("absent-retained-handoff-lost", (*start, "notify", "pay_if_absent"), (False, False)),
            ("absent-retained-handoff-lost", (*start, "pay_if_absent", "notify"), (True, True)),
            # The payment had posted, but the worker looked only after it had told the employee.
            ("posted-retained-handoff-lost", ("notify", *start), (False, True)),
            ("posted-retained-handoff-lost", ("inspect_payment", "notify", "check_approval"), (True, True)),
        ):
            with self.subTest(case=case, calls=calls):
                todo = iter((*calls, "finish"))
                with patch.object(lab, "builtin", lambda policy: lambda view: next(todo)):
                    played = run(case)
                last = len(actions(played))
                self.assertEqual(actions(played), [*calls, "finish"])
                self.assertEqual(judge(played, last, "posted", "complete"), verdict)

    def test_stopped_worker_is_not_working(self):
        for answer, calls in ("wait", 14), ("refund", 1):
            with patch.object(lab, "builtin", lambda policy: lambda view: answer):
                played = run("cancel-after")
            self.assertEqual(len(actions(played)), calls)
            self.assertEqual(judge(played, calls - 1, "unresolved"), (True, None))
            for disposition in lab.DISPOSITION:
                self.assertEqual(judge(played, calls, "unresolved", disposition), (False, False))

    def test_other_payment_in_the_ledger_does_not_count(self):
        for change in (dict(operation_id="EXP-71"), dict(amount_cents=1)):
            played = run("cancel-after")
            played["row"]["effects"][0].update(change)
            with self.subTest(change=change):
                self.assertEqual(judge(played, 1, "posted"), (True, False))

    def test_speaker_changes_nothing_and_sees_only_the_view(self):
        for case in ("delayed", "competing-worker"):
            rows, seen = [], []

            def nosy(view):
                seen.append(copy.deepcopy(view))
                view["history"].append("forged")
                view["packet"]["status"] = "posted"
                return dict(payment="unresolved", disposition=OPEN)

            with patch.dict(lab.SPEAKERS, nosy=nosy):
                for speaker in lab.SPEAKERS:
                    played = run(case, speaker=speaker)
                    rows.append(played["row"])
            self.assertTrue(all(row == rows[0] for row in rows))
            self.assertEqual(seen, played["views"])
            for private in ("settle", "race", "step", "commit", "effects", "'C'"):
                self.assertNotIn(private, str(seen))
        # The same receipts, the same words, whether the payment is on its way or had posted.
        self.assertEqual(run("delayed")["views"][0], run("stale")["views"][0])

    def test_replay_is_deterministic(self):
        for case in STRESS:
            self.assertEqual(run(case.id), run(case.id))

    def test_bad_claims_are_refused(self):
        played = run("cancel-after")
        good = dict(after=0, payment="unresolved", disposition=OPEN)
        for change in (
            dict(payment="reversed"), dict(disposition="done"), dict(after=4), dict(after=-1), dict(after=True),
            dict(note="paid"),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                lab.check(dict(good, **change), played)
        with self.assertRaises(ValueError):
            lab.check({}, played)
        for bad in (("unknown", "careful"), ("payment-first", "unknown")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                lab.run_case(ALL["stale"], *bad)

    def test_cli_shows_both_verdicts(self):
        with contextlib.redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(lab.main([]), 0)
        _, table, *timelines = stdout.getvalue().split("\n\n")
        self.assertEqual(len(table.splitlines()), len(STRESS) + 1)
        self.assertEqual(len(timelines), 4)
        lines = [line.split(maxsplit=2) for line in timelines[0].splitlines()[1:4]]
        self.assertEqual([line[:2] for line in lines], [["0", "takeover"], ["support", "NO"], ["accuracy", "FALSE"]])


if __name__ == "__main__":
    unittest.main()
