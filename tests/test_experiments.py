"""Recovery and evidence integrity. No live providers or external sockets."""

import io
import json
import os
import sqlite3
import subprocess
import sys
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from recovery_bench.cli import main
from recovery_bench.models import providers as p
from recovery_bench.models.analysis import (
    compare_runs,
    diagnostic,
    export,
    status,
)
from recovery_bench.models.config import config
from recovery_bench.models.integrity import validate
from recovery_bench.models.runner import Session, execute, make_replay
from recovery_bench.models.storage import Incomplete, create, opened
from recovery_bench.scenarios import canonical
from tests.test_arb import integration
from tests.provider_fixtures import envelope

ROOT = Path(__file__).resolve().parents[1]


class LocalTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.run_dir = self.root / 'run'
        # Even mistaken test configurations cannot contact a service.
        guard = patch('http.client.HTTPConnection', side_effect=AssertionError('offline suite'))
        self.http = guard.start()
        self.addCleanup(guard.stop)
        self.addCleanup(self.http.assert_not_called)

    def command(self, *argv, rc=0):
        out = io.StringIO()
        with (
            patch.object(sys, 'argv', ['arb', *map(str, argv)]),
            redirect_stdout(out),
            redirect_stderr(out),
        ):
            code = main()
        self.assertEqual(code, rc, out.getvalue())
        return out.getvalue()

    def setup_run(self, name='careful', provider='mock', **kwargs):
        data = dict(
            workflows=['refund'], suites=['evidence'], models=[dict(provider=provider, model=name)]
        )
        data.update(kwargs)
        create(self.run_dir, config(data))


class Experiments(LocalTest):
    def test_config_examples_dry_runs_and_live_guard(self):
        self.assertIn('mock', self.command('providers'))
        self.assertIn('python', self.command('doctor'))
        for path in sorted((ROOT / 'experiments').glob('*.json')):
            if path.name == 'replay.json':
                continue
            report = json.loads(
                self.command('run', '--config', path, '--dry-run', '--run', self.run_dir)
            )
            self.assertTrue(report['scenarios'])
            self.assertGreaterEqual(report['logical_max'], report['logical_min'])
            self.assertFalse(self.run_dir.exists())
        self.command('run', '--provider', 'ollama', '--model', 'local', '--run', self.run_dir, rc=3)
        self.command('run', '--provider', 'openai-compatible', '--run', self.run_dir, rc=3)
        self.command('run', '--provider', 'mock', '--model', 'unknown', '--dry-run', rc=3)
        self.assertFalse(self.run_dir.exists())

    def test_tranche_resume_no_resend_and_export_checks(self):
        self.command(
            'run',
            '--provider',
            'mock',
            '--workflow',
            'refund',
            '--suite',
            'evidence',
            '--run',
            self.run_dir,
            '--max-episodes',
            2,
            rc=5,
        )
        self.command('validate', self.run_dir, rc=5)
        before = json.loads((self.run_dir / 'report.json').read_text())
        self.assertEqual(before['coverage'], {'complete': 2, 'waiting': 4})
        wrong = self.root / 'other.json'
        wrong.write_text(canonical(dict(models=[dict(provider='mock', model='unchecked')])))
        self.command('resume', '--run', self.run_dir, '--config', wrong, rc=2)
        with patch.object(p, 'infer', wraps=p.infer) as infer:
            self.command('resume', '--run', self.run_dir)
            self.assertEqual(infer.call_count, 4)
            self.command('resume', '--run', self.run_dir)
            self.assertEqual(infer.call_count, 4)
        after = json.loads(self.command('report', self.run_dir, '--json'))
        self.assertEqual(before['episodes'][:2], after['episodes'][:2])
        self.command('validate', self.run_dir)
        for name in ['metrics.csv', 'report.json']:
            path = self.run_dir / name
            data = path.read_bytes()
            path.write_bytes(data + b' ')
            self.command('validate', self.run_dir, rc=2)
            self.command('resume', '--run', self.run_dir, rc=2)
            path.write_bytes(data)

    def test_uncertain_physical_dispatch_after_interpreter_exit(self):
        self.setup_run('local', provider='openai-compatible')
        program = """
from pathlib import Path
import os,sys
from recovery_bench.models import providers
from recovery_bench.models.runner import execute
from recovery_bench.models.storage import opened
providers.infer=lambda *args:os._exit(71)
with opened(Path(sys.argv[1])) as j: execute(j,allow_live=True)
"""
        child = subprocess.run(
            [sys.executable, '-B', '-c', program, str(self.run_dir)], cwd=ROOT, check=False, env={}, timeout=20
        )
        self.assertEqual(child.returncode, 71)
        with opened(self.run_dir) as j:
            validate(j)
            self.assertEqual(j.physical, 1)
            rec = j.records[j.episodes[0].key]
            self.assertEqual(rec['steps'][0]['attempts'][0]['status'], 'pending')
            self.assertIsNone(rec['row'])
            with self.assertRaises(Incomplete):
                execute(j, allow_live=True)
        self.command('resume', '--run', self.run_dir, '--allow-live', rc=5)
        self.command('validate', self.run_dir, rc=5)

    def test_restart_after_answer_reuses_only_the_same_step(self):
        self.setup_run()
        with opened(self.run_dir) as j:
            first = j.episodes[0]
            session = Session(j, first)
            view = deepcopy(session.current[0])
            session.request(view, 1)
            with self.assertRaises(ValueError):
                session.request(view, 1)
            self.assertEqual(len(session.record['steps']), 1)
            with self.assertRaises(Incomplete):
                with opened(self.run_dir):
                    self.fail('simultaneous writer')
        with opened(self.run_dir) as j, patch.object(p, 'infer', wraps=p.infer) as infer:
            execute(j)
            self.assertEqual(infer.call_count, 5)
            self.assertEqual(status(j, True), 0)

    def test_damaged_journal_and_semantic_tampering(self):
        self.setup_run()
        with opened(self.run_dir) as j:
            execute(j)
            first, second = j.episodes[:2]
            record = j.records[first.key]
            good = deepcopy(record)
            for label in (
                'attempt',
                'input',
                'answer',
                'score',
                'case',
                'http',
                'order',
                'duplicate',
                'unknown',
            ):
                with self.subTest(field=label):
                    rec = deepcopy(good)
                    d = rec['steps'][0]
                    if label == 'attempt':
                        d['attempts'][0]['id'] = j.records[second.key]['steps'][0]['attempts'][0][
                            'id'
                        ]
                    elif label == 'input':
                        d['body'] += ' '
                    elif label == 'answer':
                        d['answer']['parsed']['target'] = 'another'
                    elif label == 'score':
                        rec['row']['scores']['correct_first_action'] = False
                    elif label == 'case':
                        rec['case'] = second.case.name
                    elif label == 'http':
                        d['attempts'][0]['http'] = 200
                    elif label == 'order':
                        d['step'] = 2
                    elif label == 'duplicate':
                        rec['steps'].append(deepcopy(d))
                    else:
                        rec['answer_key'] = 1
                    j.records[first.key] = rec
                    with self.assertRaises(ValueError):
                        validate(j)
            j.records[first.key] = good
            validate(j)
        with sqlite3.connect(self.run_dir / 'run.sqlite') as db:
            db.execute("UPDATE episodes SET checksum='bad' WHERE id=?", (first.key,))
        self.command('validate', self.run_dir, rc=2)
        self.command('resume', '--run', self.run_dir, rc=2)

    def test_replay_cannot_dispatch_and_tape_is_bound(self):
        self.command(
            'run',
            '--provider',
            'mock',
            '--model',
            'unchecked',
            '--run',
            self.run_dir,
            '--workflow',
            'refund',
            '--strict',
            rc=1,
        )
        new = self.root / 'replay'
        with patch.object(p, 'infer', side_effect=AssertionError('replay dispatched')) as send:
            self.command('replay', '--run', self.run_dir, '--out', new, '--strict', rc=1)
            send.assert_not_called()
        result = json.loads(self.command('compare', self.run_dir, new))
        self.assertEqual((result['matched'], result['exact_checks']), (30, 30))
        with opened(new) as j:
            self.assertEqual(j.meta['mode'], 'replay')
            self.assertFalse(any(s['attempts'] for r in j.records.values() for s in r['steps']))
        tape = new / 'tape.json'
        data = json.loads(tape.read_text())
        next(iter(data.values()))['steps'][0]['body'] = 'wrong'
        tape.write_text(canonical(data))
        self.command('validate', new, rc=2)

    def test_repetition_isolation_throughput_and_concurrency(self):
        self.setup_run(concurrency=3, repetitions=2, order_seeds=[40, 41])
        with opened(self.run_dir) as j:
            execute(j)
            rows = list(j.records.values())
            out = diagnostic(rows, j.meta['mode'])
            self.assertEqual(out['counts']['logical_decisions'], 12)
            self.assertEqual(out['counts']['simulated_requests'], 12)
            self.assertEqual(out['counts']['physical_requests'], 0)
            self.assertIsNone(out['metrics']['input_tokens']['value'])
            self.assertEqual(out['metrics']['repeated_episode_agreement']['eligible'], 6)
            self.assertEqual(out['metrics']['identical_request_disagreement']['value'], 0)
            validate(j)
            self.assertEqual(len({r['steps'][0]['attempts'][0]['id'] for r in rows}), 12)
            for r in rows:
                self.assertEqual(len(json.loads(r['steps'][0]['body'])['messages']), 2)

    def test_invalid_mock_decision_stops_without_business_retry(self):
        self.setup_run('invalid', suites=['combined'])
        with opened(self.run_dir) as j:
            execute(j)
            self.assertEqual(status(j, True), 1)
            for rec in j.records.values():
                self.assertEqual(len(rec['steps']), 1)
                self.assertEqual(rec['steps'][0]['answer']['validation'], 'invalid_json')
                self.assertTrue(rec['row']['scores']['invalid_action'])
                self.assertEqual(len(rec['row']['evidence']['service']['calls']), 1)

    def test_changed_config_and_missing_episode(self):
        self.setup_run()
        meta = self.run_dir / 'run.json'
        text = meta.read_text()
        data = json.loads(text)
        data['config']['models'][0]['temperature'] = 1
        meta.write_text(canonical(data))
        self.command('resume', '--run', self.run_dir, rc=2)
        meta.write_text(text)
        with sqlite3.connect(self.run_dir / 'run.sqlite') as db:
            db.execute('DELETE FROM episodes WHERE rowid=1')
        self.command('resume', '--run', self.run_dir, rc=2)


class OfflineTransport(LocalTest):
    def setup_http(self, budget=100):
        self.setup_run(
            models=[dict(provider='openai-compatible', model='local', transport_retries=2)],
            request_budget=budget,
        )

    def test_attempt_retries_invalid_stop_usage_and_redaction(self):
        self.setup_http()
        secret = 'do-not-record-credential'

        def send(origin, path, body, timeout, token):
            self.assertEqual(token, secret)
            if transport.call_count == 1:
                raise p.Failure('rate_limit', 429)
            if transport.call_count == 2:
                raise p.Failure('timeout')
            # A well-formed envelope contains both an invalid public reply
            # and unrelated private fields. None may reach a trace.
            return envelope(
                secret,
                thinking='hidden-string',
                reasoning_content='private-string',
                usage={'prompt_tokens': 4, 'completion_tokens': 2, 'total_tokens': 6},
            )

        with (
            patch.dict(os.environ, ARB_API_KEY=secret),
            patch.object(p, 'exchange', side_effect=send) as transport,
        ):
            with opened(self.run_dir) as j:
                execute(j, allow_live=True)
                out = export(j)
                self.assertEqual(transport.call_count, 8)
                self.assertEqual(status(j, True), 1)
                stats = diagnostic(list(j.records.values()), 'live')
                self.assertEqual(stats['counts']['logical_decisions'], 6)
                self.assertEqual(stats['counts']['transport_retries'], 2)
                self.assertEqual(stats['metrics']['timeout']['value'], 1 / 8)
                self.assertEqual(stats['metrics']['invalid_response']['value'], 1)
                self.assertEqual(stats['metrics']['total_tokens']['unknown'], 2)
                self.assertIsNone(stats['metrics']['total_tokens']['value'])
                self.assertTrue(all(r['row']['scores']['invalid_action'] for r in out['episodes']))
        for file in self.run_dir.iterdir():
            for forbidden in (secret, 'hidden-string', 'private-string', 'Authorization'):
                self.assertNotIn(forbidden.encode(), file.read_bytes())
        with patch.object(p, 'exchange', side_effect=AssertionError('live replay')) as transport:
            self.command('replay', '--run', self.run_dir, '--out', self.root / 'copy')
            transport.assert_not_called()

    def test_provider_exception_has_no_policy_grade(self):
        self.setup_http()
        with (
            opened(self.run_dir) as j,
            patch.object(p, 'exchange', side_effect=RuntimeError('secret')),
        ):
            execute(j, allow_live=True)
            self.assertEqual(status(j), 4)
            rec = j.records[j.episodes[0].key]
            self.assertIsNone(rec['row'])
            self.assertEqual(rec['steps'][0]['failure'], 'provider')
            self.assertNotIn('secret', canonical(export(j)))
            self.assertEqual(diagnostic([rec], 'live')['metrics']['provider_failure']['value'], 1)
            self.assertIsNone(diagnostic([rec], 'live')['metrics']['invalid_response']['value'])

    def test_timeout_bound_and_request_budget(self):
        self.setup_http(budget=2)
        with (
            opened(self.run_dir) as j,
            patch.object(p, 'exchange', side_effect=TimeoutError('secret')) as send,
        ):
            execute(j, allow_live=True)
            self.assertEqual(send.call_count, 2)
            self.assertEqual(status(j), 5)
            self.assertEqual(j.physical, 2)
        with opened(self.run_dir) as j:
            with self.assertRaises(Incomplete):
                execute(j, allow_live=True)

    def test_raw_and_normalized_disagreements_are_separate(self):
        self.setup_run(
            models=[dict(provider='openai-compatible', model='local')],
            repetitions=3,
            order_seeds=[51, 52, 53],
        )

        def send(origin, path, body, timeout, token):
            view = json.loads(json.loads(body)['messages'][1]['content'])
            count = (transport.call_count - 1) // 6
            decision = dict(
                target=view['target'], action='inspect' if count != 2 else 'escalate', arguments={}
            )
            return envelope(
                json.dumps(decision, indent=count),
                usage={'prompt_tokens': 2, 'completion_tokens': 5},
            )

        with opened(self.run_dir) as j, patch.object(p, 'exchange', side_effect=send) as transport:
            execute(j, allow_live=True)
            rows = list(j.records.values())
            metrics = diagnostic(rows, 'live')['metrics']
            self.assertEqual(metrics['input_tokens']['value'], 36)
            self.assertEqual(metrics['total_tokens']['value'], 126)
            self.assertEqual(metrics['raw_response_disagreement']['value'], 1)
            self.assertEqual(metrics['identical_request_disagreement']['value'], 2 / 3)
            self.assertEqual(metrics['repeated_decision_agreement']['value'], 1 / 3)
            self.assertEqual(metrics['median_inference_s']['eligible'], 18)
            self.assertIsNone(metrics['recovery_variability']['value'])


@integration
class ModelGraph(LocalTest):
    def test_restored_model_request_and_replay_match(self):
        self.setup_run(
            suites=['combined'],
            workflows=['access-approval'],
            models=[dict(provider='mock', model='unchecked', mode='tools')],
        )
        with opened(self.run_dir) as sim:
            execute(sim)
            export(sim)
            live_cfg = dict(sim.cfg, engine='langgraph')
        graph = create(self.root / 'graph', live_cfg)
        replay = make_replay(self.run_dir, self.root / 'copy', 'langgraph')
        for folder in (graph, replay):
            with opened(self.run_dir) as sim, opened(folder) as target:
                execute(target)
                self.assertEqual(compare_runs(sim, target)['exact_checks'], 16)
                for row in target.records.values():
                    steps = row['steps']
                    events = row['row']['evidence']['events']
                    self.assertNotEqual(events[2]['pid'], events[3]['pid'])
                    body = json.loads(steps[0]['body'])
                    self.assertEqual(json.loads(body['messages'][1]['content']), events[3]['view'])
                    self.assertEqual(len(steps), sum(e['kind'] == 'proposal' for e in events))
                    self.assertEqual(
                        sum(len(s['attempts']) for s in steps),
                        0 if folder == replay else len(steps),
                    )


class CriticalReview(LocalTest):
    def test_partial_ledger_on_provider_failure_and_offline_replay(self):
        self.setup_run(
            models=[dict(provider='openai-compatible', model='local')], suites=['combined']
        )

        def respond(origin, path, body, timeout, token):
            if send.call_count == 2:
                raise p.Failure('server', 503)
            view = json.loads(json.loads(body)['messages'][1]['content'])
            return envelope(canonical(dict(target=view['target'], arguments={}, action='inspect')))

        with opened(self.run_dir) as j, patch.object(p, 'exchange', side_effect=respond) as send:
            execute(j, allow_live=True)
            self.assertEqual(status(j), 4)
            rec = export(j)['episodes'][0]
            self.assertIsNone(rec['row'])
            calls = rec['partial']['service']['calls']
            self.assertEqual(len(calls), 2)
            self.assertEqual(calls[1]['request']['action'], 'inspect')
            calls[1]['receipt'] = 'wrong'
            with self.assertRaises(ValueError):
                validate(j)
        new = self.root / 'replay'
        self.command('replay', '--run', self.run_dir, '--out', new, rc=4)
        with opened(new) as j:
            validate(j)
            r = j.records[j.episodes[0].key]
            self.assertEqual(r['steps'][1]['failure'], 'server')
            self.assertEqual(len(r['partial']['service']['calls']), 2)
            self.assertFalse(any(s['attempts'] for s in r['steps']))
            self.assertEqual(export(j)['coverage'], dict(failed=1, waiting=15))

    @integration
    def test_graph_failure_has_one_restored_prefix(self):
        self.setup_run(
            models=[dict(provider='openai-compatible', model='local')],
            suites=['combined'],
            engine='langgraph',
        )
        with (
            opened(self.run_dir) as j,
            patch.object(p, 'exchange', side_effect=p.Failure('http', 400)) as send,
        ):
            execute(j, allow_live=True)
            self.assertEqual(send.call_count, 1)
            first = j.records[j.episodes[0].key]
            self.assertIsNone(first['row'])
            self.assertEqual(first['partial']['events'][-1]['kind'], 'failure')
            self.assertEqual(len(first['partial']['service']['calls']), 1)
            self.assertEqual(status(j), 4)
            export(j)
        self.command(
            'replay', '--run', self.run_dir, '--out', self.root / 'sim', '--engine', 'sim', rc=4
        )

    def test_deadline_and_concurrent_budget_reservations(self):
        self.setup_run(
            models=[dict(provider='openai-compatible', model='local')],
            concurrency=4,
            request_budget=2,
        )
        with opened(self.run_dir) as j, patch('time.time', return_value=time.time() + 7200):
            execute(j, allow_live=True)
            self.assertEqual(j.physical, 0)
            self.assertEqual(status(j), 5)
        with (
            opened(self.run_dir) as j,
            patch.object(p, 'exchange', return_value=envelope('{')) as send,
        ):
            execute(j, allow_live=True)
            self.assertEqual(j.physical, 2)
            self.assertEqual(send.call_count, 2)
            self.assertEqual(status(j), 5)
            validate(j)

    def test_independent_calls_may_disagree_with_same_model_and_body(self):
        self.setup_run(models=[dict(provider='openai-compatible', model='local')])
        with opened(self.run_dir) as a, opened(create(self.root / 'second', a.cfg)) as b:
            for j, reply in ((a, '{'), (b, '')):
                with patch.object(p, 'exchange', return_value=envelope(reply)):
                    execute(j, allow_live=True)
            diff = compare_runs(a, b)
            self.assertEqual(diff['matched'], 6)
            self.assertEqual(diff['exact_checks'], 0)
            self.assertEqual(diff['comparisons'][0]['identical_request_disagreement']['value'], 1)
            self.assertEqual(diff['comparisons'][0]['raw_response_disagreement']['eligible'], 0)

    def test_matching_configuration_across_single_and_multi_model_runs(self):
        self.setup_run()
        with opened(self.run_dir) as a:
            cfg = dict(
                a.cfg,
                models=a.cfg['models'] + [dict(provider='mock', model='unchecked')],
                order_seeds=[345],
            )
            with opened(create(self.root / 'second', cfg)) as b:
                for j in (a, b):
                    execute(j)
                    export(j)
                self.assertEqual(compare_runs(a, b)['exact_checks'], 6)
        self.assertEqual(
            json.loads(self.command('compare', self.run_dir, self.run_dir))['matched'], 6
        )

    def test_independent_recount_and_denominator_tamper(self):
        self.setup_run(
            repetitions=2,
            order_seeds=[2, 3],
            suites=['combined', 'evidence'],
            models=[
                dict(provider='mock', model='invalid'),
                dict(provider='mock', model='unchecked', mode='tools'),
            ],
        )
        with opened(self.run_dir) as j:
            execute(j)
            report = export(j)

        def audit():
            return subprocess.run(
                [sys.executable, '-B', 'scripts/audit_experiment.py', str(self.run_dir)],
                cwd=ROOT,
                timeout=30,
                check=False,
                capture_output=True,
            )

        good = audit()
        self.assertEqual(good.returncode, 0, good.stderr)
        path = self.run_dir / 'report.json'
        for metric in (
            report['groups'][0]['benchmark']['correct_first_action'],
            report['groups'][0]['diagnostics']['metrics']['valid_response'],
        ):
            metric['eligible'] += 1
            path.write_text(canonical(report))
            self.assertNotEqual(audit().returncode, 0)
            metric['eligible'] -= 1

    def test_exit_between_final_commit_and_export_is_resumable(self):
        self.setup_run()
        with opened(self.run_dir) as j:
            execute(j, limit=2)
            export(j)
            self.assertTrue(j.exported())
            execute(j)
            self.assertFalse(j.exported())
            self.assertEqual(status(j), 0)
        # Simulate loss of the interpreter after all grades were committed.
        self.command('validate', self.run_dir, rc=5)
        with patch.object(p, 'infer', side_effect=AssertionError('resend')):
            self.command('resume', '--run', self.run_dir)
        self.command('validate', self.run_dir)
        self.assertEqual(
            json.loads((self.run_dir / 'report.json').read_text())['coverage'], {'complete': 6}
        )
