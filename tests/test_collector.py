from copy import deepcopy
import unittest

from examples.collector import deliver
from recovery_bench.demo import examples

try:
    from opentelemetry.sdk.trace.export import SpanExportResult
except ImportError:
    SpanExportResult = None


class Collector:
    def __init__(self):
        self.spans = []

    def export(self, spans):
        self.spans.extend(spans)
        return SpanExportResult.SUCCESS


class Delivery(unittest.TestCase):
    def test_default_disabled(self):
        self.assertEqual(deliver(examples()), "disabled")

    @unittest.skipUnless(SpanExportResult, "optional OpenTelemetry SDK")
    def test_correlated_and_minimal(self):
        rows = examples()
        rows[0].update(prompt="private-marker", customer="private-marker")
        collector = Collector()
        self.assertEqual(deliver(rows, collector), "sent")
        parents = {s.context.trace_id: s for s in collector.spans if s.parent is None}
        self.assertEqual(len(parents), 4)
        self.assertEqual(len(collector.spans), 12)
        for span in collector.spans:
            self.assertNotIn("private-marker", span.to_json())
            if span.parent:
                self.assertEqual(span.parent.span_id, parents[span.context.trace_id].context.span_id)
                self.assertIn("arb.evaluator.effects_added", span.attributes)
            else:
                self.assertIn("arb.agent.decisions", span.attributes)

    @unittest.skipUnless(SpanExportResult, "optional OpenTelemetry SDK")
    def test_bad_evidence_and_failed_delivery_do_not_regrade(self):
        collector = Collector()
        rows = examples()
        original = deepcopy(rows)
        collector.export = lambda spans: SpanExportResult.FAILURE
        self.assertEqual(deliver(rows, collector), "failed")

        def broken(spans):
            raise OSError("private-marker")
        collector.export = broken
        self.assertEqual(deliver(rows, collector), "failed")
        self.assertEqual(rows, original)
        del rows[-1]["evidence"]["service"]
        self.assertEqual(deliver(rows, collector), "incomplete")
        self.assertFalse(collector.spans)
