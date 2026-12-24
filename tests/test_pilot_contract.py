"""Synthetic responses only. No socket access or model server required."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from recovery_bench.models import providers as p
from recovery_bench.models.analysis import status
from recovery_bench.models.config import config, schedule
from recovery_bench.models.integrity import validate
from recovery_bench.models.runner import execute
from recovery_bench.models.storage import create, opened
from recovery_bench.validation import expected_view


class PilotContract(unittest.TestCase):
    def setUp(self):
        self.cfg = config(dict(models=[dict(provider='ollama', model='toy:1b', digest='abc',
                                           transport_retries=2)], workflows=['refund']))
        self.model = self.cfg['models'][0]
        self.view = expected_view(next(schedule(self.cfg)).case)
        self.reply = dict(model='toy:1b', done=True, done_reason='stop',
                          message=dict(role='assistant', content=json.dumps(dict(
                              target=self.view['target'], action='inspect', arguments={}))))

    def read(self, reply):
        return p.interpret(self.model, self.view, json.dumps(reply).encode())[0]

    def test_matching_identity_and_invalid_decision_controls(self):
        self.assertEqual(self.read(self.reply)['validation'], 'valid')
        for content, expected in [('', 'empty'), ('{', 'invalid_json')]:
            reply = dict(self.reply, message=dict(role='assistant', content=content))
            self.assertEqual(self.read(reply)['validation'], expected)
        self.assertEqual(self.read(dict(self.reply, done_reason='length'))['validation'], 'truncated')

    def test_pin_rejects_mismatched_or_missing_identity(self):
        for bad in ['other:1b', None, 5, '']:
            with self.assertRaises(p.Failure):
                self.read(dict(self.reply, model=bad))
        del self.reply['model']
        with self.assertRaises(p.Failure):
            self.read(self.reply)

    def test_pin_rejects_incomplete_envelopes(self):
        for message in [dict(role='assistant'), dict(role='assistant', content=None)]:
            with self.assertRaises(p.Failure):
                self.read(dict(self.reply, message=message))
        del self.reply['done_reason']
        with self.assertRaises(p.Failure):
            self.read(self.reply)

    def test_wrong_model_halts_without_grade_or_retry(self):
        posts = []
        def fake(origin, path, body, timeout, token=None):
            if path == '/api/tags':
                return b'{"models":[{"name":"toy:1b","digest":"abc"}]}'
            posts.append(path)
            return json.dumps(dict(self.reply, model='wrong-private-name')).encode()
        with tempfile.TemporaryDirectory() as tmp, patch.object(p, 'exchange', side_effect=fake):
            with opened(create(Path(tmp) / 'trial', self.cfg)) as j:
                execute(j, allow_live=True)
                self.assertEqual(status(j), 4)
                validate(j)
                record = j.records[j.episodes[0].key]
                self.assertIsNone(record['row'])
                self.assertEqual(record['steps'][0]['failure'], 'identity')
                self.assertNotIn('wrong-private-name', json.dumps(record))
                execute(j, allow_live=True)
                self.assertEqual(posts, ['/api/chat'])
