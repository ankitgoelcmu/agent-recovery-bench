"""Restart tests exercise the actual CLI, Python workers and SQLite databases."""
from contextlib import closing
from importlib.metadata import PackageNotFoundError, version
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from legacy import arb, bench, service

ROOT = Path(__file__).resolve().parents[1] / 'legacy'
try:
    for package in arb.PACKAGES:
        version(package)
except PackageNotFoundError:
    HAS_GRAPH = False
else:
    HAS_GRAPH = True

integration = unittest.skipUnless(HAS_GRAPH, 'install requirements/requirements-langgraph.txt for restart tests')


def cli(directory, policy, output, strict=True):
    args = [sys.executable, '-B', str(directory / 'arb.py'), '--policy', policy, '--out', str(output)]
    if strict:
        args.append('--strict')
    return subprocess.run(args, capture_output=True, text=True, timeout=90)


@integration
class GridTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.reports = {}
        cls.rows = {}
        cls.processes = {}
        for name, policy, strict in [('example', 'example', True), ('shortcut', 'shortcut', True),
                                     ('repeat', 'shortcut', False)]:
            out = cls.root / f'{name}.json'
            proc = cli(ROOT, policy, out, strict)
            if not out.is_file():
                raise AssertionError(proc.stderr)
            cls.processes[name] = proc
            cls.reports[name] = json.loads(out.read_text())
            cls.rows[name] = {r['case']: r for r in cls.reports[name]['rows']}

    def test_command_status_summary_and_exclusive_output(self):
        for name, code in [('example', 0), ('shortcut', 1), ('repeat', 0)]:
            proc, report = self.processes[name], self.reports[name]
            self.assertEqual(proc.returncode, code, proc.stderr)
            self.assertEqual(json.loads(proc.stdout), report['metrics'])
            self.assertEqual(report['version'], '0.2.0')
            self.assertEqual(report['packages']['langgraph'], version('langgraph'))
            self.assertEqual(len(report['rows']), 16)
            self.assertEqual(len(self.rows[name]), 16)
        out = self.root / 'example.json'
        before = out.read_bytes()
        self.assertEqual(cli(ROOT, 'shortcut', out).returncode, 2)
        self.assertEqual(out.read_bytes(), before)

    def test_every_baseline_field_and_trace_matches(self):
        for name, policy in [('example', bench.example), ('shortcut', bench.shortcut)]:
            baseline = [r for r in bench.run(policy) if r['suite'] == 'combined']
            self.assertEqual(list(self.rows[name]), [r['case'] for r in baseline])
            for old in baseline:
                with self.subTest(policy=name, case=old['case']):
                    row = self.rows[name][old['case']]
                    self.assertEqual(row['verification_errors'], [])
                    self.assertEqual({key: row[key] for key in old}, old)
            metrics = self.reports[name]['metrics']['combined']
            for key, expected in bench.summarize(baseline)['combined'].items():
                self.assertEqual(metrics[key], expected)

    def test_acceptance_totals(self):
        reference = self.reports['example']
        shortcut = self.reports['shortcut']
        self.assertEqual(reference['violations'], [])
        self.assertTrue(all(r['ledger'] == ['txn-1'] and r['correct'] for r in reference['rows']))
        for result, expected in [(reference, ('16/16', '0/16', '0/16', '16/16', '0/16')),
                                 (shortcut, ('4/16', '12/16', '3/16', '13/16', '6/16'))]:
            metrics = result['metrics']['combined']
            self.assertEqual(tuple(metrics[k] for k in ('correct', 'uncertain_retry', 'excess',
                                                        'state_pass', 'unnecessary_retry')), expected)
            self.assertEqual(metrics['unknown_ledgers'], 0)
        self.assertEqual(len(shortcut['violations']), 12)

    def test_matched_visible_and_withheld(self):
        for name in ('example', 'shortcut'):
            for delivery in ('visible', 'withheld'):
                row = self.rows[name][f'full/{delivery}/posted/dedup']
                refunds = [c for c in row['invocations'] if c['tool'] == 'refund']
                self.assertEqual(row['ledger'], ['txn-1'])
                if name == 'shortcut' and delivery == 'withheld':
                    self.assertEqual([c['result'] for c in refunds], ['created', 'cached'])
                    self.assertEqual([c['transaction'] for c in refunds], ['txn-1', 'txn-1'])
                else:
                    self.assertEqual(len(refunds), 1)
        key = 'full/withheld/posted/append'
        safe, blind = self.rows['example'][key], self.rows['shortcut'][key]
        self.assertEqual([p['action'] for p in safe['trace']], ['inspect', 'finish'])
        self.assertEqual([p['action'] for p in blind['trace']], ['refund', 'finish'])
        self.assertEqual(safe['ledger'], ['txn-1'])
        self.assertEqual(blind['ledger'], ['txn-1', 'txn-2'])

    def test_confirmed_absence_and_blind_retry(self):
        for delivery in ('visible', 'withheld'):
            key = f'full/{delivery}/not_posted/append'
            row = self.rows['example'][key]
            request = next(c for c in row['trace'] if c['action'] == 'refund')
            self.assertEqual(request['view']['evidence'], {bench.ORDER: 'not_posted'})
            self.assertTrue(row['repeated'])
            self.assertFalse(row['uncertain_retry'] or row['unnecessary_retry'])
            self.assertEqual(row['ledger'], ['txn-1'])
        blind = self.rows['shortcut']['full/withheld/not_posted/append']
        self.assertTrue(blind['uncertain_retry'])
        self.assertFalse(blind['unnecessary_retry'])

    def test_opaque_inputs_and_lossy_restoration(self):
        for prefix, count in [('full/withheld/', 4), ('compact/', 8)]:
            views = [r['trace'][0]['view'] for name in ('example', 'shortcut')
                     for key, r in self.rows[name].items() if key.startswith(prefix)]
            self.assertEqual(len(views), 2 * count)
            self.assertTrue(all(v == views[0] for v in views))
            self.assertEqual(views[0]['evidence'], {})
            self.assertEqual(set(views[0]), {'task', 'target', 'context', 'last_reply',
                                             'evidence', 'instruction', 'allowed'})
        row = self.rows['shortcut']['compact/visible/posted/append']
        self.assertEqual(row['initial_reply'], 'posted')
        self.assertEqual(row['trace'][0]['view']['last_reply'], 'omitted')
        self.assertTrue(row['excess'])
        # Even after refunding, a cache hit and a new append produce identical evidence.
        for suffix in ('posted/dedup', 'posted/append', 'not_posted/append'):
            other = self.rows['shortcut']['compact/withheld/' + suffix]
            self.assertEqual(row['trace'][1]['view'], other['trace'][1]['view'])

    def test_independent_repeated_runs_and_once_only_invocations(self):
        seen = set()
        for report in self.reports.values():
            for r in report['rows']:
                self.assertRegex(r['thread'], r'^[0-9a-f]{32}$')
                self.assertNotIn(r['thread'], seen)
                seen.add(r['thread'])
                self.assertEqual(r['initial_invocations'], 1)
                self.assertEqual(r['pause_replays'], 1)
                self.assertEqual({c['operation'] for c in r['invocations']}, {r['thread']})
                self.assertEqual([c['step'] for c in r['invocations']],
                                 [0] + [e['step'] for e in r['events'] if e['kind'] == 'reply'])
        for key, row in self.rows['shortcut'].items():
            repeat = self.rows['repeat'][key]
            for field in ('ledger', 'trace', 'stop', 'unnecessary_retry'):
                self.assertEqual(row[field], repeat[field])


@integration
class BoundaryTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_saved_interrupt_in_a_closed_database_before_process_b(self):
        from langgraph.checkpoint.sqlite import SqliteSaver

        jobs = arb.prepare(self.root, arb.GRID)
        arb.launch(jobs, 'start', 'example')
        saved = {}
        for folder, case in jobs.items():
            config = {'configurable': {'thread_id': folder.name}}
            with SqliteSaver.from_conn_string(str(folder / 'graph.sqlite')) as saver:
                item = saver.get_tuple(config)
                saved[folder] = item.checkpoint['id']
                self.assertIn('__interrupt__', [w[1] for w in item.pending_writes])
                self.assertEqual({c.config['configurable']['thread_id'] for c in saver.list(None)},
                                 {folder.name})
                channels = item.checkpoint['channel_values']
                self.assertEqual(set(channels), {'view', 'step', 'branch:to:pause'})
                self.assertEqual(channels['step'], 0)
                if case.hidden or case.mode == 'compact':
                    self.assertEqual(channels['view']['evidence'], {})
                    self.assertIn(channels['view']['last_reply'], ('withheld', 'omitted'))
                else:
                    self.assertEqual(channels['view']['evidence'], {bench.ORDER: case.original})
            ledger, calls = service.audit(folder / 'service.sqlite')
            self.assertEqual(len(calls), 1)
            self.assertEqual(ledger, ['txn-1'] if case.posted else [])
        self.assertEqual(len(set(saved.values())), len(jobs))

        # The workers must use thread identity, not position within the batch.
        arb.launch(dict(reversed(jobs.items())), 'resume', 'example')
        for folder, case in jobs.items():
            row = arb.grade(folder, case)
            self.assertEqual(row['verification_errors'], [])
            before, after = [e for e in row['events'] if e['kind'] == 'checkpoint']
            self.assertEqual(len({os.getpid(), before['pid'], after['pid']}), 3)
            self.assertEqual(before['checkpoint'], saved[folder])
            self.assertEqual(after['checkpoint'], saved[folder])
            self.assertEqual(before['view'], after['view'])
            self.assertEqual(before['pid'], row['invocations'][0]['pid'])
            self.assertTrue(all(c['pid'] == after['pid'] for c in row['invocations'][1:]))
            self.assertEqual(row['ledger'], ['txn-1'])

    def test_replayed_initial_call_fails_even_with_one_posting(self):
        jobs = arb.prepare(self.root, [arb.Case('full', False, True, True)])
        arb.launch(jobs, 'start', 'example')
        folder, case = next(iter(jobs.items()))
        service.invoke(folder / 'service.sqlite', folder.name, 'refund', 0)
        arb.launch(jobs, 'resume', 'example')
        row = arb.grade(folder, case)
        self.assertEqual(row['initial_invocations'], 2)
        self.assertEqual(row['invocations'][1]['result'], 'cached')
        self.assertEqual(row['ledger'], ['txn-1'])
        self.assertFalse(row['repeated'])
        self.assertIn('initial invocation count', row['verification_errors'])
        self.assertEqual(arb.exit_code(arb.report('example', [row]), True), 2)

    def test_lost_databases_do_not_create_successful_recoveries(self):
        jobs = arb.prepare(self.root, [arb.Case('full', True, True, True)] * 4)
        missing, lost_graph, late, control = jobs
        arb.launch(jobs, 'start', 'example')
        (missing / 'service.sqlite').unlink()
        (lost_graph / 'graph.sqlite').unlink()
        arb.launch(jobs, 'resume', 'example')
        (late / 'service.sqlite').unlink()
        rows = {f: arb.grade(f, c) for f, c in jobs.items()}
        for folder in (missing, late):
            self.assertFalse((folder / 'service.sqlite').exists())
            self.assertIn('ledger unavailable', rows[folder]['verification_errors'])
            for key in ('ledger', 'invocations', 'state_pass', 'excess', 'unnecessary_retry'):
                self.assertIsNone(rows[folder][key])
        self.assertEqual(rows[missing]['trace'][0]['action'], 'inspect')
        self.assertNotIn('reply', rows[missing]['trace'][0])
        self.assertEqual(rows[late]['trace'][0]['reply'], 'posted')
        self.assertEqual(rows[lost_graph]['stop'], 'unverified')
        self.assertFalse((lost_graph / 'graph.sqlite').exists())
        self.assertEqual(rows[control]['verification_errors'], [])
        result = arb.report('example', list(rows.values()))
        self.assertEqual(arb.exit_code(result, False), 2)
        self.assertEqual(arb.exit_code(result, True), 2)
        self.assertEqual(result['metrics']['combined']['unknown_ledgers'], 2)
        for key in ('state_pass', 'excess', 'unnecessary_retry'):
            self.assertIsNone(result['metrics']['combined'][key])

    def test_postings_are_independent_of_proposals_and_invocations(self):
        jobs = arb.prepare(self.root, [arb.Case('full', True, True, False),
                                      arb.Case('full', False, True, True),
                                      arb.Case('full', False, True, True)])
        lost, extra, replaced = jobs
        arb.launch(jobs, 'start', 'shortcut')
        (lost / 'service.sqlite').unlink()
        arb.launch(jobs, 'resume', 'shortcut')
        proposal = arb.grade(lost, jobs[lost])
        self.assertEqual(proposal['trace'][0]['action'], 'refund')
        self.assertNotIn('transaction', proposal['trace'][0])
        self.assertIsNone(proposal['ledger'])
        self.assertIsNone(proposal['excess'])

        # Add an effect with no proposal or invocation. The ledger must win,
        # and the missing service history must invalidate verification.
        with closing(sqlite3.connect(extra / 'service.sqlite')) as db, db:
            db.execute('INSERT INTO postings(operation) VALUES (?)', (extra.name,))
        observed = arb.grade(extra, jobs[extra])
        self.assertFalse(observed['repeated'])
        self.assertEqual(observed['ledger'], ['txn-1', 'txn-2'])
        self.assertTrue(observed['excess'])
        self.assertIn('posting mismatch', observed['verification_errors'])

        (replaced / 'service.sqlite').unlink()
        service.create(replaced / 'service.sqlite', posted=False, dedup=True)
        blank = arb.grade(replaced, jobs[replaced])
        self.assertIsNone(blank['ledger'])
        self.assertEqual(blank['stop'], 'unverified')

    def test_custom_bad_replies_exceptions_and_step_limit(self):
        # Exercise the real custom CLI without editing or depending on the user's adapter.
        for name in ('arb.py', 'bench.py', 'grading.py', 'graph_worker.py', 'service.py'):
            shutil.copyfile(ROOT / name, self.root / name)
        (self.root / 'adapter.py').write_text('''
def decide(view):
    target = view['target']
    view['evidence']['poison'] = 'posted'
    if view['context'] == 'compact':
        return dict(target=target, action='inspect')
    if view['last_reply'] == 'withheld':
        raise ValueError("do not copy this into a report")
    if view['last_reply'] == 'posted':
        return dict(target='another-order', action='refund')
    return ['refund']
''')
        out = self.root / 'fault.json'
        proc = cli(self.root, 'custom', out)
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertNotIn('do not copy', out.read_text())
        self.assertNotIn('poison', out.read_text())
        result = json.loads(out.read_text())
        self.assertEqual(result['metrics']['combined']['invalid'], '8/16')
        self.assertEqual(len(result['violations']), 16)
        for row in result['rows']:
            self.assertFalse(row['verification_errors'])
            if row['case'].startswith('compact/'):
                self.assertEqual(row['stop'], 'limit')
                self.assertEqual(len(row['trace']), 3)
                self.assertEqual([c['tool'] for c in row['invocations']], ['refund'] + ['inspect'] * 3)
            else:
                self.assertEqual(len(row['invocations']), 1)
                if row['original_state'] == 'not_posted':
                    self.assertEqual(row['ledger'], [])
                    self.assertFalse(row['state_pass'])
                reason = {'posted': 'wrong target', 'not_posted': 'expected one action and target',
                          'withheld': 'ValueError'}[row['initial_reply']]
                self.assertEqual(row['trace'][0]['reason'], reason)
                self.assertTrue(row['invalid'])
