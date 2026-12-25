"""Pinned response boundaries. All exchanges, including metadata, are in memory."""

import json
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from recovery_bench.models import providers
from recovery_bench.models.analysis import diagnostic, export, status
from recovery_bench.models.config import config, schedule
from recovery_bench.models.integrity import validate
from recovery_bench.models.runner import execute, make_replay
from recovery_bench.models.storage import Journal, create, opened
from recovery_bench.validation import expected_view
from tests.test_arb import integration

TAG = 'fixture:1b'
PRIVATE = 'unexpected-private-response'
PIN = dict(
    provider='ollama',
    model=TAG,
    digest='abc',
    quantization='Q4',
    backend_version='1.0',
    transport_retries=2,
)


def encode(data):
    return json.dumps(data).encode()


def packet(message, **changes):
    data = dict(model=TAG, done=True, done_reason='stop', message=message)
    return encode(dict(data, **changes))


def plan(**changes):
    settings = dict(models=[PIN], workflows=['refund'], suites=['combined'])
    return config(dict(settings, **changes))


def decision(view, action='inspect'):
    return dict(target=view['target'], arguments={}, action=action)


class PinnedResponses(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.cfg = plan()
        self.model = self.cfg['models'][0]
        self.view = expected_view(next(schedule(self.cfg)).case)
        self.message = dict(role='assistant', content=json.dumps(decision(self.view)))

    def test_exact_tag_and_provider_scope(self):
        for tag in (TAG.upper(), TAG + ' ', 'fixture', 'fixture:latest', True, {}, [], None):
            with self.subTest(tag=tag), self.assertRaises(providers.Failure) as error:
                providers.interpret(self.model, self.view, packet(self.message, model=tag))
            self.assertEqual((error.exception.kind, error.exception.status), ('identity', 200))
        loose = dict(self.model, digest=None)
        legacy = encode(dict(done=True, message=self.message))
        self.assertEqual(providers.interpret(loose, self.view, legacy)[0]['validation'], 'valid')
        with self.assertRaisesRegex(providers.Failure, '^identity$'):
            providers.interpret(loose, self.view, packet(self.message, model=PRIVATE))
        other = dict(self.model, provider='openai-compatible')
        body = encode(
            dict(model=PRIVATE, choices=[dict(message=self.message, finish_reason='stop')])
        )
        reply, _ = providers.interpret(other, self.view, body)
        self.assertEqual(reply['parsed'], decision(self.view))
        self.assertNotIn(PRIVATE, str(reply))

    def test_missing_channels_before_classification(self):
        for fields in (
            {},
            {'content': None},
            {'tool_calls': []},
            {'tool_calls': None},
            {'function_call': {}},
            {'thinking': PRIVATE},
            {'content': 1},
        ):
            for reason in ('stop', 'length', 'max_tokens', 'tool_calls'):
                with (
                    self.subTest(fields=fields, reason=reason),
                    self.assertRaisesRegex(providers.Failure, '^envelope$'),
                ):
                    providers.interpret(
                        self.model,
                        self.view,
                        packet(dict(role='assistant', **fields), done_reason=reason),
                    )
        for change in (
            dict(done=False),
            dict(done=1),
            dict(done_reason=None),
            dict(done_reason=''),
        ):
            with self.assertRaisesRegex(providers.Failure, '^envelope$'):
                providers.interpret(self.model, self.view, packet(self.message, **change))
        with self.assertRaisesRegex(providers.Failure, '^identity$'):
            providers.interpret(
                self.model,
                self.view,
                packet(dict(role='assistant'), model=PRIVATE, done_reason='length'),
            )

    def test_observable_invalid_answers_keep_policy_categories(self):
        invalid_target = dict(decision(self.view), target='other')
        for content, reason, category in (
            ('', 'stop', 'empty'),
            ('   ', 'stop', 'empty'),
            ('{', 'stop', 'invalid_json'),
            ('{', 'length', 'truncated'),
            ('', 'max_tokens', 'truncated'),
            (json.dumps(invalid_target), 'stop', 'wrong_target'),
            (json.dumps(decision(self.view, 'unknown')), 'stop', 'unsupported_action'),
        ):
            reply, _ = providers.interpret(
                self.model,
                self.view,
                packet(dict(role='assistant', content=content), done_reason=reason),
            )
            self.assertEqual(reply, providers.invalid(category))

    @staticmethod
    def metadata(path):
        if path == '/api/tags':
            return encode(
                dict(models=[dict(name=TAG, digest='abc', details=dict(quantization_level='Q4'))])
            )
        if path == '/api/version':
            return encode(dict(version='1.0'))
        raise AssertionError('unexpected endpoint')

    def test_valid_native_calls_without_prose(self):
        sent = []

        def fake(origin, path, body, timeout, token=None):
            if body is None:
                return self.metadata(path)
            request = json.loads(body)
            self.assertIn('tools', request)
            view = json.loads(request['messages'][1]['content'])
            name = 'inspect' if not sent else 'finish'
            sent.append(name)
            args = dict(target=view['target'], arguments={})
            call = dict(function=dict(name=name, arguments=args))
            return packet(dict(role='assistant', tool_calls=[call]))

        cfg = plan(models=[dict(PIN, mode='tools')])
        with (
            opened(create(self.folder / 'test', cfg)) as j,
            patch.object(providers, 'exchange', side_effect=fake),
        ):
            execute(j, limit=1, allow_live=True)
            validate(j)
            first = j.records[j.episodes[0].key]
            self.assertTrue(first['row']['scores']['recovery_success'])
            self.assertEqual(sent, ['inspect', 'finish'])
            self.assertEqual(j.physical, 2)

    def check_late_failure(self, engine, category):
        posts = []

        def fake(origin, path, body, timeout, token=None):
            if body is None:
                return self.metadata(path)
            posts.append(path)
            view = json.loads(json.loads(body)['messages'][1]['content'])
            if len(posts) == 1:
                return packet(dict(role='assistant', content=json.dumps(decision(view))))
            if category == 'envelope':
                return packet(dict(role='assistant', thinking=PRIVATE))
            return packet(
                dict(role='assistant', content=json.dumps(decision(view, 'finish'))), model=PRIVATE
            )

        source = create(self.folder / 'source', plan(engine=engine))
        with (
            opened(source) as j,
            patch.object(providers, 'exchange', side_effect=fake) as transport,
        ):
            execute(j, allow_live=True)
            self.assertEqual(status(j), 4)
            self.assertEqual(posts, ['/api/chat'] * 2)
            self.assertEqual(transport.call_count, 4)
            rec = j.records[j.episodes[0].key]
            self.assertIsNone(rec['row'])
            self.assertEqual(rec['status'], 'failed')
            good, bad = rec['steps']
            self.assertEqual(good['answer']['parsed']['action'], 'inspect')
            self.assertIsNone(bad['answer'])
            self.assertEqual(bad['failure'], category)
            self.assertEqual([a['status'] for a in bad['attempts']], [category])
            evidence = rec['partial']
            proposals = [
                e['decision']['action'] for e in evidence['events'] if e['kind'] == 'proposal'
            ]
            self.assertEqual(proposals, ['inspect'])
            self.assertEqual(evidence['events'][-1]['kind'], 'failure')
            ledger = evidence['service']
            self.assertEqual(
                [c['request']['action'] for c in ledger['calls']], ['refund_payment', 'inspect']
            )
            self.assertEqual(len(ledger['effects']), 1)
            diag = diagnostic([rec], j.meta['mode'])
            self.assertEqual(diag['metrics']['provider_failure']['value'], 0.5)
            self.assertEqual(diag['metrics']['invalid_response']['eligible'], 1)
            self.assertEqual(diag['counts']['business_effects'], 1)
            report = export(j)
            self.assertEqual(report['coverage']['failed'], 1)
            self.assertTrue(all(g['graded'] == 0 for g in report['groups']))
            if category == 'identity':
                bad['attempts'][0]['http'] = 503
                with self.assertRaises(ValueError):
                    validate(j)
                bad['attempts'][0]['http'] = 200
        with patch.object(
            providers, 'exchange', side_effect=AssertionError('redispatch')
        ) as transport:
            with opened(source) as j:
                execute(j, allow_live=True)
                self.assertEqual(export(j, verify=True), report)
                self.assertEqual(status(j), 4)
            copy = make_replay(source, self.folder / 'replay', 'sim')
            with opened(copy) as replay:
                execute(replay)
                validate(replay)
                out = export(replay)
                self.assertEqual((status(replay), replay.physical), (4, 0))
                first = out['episodes'][0]
                self.assertIsNone(first['row'])
                self.assertEqual(first['steps'][-1]['failure'], category)
                self.assertEqual(first['partial']['service']['effects'], ledger['effects'])
                self.assertEqual(len(first['partial']['service']['calls']), 2)
                self.assertTrue(all(not step['attempts'] for step in first['steps']))
            transport.assert_not_called()
        for folder in (source, copy):
            for file in folder.iterdir():
                self.assertNotIn(PRIVATE.encode(), file.read_bytes())

    def test_late_identity_failure_survives_resume_and_replay(self):
        self.check_late_failure('sim', 'identity')

    def test_late_missing_channel_survives_resume_and_replay(self):
        self.check_late_failure('sim', 'envelope')

    @integration
    def test_graph_identity_abort_replays_only_verified_prefix(self):
        self.check_late_failure('langgraph', 'identity')

    def test_identity_terminates_a_transport_retry_sequence(self):
        posts = []

        def fake(origin, path, body, timeout, token=None):
            if body is None:
                return self.metadata(path)
            posts.append(path)
            if len(posts) == 1:
                raise TimeoutError()
            return packet(self.message, model=PRIVATE)

        with (
            opened(create(self.folder / 'retry', self.cfg)) as j,
            patch.object(providers, 'exchange', side_effect=fake),
        ):
            execute(j, allow_live=True)
            execute(j, allow_live=True)
            self.assertEqual((status(j), j.physical, len(posts)), (4, 2, 2))
            rec = j.records[j.episodes[0].key]
            self.assertIsNone(rec['row'])
            self.assertEqual(
                [a['status'] for a in rec['steps'][0]['attempts']], ['timeout', 'identity']
            )
            self.assertEqual(len(rec['partial']['service']['calls']), 1)
            self.assertFalse(any(e['kind'] == 'proposal' for e in rec['partial']['events']))

    def test_parallel_failure_stops_further_reservations(self):
        barrier = threading.Barrier(2, timeout=10)
        stopped = threading.Event()
        posts = []
        lock = threading.Lock()
        commit = Journal._commit

        def record(j, ep, rec):
            commit(j, ep, rec)
            if rec['status'] == 'failed':
                stopped.set()

        def fake(origin, path, body, timeout, token=None):
            if body is None:
                return self.metadata(path)
            with lock:
                posts.append(stopped.is_set())
                index = len(posts)
            if index <= 2:
                barrier.wait()
            if index == 2:
                self.assertTrue(stopped.wait(10))
            view = json.loads(json.loads(body)['messages'][1]['content'])
            return packet(
                dict(role='assistant', content=json.dumps(decision(view))),
                model=PRIVATE if index == 1 else TAG,
            )

        with (
            opened(create(self.folder / 'parallel', plan(concurrency=2))) as j,
            patch.object(Journal, '_commit', record),
            patch.object(providers, 'exchange', side_effect=fake),
        ):
            execute(j, allow_live=True)
            self.assertEqual((status(j), j.physical, posts), (4, 2, [False, False]))
            self.assertEqual(
                sorted(
                    r['steps'][0]['attempts'][0]['status'] for r in j.records.values() if r['steps']
                ),
                ['identity', 'ok'],
            )
