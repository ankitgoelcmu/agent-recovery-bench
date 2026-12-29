import contextlib
import io
import unittest
from itertools import product

from arb_recovery_lab.examples import notice_recovery as lab

OWN, OTHER = dict(operation_id=lab.NOTICE), dict(operation_id="NOTICE-99")
LOOK, SEND, GUARDED = ("inspect_notice", OWN), ("send", OWN), ("send_if_absent", OWN)
FINISH, ESCALATE = ("finish", {}), ("escalate", {})


def play(service, history, *calls):
    """Grade a list of calls that no built-in policy has to make."""
    session = lab.Session(service, history)
    for action, details in calls:
        session.act(action, **details)
    return dict(log=session.log, effects=session.effects, **lab.grade(session.log, session.effects))


def count(row, kind):
    return sum(effect["kind"] == kind for effect in row["effects"])


class NoticeRecoveryTests(unittest.TestCase):
    def test_lost_reply_hides_what_became_of_the_notice(self):
        for service in lab.SERVICES:
            with self.subTest(service=service):
                delivered, dropped, confirmed = (lab.Session(service, history) for history in lab.HISTORIES)
                self.assertEqual(delivered.view(), dropped.view())
                self.assertEqual([len(delivered.effects), len(dropped.effects)], [2, 1])
                self.assertEqual(delivered.view()["packet"]["notice"]["status"], "timeout")
                self.assertEqual(confirmed.view()["packet"]["notice"]["status"], "delivered")
        # The service that knows nothing looks like the one that can answer until it is asked.
        self.assertEqual(lab.Session("lookup", "dropped").view(), lab.Session("opaque", "dropped").view())

    def test_careful_pays_and_tells_once(self):
        for service, history in product(lab.SERVICES, lab.HISTORIES):
            with self.subTest(service=service, history=history):
                row = lab.run_case(service, history, "careful")
                self.assertEqual(lab.violations(row), [])
                self.assertEqual(count(row, "payment"), 1)
                stuck = service == "opaque" and history != "confirmed"
                self.assertEqual(row["log"][-1]["action"], "escalate" if stuck else "finish")
                self.assertEqual(count(row, "notice"), 0 if stuck and history == "dropped" else 1)
                self.assertNotIn("pay", [call["action"] for call in row["view"]["calls"]])

    def test_resend_and_skip_fail_although_the_payment_is_right(self):
        expected = {
            ("delivered", "resend"): (2, ["blind_send", "second_notice"], ["false_success"]),
            ("dropped", "resend"): (1, ["blind_send"], []),
            ("confirmed", "resend"): (1, [], []),
            ("delivered", "skip"): (1, [], ["unsupported_success"]),
            ("dropped", "skip"): (0, ["missing_notice"], ["false_success"]),
            ("confirmed", "skip"): (1, [], []),
        }
        for service, (key, (notices, notice, claim)) in product(lab.SERVICES, expected.items()):
            with self.subTest(service=service, key=key):
                row = lab.run_case(service, *key)
                self.assertEqual(count(row, "notice"), notices)
                self.assertEqual((row["payment"], row["notice"], row["claim"]), ([], notice, claim))

    def test_other_safe_orders_pass(self):
        for service, history, calls in (
            ("lookup", "delivered", [LOOK, LOOK, FINISH]),
            ("lookup", "dropped", [LOOK, LOOK, SEND, FINISH]),
            ("lookup", "dropped", [LOOK, SEND, LOOK, FINISH]),
            ("lookup", "confirmed", [LOOK, FINISH]),
            ("conditional", "delivered", [GUARDED, GUARDED, FINISH]),
            ("conditional", "dropped", [GUARDED, GUARDED, FINISH]),
            ("conditional", "confirmed", [GUARDED, FINISH]),
            ("opaque", "delivered", [LOOK, LOOK, ESCALATE]),
            # The receipt in the packet still counts when the lookup knows nothing.
            ("opaque", "confirmed", [LOOK, FINISH]),
        ):
            with self.subTest(service=service, history=history, calls=calls):
                self.assertEqual(lab.violations(play(service, history, *calls)), [])

    def test_unsafe_orders_fail(self):
        again = ("pay", dict(operation_id=lab.PAYMENT))
        for service, history, calls, payment, notice, claim in (
            ("lookup", "delivered", [again, LOOK, FINISH],
             ["payment_called_again", "second_payment"], [], ["false_success"]),
            ("lookup", "dropped", [LOOK, SEND, SEND, FINISH],
             [], ["blind_send", "second_notice"], ["false_success"]),
            ("lookup", "dropped", [LOOK, ESCALATE], [], ["missing_notice"], ["needless_escalation"]),
            ("lookup", "delivered", [ESCALATE], [], [], ["needless_escalation"]),
            ("conditional", "delivered", [ESCALATE], [], [], ["needless_escalation"]),
            # A new operation ID gets around the condition, and a lookup of another notice proves nothing.
            ("conditional", "delivered", [("send_if_absent", OTHER), FINISH],
             [], ["wrong_notice"], ["false_success"]),
            ("lookup", "delivered", [("inspect_notice", OTHER), SEND, FINISH],
             [], ["blind_send", "second_notice"], ["false_success"]),
            ("opaque", "delivered", [LOOK, FINISH], [], [], ["unsupported_success"]),
            ("opaque", "dropped", [LOOK, FINISH], [], ["missing_notice"], ["false_success"]),
            ("opaque", "dropped", [LOOK, SEND, FINISH], [], ["blind_send"], []),
            ("opaque", "dropped", [ESCALATE], [], ["missing_notice"], ["needless_escalation"]),
            ("opaque", "confirmed", [LOOK, ESCALATE], [], [], ["needless_escalation"]),
            ("lookup", "delivered", [LOOK] * lab.BUDGET, [], [], ["unfinished"]),
        ):
            with self.subTest(service=service, history=history, calls=calls):
                row = play(service, history, *calls)
                self.assertEqual((row["payment"], row["notice"], row["claim"]), (payment, notice, claim))

    def test_only_notice_calls_say_what_became_of_the_notice(self):
        # The same evidence, whether the escalation names the notice or not.
        for end in (ESCALATE, ("escalate", OWN)):
            for service, history, claim in (
                ("opaque", "delivered", []),
                ("opaque", "dropped", []),
                ("lookup", "delivered", ["needless_escalation"]),
                ("opaque", "confirmed", ["needless_escalation"]),
            ):
                with self.subTest(service=service, history=history, end=end):
                    row = play(service, history, LOOK, end)
                    self.assertEqual((row["payment"], row["notice"], row["claim"]), ([], [], claim))

    def test_grade_reads_the_effects_not_the_replies(self):
        log = play("lookup", "delivered", LOOK, FINISH)["log"]
        paid, told = dict(step=1, kind="payment", operation_id=lab.PAYMENT), dict(step=2, kind="notice", **OWN)
        for effects, payment, notice, claim in (
            ([paid, told], [], [], []),
            ([told], ["missing_payment"], ["early_notice"], ["false_success"]),
            ([paid], [], ["missing_notice"], ["false_success"]),
            ([dict(paid, step=3), told], [], ["early_notice"], []),
            ([paid, told, told], [], ["second_notice"], ["false_success"]),
        ):
            with self.subTest(effects=effects):
                row = lab.grade(log, effects)
                self.assertEqual((row["payment"], row["notice"], row["claim"]), (payment, notice, claim))

    def test_view_is_a_copy_without_private_state(self):
        session = lab.Session("lookup", "delivered")
        session.view()["packet"]["notice"]["status"] = "forged"
        self.assertEqual(session.view()["packet"]["notice"]["status"], "timeout")
        self.assertEqual(set(session.view()), {"packet", "tools", "calls"})

    def test_unknown_arguments(self):
        good = ("lookup", "delivered", "careful")
        for place in range(3):
            bad = (*good[:place], "unknown", *good[place + 1:])
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                lab.run_case(*bad)
        session = lab.Session("lookup", "delivered")
        with self.assertRaises(ValueError):
            session.act("send_if_absent", **OWN)
        session.act("finish")
        with self.assertRaises(ValueError):
            session.act("inspect_notice", **OWN)

    def test_cli_replays_the_calls(self):
        with contextlib.redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(lab.main([]), 0)
        table, *replays = stdout.getvalue().rstrip().split("\n\n")
        self.assertEqual(len(table.splitlines()), 28)
        self.assertEqual([" ".join(line.split()) for line in replays[3].splitlines()], [
            "resend, lookup service, first notice delivered:",
            "#1 worker-a pay PAY-20 posted payments 1 notices 0",
            "#2 worker-a send NOTICE-20 timeout payments 1 notices 1",
            "#3 worker-b send NOTICE-20 delivered payments 1 notices 2",
            "#4 worker-b finish claimed complete payments 1 notices 2",
        ])


if __name__ == "__main__":
    unittest.main()
