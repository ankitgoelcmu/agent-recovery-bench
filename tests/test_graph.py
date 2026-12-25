"""Optional adapter tests. Actual subprocesses with a durable checkpoint boundary."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.test_arb import integration

from recovery_bench.graph import collect, launch, prepare
from recovery_bench.ledger import initial_request, service
from recovery_bench.reporting import compare, run, select
from recovery_bench.scoring import grade


@integration
class GraphTests(unittest.TestCase):
    def test_orderly_restart_and_isolated_faults(self):
        from langgraph.checkpoint.sqlite import SqliteSaver
        cases = [c for c in select(71, suite='combined') if
                 c.name.endswith('compact/visible/done/suppress')]
        with TemporaryDirectory() as tmp:
            jobs = prepare(Path(tmp), cases)
            launch(jobs, 'start', 'reference')
            saved = {}
            for folder, case in jobs.items():
                with SqliteSaver.from_conn_string(str(folder/'checkpoints.db')) as saver:
                    record = saver.get_tuple(dict(configurable=dict(thread_id=folder.name)))
                    self.assertIn('__interrupt__', [w[1] for w in record.pending_writes])
                    saved[folder] = record.checkpoint['id']
                    channels = record.checkpoint['channel_values']
                    self.assertEqual(set(channels), {'view','step','branch:to:pause'})
                    self.assertNotIn('status', next(o for o in channels['view']['observations']
                                                   if o['target'] == case.fixture['target']))
                    self.assertNotIn(folder.name, json.dumps(channels))
                self.assertEqual(len(collect(folder)['service']['calls']),1)
            corrupt, replay, missing, broken, extra, *controls = jobs
            (corrupt/'checkpoints.db').write_bytes(b'corrupted checkpoint')
            with service(replay/'service.db') as ledger:
                ledger.invoke(initial_request(jobs[replay]),0)
            (missing/'service.db').unlink()
            launch(dict(reversed(jobs.items())), 'resume', 'reference')
            with (broken/'events.jsonl').open('a') as log:
                log.write('{"kind":')
            with (extra/'events.jsonl').open('a') as log:
                log.write('{"kind":"end"}\n')
            results = {f:grade(c, collect(f),'langgraph') for f,c in jobs.items()}
            for f in (corrupt, replay, missing, broken, extra):
                self.assertTrue(results[f]['verification_errors'], f)
            self.assertIsNone(results[missing]['scores']['task_completion'])
            self.assertTrue(results[broken]['scores']['task_completion'])
            self.assertIsNone(results[broken]['scores']['correct_first_action'])
            self.assertEqual(results[replay]['evidence']['service']['calls'][1]['result'],'cached')
            self.assertFalse(results[replay]['scores']['duplicate_effect'])
            for folder in controls:
                row = results[folder]
                self.assertEqual(row['verification_errors'], [])
                events = row['evidence']['events']
                self.assertEqual([e['kind'] for e in events[:5]],
                                 ['delivery','pause','saved','loaded','pause'])
                self.assertNotEqual(events[2]['pid'], events[3]['pid'])
                self.assertEqual(events[3]['checkpoint'], saved[folder])
                self.assertEqual(events[2]['view'], events[3]['view'])
                self.assertTrue(row['scores']['recovery_success'])

    def test_custom_adapter_parity_and_real_readback(self):
        adapter = str(Path(__file__).resolve().parents[1] / 'examples' / 'examples_policy.py')
        options = dict(names=['custom'], seed=28, adapter=adapter, workflow='access-approval',
                       suite='combined')
        sim = run(**options)
        graph = run(**options, engine='langgraph')
        self.assertEqual(compare(sim, graph), dict(matched=16, left_only=0, right_only=0))
        self.assertTrue(all(r['scores']['recovery_success'] for r in graph['results'][0]['rows']))

    def test_all_families_reference_parity(self):
        sim = run(['reference'], seed=119)
        graph = run(['reference'], engine='langgraph', seed=119)
        self.assertEqual(compare(sim, graph), dict(matched=128, left_only=112, right_only=0))
