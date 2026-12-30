from importlib.util import find_spec
import unittest

from examples.handoff_contract import capture, verify


class HandoffContract(unittest.TestCase):
    def test_stale_and_lost_evidence(self):
        verify(capture("one"), "one")
        for edit in (lambda c: c["frames"].pop(),
                     lambda c: c["frames"][1].update(run="old"),
                     lambda c: c["frames"][1]["view"]["actions"].pop(),
                     lambda c: c["frames"][1]["view"]["history"].clear(),
                     lambda c: c["outcome"].pop("effects")):
            case = capture("one")
            edit(case)
            with self.assertRaises(ValueError):
                verify(case, "one")

    @unittest.skipUnless(find_spec("langgraph"), "optional LangGraph")
    def test_graph(self):
        verify(capture("one", graph=True), "one")
