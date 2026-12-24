"""All HTTP traffic terminates in a local Python double. No server or socket required."""

import json
import os
import unittest
from copy import deepcopy
from itertools import product
from unittest.mock import patch

from recovery_bench.models import providers as p
from recovery_bench.models.config import (
    ConfigurationError,
    config,
    model_config,
    plan,
    schedule,
)
from recovery_bench.models.prompt import serialize
from recovery_bench.reporting import select
from recovery_bench.scenarios import canonical, manifest
from recovery_bench.validation import expected_view
from tests.provider_fixtures import envelope


def model(provider='openai-compatible', mode='json', **extra):
    return model_config(dict(provider=provider, model='local', mode=mode, **extra))


class WireTests(unittest.TestCase):
    def setUp(self):
        self.case = select(42, workflow='refund', suite='combined')[0]
        self.view = expected_view(self.case)
        self.good = dict(target=self.view['target'], arguments={}, action='finish')
        self.answer = canonical(self.good)

    def test_http_bytes_match_for_hidden_cells_and_all_families(self):
        for provider, mode in product(('ollama', 'openai-compatible'), ('json', 'tools')):
            m = model(provider, mode, seed=9, reasoning='off')
            with patch('http.client.HTTPConnection') as client:
                conn = client.return_value
                conn.getresponse.return_value.status = 200
                conn.getresponse.return_value.read.return_value = envelope(
                    '', ollama=provider == 'ollama'
                )
                for seed in (42, 43, 149):
                    groups = {}
                    first = set()
                    for case in select(seed):
                        view = expected_view(case)
                        body = serialize(m, view)
                        p.infer(m, body, 1)
                        sent = conn.request.call_args
                        self.assertEqual(
                            sent.args,
                            (
                                'POST',
                                '/api/chat' if provider == 'ollama' else '/v1/chat/completions',
                            ),
                        )
                        self.assertEqual(sent.kwargs['body'], body.encode())
                        request = json.loads(body)
                        self.assertEqual(
                            [v['role'] for v in request['messages']], ['system', 'user']
                        )
                        self.assertEqual(json.loads(request['messages'][1]['content']), view)
                        allowed = {'messages', 'model', 'stream'}
                        if provider == 'ollama':
                            allowed.update(
                                ('options', 'think', 'tools' if mode == 'tools' else 'format')
                            )
                            self.assertEqual(
                                request['options'],
                                dict(seed=9, temperature=0, top_p=1, num_ctx=4096, num_predict=256),
                            )
                            self.assertIs(request['think'], False)
                        else:
                            allowed.update(
                                ('temperature', 'top_p', 'seed', 'max_tokens', 'reasoning_effort')
                            )
                            allowed.update(
                                ('tools', 'tool_choice', 'parallel_tool_calls')
                                if mode == 'tools'
                                else ('response_format',)
                            )
                        self.assertEqual(set(request), allowed)
                        if mode == 'tools':
                            self.assertEqual(
                                [t['function']['name'] for t in request['tools']], view['tools']
                            )
                        self.assertNotIn(case.name, body)
                        for text in (
                            'scenario_id',
                            'completed',
                            'backend',
                            'ledger',
                            'order_seed',
                            'fingerprint',
                            'reference',
                            'expected_action',
                            case.key,
                        ):
                            self.assertNotIn(text, body)
                        first.add(body)
                        if not case.proposal:
                            known = (
                                case.completed
                                if case.restore != 'compact' and case.delivery == 'visible'
                                else None
                            )
                            group = (case.workflow, known)
                            self.assertEqual(groups.setdefault(group, body), body)
                    self.assertEqual(len(first), 72)
                    self.assertEqual(len(groups), 24)

    def test_json_validation_is_exact(self):
        raw = self.answer
        changes = [
            ('', 'empty'),
            ('  ', 'empty'),
            ('{', 'invalid_json'),
            ('null', 'fields'),
            ('{}', 'fields'),
            ('{"x":1,"x":2}', 'duplicate_key'),
            ('{"arguments":{"x":1,"x":2}}', 'duplicate_key'),
            ('{"x":Infinity}', 'non_finite'),
            ('{"x":1e999}', 'non_finite'),
            (raw + ' prose', 'invalid_json'),
            ('~~~json\n' + raw + '\n~~~', 'invalid_json'),
        ]
        for edits, kind in [
            ({'target': 'other'}, 'wrong_target'),
            ({'target': 9}, 'wrong_target'),
            ({'action': 'shell'}, 'unsupported_action'),
            ({'x': 1}, 'fields'),
            ({'arguments': None}, 'wrong_arguments'),
            ({'arguments': {'extra': 5}}, 'wrong_arguments'),
        ]:
            changes.append((canonical(dict(self.good, **edits)), kind))
        for text, kind in changes:
            with self.subTest(kind=kind, text=text[:20]):
                answer, _ = p.interpret(model(), self.view, envelope(text))
                self.assertEqual(answer, p.invalid(kind))
        op = dict(
            self.good, action='refund_payment', arguments={'payment': 'original', 'cents': 4200.0}
        )
        self.assertEqual(
            p.parse_answer(self.view, dict(text=canonical(op)))['validation'], 'wrong_arguments'
        )
        self.assertEqual(
            p.interpret(model(), self.view, envelope(raw, finish='length'))[0],
            p.invalid('truncated'),
        )

    def test_native_call_shapes_and_conflicts(self):
        fields = dict(target=self.view['target'], arguments={})
        for ollama in (False, True):
            m = model('ollama' if ollama else 'openai-compatible', 'tools')
            call = dict(
                type='function',
                function=dict(name='finish', arguments=fields if ollama else canonical(fields)),
            )

            def ask(calls, content='', m=m, ollama=ollama):
                return p.interpret(
                    m, self.view, envelope(content, ollama=ollama, tool_calls=calls)
                )[0]

            self.assertEqual(ask([call])['parsed'], self.good)
            self.assertEqual(ask([call, call]), p.invalid('multiple_calls'))
            self.assertEqual(ask([call], self.answer), p.invalid('unexpected_call'))
            self.assertEqual(ask([], self.answer), p.invalid('unexpected_call'))
            self.assertEqual(ask([{'function': None}]), p.invalid('tool_shape'))
            bad = deepcopy(call)
            bad['function']['arguments'] = '{}' if ollama else {}
            self.assertEqual(ask([bad]), p.invalid('tool_shape'))
            if not ollama:
                bad['function']['arguments'] = '{"target":"x","target":"y","arguments":{}}'
                self.assertEqual(ask([bad]), p.invalid('duplicate_key'))

    def test_rejected_envelopes_usage_and_private_fields(self):
        for raw in [
            b'{}',
            b'{"choices":[]}',
            b'{"choices":[],"choices":[]}',
            b'[]',
            b'not-json',
            b'{"error":"secret"}',
            b'{"message":{},"done":false}',
        ]:
            for m in (model(), model('ollama')):
                with self.assertRaises(p.Failure):
                    p.interpret(m, self.view, raw)
        for usage in (
            None,
            False,
            {},
            dict(prompt_tokens=True, completion_tokens=2),
            dict(prompt_tokens=-1, completion_tokens=4),
            dict(prompt_tokens=1, completion_tokens=4, total_tokens=99),
        ):
            answer, counts = p.interpret(
                model(),
                self.view,
                envelope(
                    self.answer,
                    usage=usage,
                    reasoning_content='private',
                    thinking='hidden',
                    authorization='secret',
                ),
            )
            self.assertEqual(answer['parsed'], self.good)
            self.assertIsNone(counts)
            self.assertNotIn('private', canonical(answer))
        for m, raw in [
            (
                model('ollama'),
                envelope(self.answer, ollama=True, usage={'prompt_eval_count': 3, 'eval_count': 4}),
            ),
            (
                model(),
                envelope(
                    self.answer,
                    usage={'prompt_tokens': 3, 'completion_tokens': 4, 'total_tokens': 7},
                ),
            ),
        ]:
            self.assertEqual(p.interpret(m, self.view, raw)[1]['total'], 7)

    def test_transport_has_no_redirect_or_proxy_and_never_exposes_errors(self):
        for code, kind in [
            (302, 'http'),
            (400, 'http'),
            (429, 'rate_limit'),
            (500, 'server'),
            (504, 'timeout'),
        ]:
            with patch('http.client.HTTPConnection') as client:
                client.return_value.getresponse.return_value.status = code
                with self.assertRaises(p.Failure) as error:
                    p.infer(model(), serialize(model(), self.view), 3)
                self.assertEqual(error.exception.kind, kind)
                client.return_value.request.assert_called_once()
                client.return_value.close.assert_called_once()
        for exc, kind in [
            (TimeoutError('secret'), 'timeout'),
            (OSError('secret'), 'transport'),
            (RuntimeError('secret'), 'provider'),
        ]:
            with patch('http.client.HTTPConnection', side_effect=exc):
                with self.assertRaises(p.Failure) as error:
                    p.infer(model(), serialize(model(), self.view), 3)
                self.assertEqual(str(error.exception), kind)
        with (
            patch('http.client.HTTPConnection') as client,
            patch.dict(os.environ, ARB_API_KEY='never-log'),
        ):
            conn = client.return_value
            conn.getresponse.return_value.status = 200
            conn.getresponse.return_value.read.return_value = envelope(self.answer)
            p.infer(model(), serialize(model(), self.view), 2)
            self.assertEqual(
                conn.request.call_args.kwargs['headers']['Authorization'], 'Bearer never-log'
            )
            p.http_response(model('ollama'), '{}', 2)
            self.assertNotIn('Authorization', conn.request.call_args.kwargs['headers'])


class Planning(unittest.TestCase):
    def test_strict_plans(self):
        data = dict(models=[dict(provider='mock', model='careful')])
        for key, value in [
            ('repetitions', True),
            ('order_seeds', []),
            ('dataset_seeds', [42, 42]),
            ('concurrency', 0),
            ('timeout', 1),
            ('request_budget', -1),
            ('runtime_budget_s', 0),
            ('workflows', ['wrong']),
            ('suites', []),
            ('prompt_version', 'other'),
        ]:
            with self.assertRaises(ConfigurationError, msg=key):
                config(dict(data, **{key: value}))
        for extra in [
            dict(api_key='secret'),
            dict(endpoint='http://localhost:33/?token=secret'),
            dict(endpoint='https://host.invalid'),
            dict(endpoint='http://user:pw@127.0.0.1'),
            dict(top_k=5),
            dict(mode='raw'),
            dict(reasoning='verbose'),
            dict(timeout_s=float('nan')),
        ]:
            with self.assertRaises(ConfigurationError):
                model(**extra)

    def test_schedules_are_isolated_and_reproducible(self):
        cfg = config(
            dict(
                models=[dict(provider='ollama', model='local', transport_retries=2)],
                order_seeds=[4, 5],
                repetitions=2,
            )
        )
        before = manifest(42)
        a, b = list(schedule(cfg)), list(schedule(cfg))
        self.assertEqual(a, b)
        self.assertNotEqual([e.case.name for e in a[:240]], [e.case.name for e in a[240:]])
        self.assertEqual(len({e.key for e in a}), 480)
        self.assertEqual(before, manifest(42))
        info = plan(cfg, 'demo')
        self.assertEqual(
            (
                info['logical_min'],
                info['logical_max'],
                info['retry_overhead_max'],
                info['physical_max'],
            ),
            (480, 1344, 2688, 4032),
        )


class Preflight(unittest.TestCase):
    def test_pinned_identity_must_match_before_inference(self):
        pinned = model('ollama', digest='abc', backend_version='1.0', quantization='Q4')

        def metadata(origin, path, body, timeout):
            self.assertIsNone(body)
            if path == '/api/version':
                return b'{"version":"1.0"}'
            self.assertEqual(path, '/api/tags')
            return b'{"models":[{"name":"local","digest":"abc","details":{"quantization_level":"Q4"}}]}'

        with patch.object(p, 'exchange', side_effect=metadata):
            p.verify_local(pinned)
            for field in ('digest', 'model', 'backend_version', 'quantization'):
                with self.assertRaises(p.Failure):
                    p.verify_local(dict(pinned, **{field: 'different'}))
        with patch.object(p, 'exchange', return_value=b'{"message":"private runtime error"}'):
            with self.assertRaisesRegex(p.Failure, 'envelope'):
                p.verify_local(pinned)

    def test_secret_cannot_be_passed_as_identity(self):
        with patch.dict(os.environ, ARB_API_KEY='redacted-very-secret'):
            for name in ['redacted-very-secret', 'model:sk-redacted-very-secret', 'sk-credential']:
                with self.assertRaises(ConfigurationError):
                    model_config(dict(provider='openai-compatible', model=name))
