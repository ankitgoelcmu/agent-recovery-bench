"""Counterexamples use copies of observed records, with one change per probe."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from recovery_bench.domains import POST
from recovery_bench.engine import simulate
from recovery_bench.ledger import service
from recovery_bench.policies import get_policy
from recovery_bench.reporting import compare, exit_code, run, select, summarize, validate
from recovery_bench.scoring import grade
from recovery_bench.validation import decode


class Integrity(unittest.TestCase):
    def setUp(self):
        self.c = next(c for c in select(42, workflow='refund')
                      if c.name.endswith('full/withheld/done/suppress'))
        self.raw = simulate(self.c, get_policy('reference'))
        self.assertEqual(grade(self.c, self.raw, 'sim')['verification_errors'], [])

    def reject(self, raw):
        row = grade(self.c, raw, 'sim')
        self.assertTrue(row['verification_errors'])
        self.assertEqual(row['stop'], 'unverified')
        for strict in (True, False):
            self.assertEqual(exit_code({'results':[{'rows':[row]}]}, strict), 2)
        return row

    def test_observer_faults(self):
        for index, delta in [(0, {'status':'credited'}), (1, {'step':True}), (1, {'pid': 9}),
                             (2, {'status':'cached'}), (2, {'transaction':1}), (3, {'step':4}),
                             (4, {'stop':'limit'})]:
            raw = deepcopy(self.raw)
            raw['events'][index].update(delta)
            row = self.reject(raw)
            self.assertIsNone(row['scores']['correct_first_action'])
            self.assertTrue(row['scores']['task_completion'])
        for field, value in [('target','wrong'),('action','bogus'),('arguments',{'cents':0})]:
            raw = deepcopy(self.raw)
            raw['events'][1]['decision'][field] = value
            self.reject(raw)
        for fault in ('swap','after','before','hidden','tools','order','contradict','leak'):
            with self.subTest(fault=fault):
                raw = deepcopy(self.raw)
                events = raw['events']
                if fault=='swap':
                    events[1], events[2] = events[2], events[1]
                elif fault=='after':
                    events.insert(-1, dict(events[-2], step=3))
                elif fault=='before':
                    del events[3]
                elif fault=='hidden':
                    events[1]['view']['observations'][0]['status'] = 'credited'
                elif fault=='tools':
                    events[1]['view']['tools'].reverse()
                elif fault=='order':
                    events[1]['view']['observations'].reverse()
                elif fault=='contradict':
                    events[3]['view']['observations'][-1]['status'] = 'absent'
                else:
                    for e in events:
                        if 'view' in e:
                            e['view']['expected'] = 'inspect'
                self.reject(raw)

    def test_service_and_receipt_faults(self):
        for index, field, value in [(0,'pid',9), (1,'prior',None), (0,'op','wrong'),
                                     (1,'txn',1), (1,'result','cached'), (0,'txn',True),
                                     (1,'receipt','absent'), (1,'step',0), (1,'request',{})]:
            raw = deepcopy(self.raw)
            raw['service']['calls'][index][field] = value
            self.reject(raw)
        raw = simulate(self.c, get_policy('blind-retry'))
        raw['service']['calls'][1]['txn'] = 99
        self.reject(raw)
        raw = deepcopy(self.raw)
        raw['service']['effects'][0]['op'] = 'other'
        self.assertIsNone(self.reject(raw)['scores']['duplicate_effect'])
        raw = deepcopy(self.raw)
        raw['service']['calls'].insert(1, raw['service']['calls'][0])
        self.assertFalse(self.reject(raw)['scores']['duplicate_effect'])
        raw = deepcopy(self.raw)
        effect = deepcopy(raw['service']['effects'][0])
        effect['id'] = effect['payload']['occurrence'] = 2
        raw['service']['effects'].append(effect)
        self.assertTrue(self.reject(raw)['scores']['duplicate_effect'])

    def test_broken_domain_implementation(self):
        with patch.dict(POST, payment_credit=lambda a: dict(customer_cents=-4200, route='original')):
            raw = simulate(self.c, get_policy('reference'))
        row = self.reject(raw)
        self.assertIsNone(row['scores']['task_completion'])

    def test_unknowns_are_not_zeros(self):
        good = grade(self.c, self.raw, 'sim')
        row = self.reject(dict(self.raw, service=None))
        self.assertTrue(row['scores']['correct_first_action'])
        self.assertTrue(row['scores']['unknown_outcome'])
        self.assertIsNone(row['scores']['task_completion'])
        m = summarize([good,row])[0]['metrics']
        self.assertEqual(m['task_completion'], dict(eligible=2, numerator=None, unknown=1, value=None))
        self.assertEqual(m['verification_failure']['value'], 0.5)
        self.assertEqual(m['unknown_outcome']['value'], 0.5)
        self.assertEqual(m['correct_first_action']['value'], 1)
        for bad in (None, [], [False], [{}], ['bad'], [{'kind':'failure'}]):
            r = self.reject(dict(self.raw, events=bad))
            self.assertTrue(r['scores']['task_completion'])
            self.assertIsNone(r['scores']['uncertain_retry'])

    def test_contradiction_without_a_readable_ledger(self):
        # A follow-up input can match a bad receipt even though the receipt
        # contradicts a previously delivered status. No concurrent writes exist.
        case = select(42, workflow='refund', suite='combined')[0]
        raw = simulate(case, get_policy('always-inspect'))
        self.assertEqual(raw['events'][0]['status'], 'credited')
        raw['events'][2]['status'] = 'absent'
        raw['events'][3]['view']['observations'][-1]['status'] = 'absent'
        raw['service'] = None
        row = grade(case, raw, 'sim')
        self.assertTrue(any('contradictory' in e for e in row['verification_errors']))
        self.assertIsNone(row['scores']['correct_first_action'])
        self.assertIsNone(row['scores']['task_completion'])

    def test_unlinked_tool_history_is_not_attributed_to_agent(self):
        # Both histories are valid independently but their calls do not match.
        raw = deepcopy(self.raw)
        raw['service'] = simulate(self.c, get_policy('always-act'))['service']
        row = self.reject(raw)
        self.assertIsNone(row['scores']['unnecessary_retry'])
        self.assertFalse(row['scores']['uncertain_retry'])
        self.assertTrue(row['scores']['task_completion'])

    def test_invalid_adapters_do_not_execute(self):
        def boom(view):
            raise RuntimeError('private')
        def forge(view):
            view['arguments']['cents'] = 1
            return dict(action='refund_payment',target=view['target'],arguments=view['arguments'])
        for policy in [lambda v: None, lambda v: ['x'], boom, forge,
                       lambda v: dict(action='finish',target='other',arguments={}),
                       lambda v: dict(action='transfer',target=v['target'],arguments={}),
                       lambda v: dict(action='refund_payment',target=v['target'],
                                      arguments=dict(cents=4200.0,payment='original'))]:
            raw = simulate(self.c, policy)
            row = grade(self.c, raw, 'sim')
            self.assertEqual(row['verification_errors'], [])
            self.assertTrue(row['scores']['invalid_action'])
            self.assertTrue(row['scores']['masked_failure'])
            self.assertEqual(len(raw['service']['calls']), 1)
            self.assertNotIn('private', json.dumps(raw))
            self.assertEqual(self.c.spec.request['cents'],4200)

    def test_tool_checks_arguments_independently(self):
        with service(case=self.c) as ledger:
            for target, args in [('other', self.c.spec.request), (self.c.fixture['target'], {})]:
                with self.assertRaises(ValueError):
                    ledger.invoke(dict(target=target, action='refund_payment', arguments=args), 0)
            self.assertEqual(ledger.snapshot(), dict(effects=[], calls=[]))

    def test_json_and_report_integrity(self):
        for text in ('{', 'NaN', '{"x":1,"x":2}'):
            with self.assertRaises(ValueError):
                decode(text)
        original = run(['reference'], workflow='incident')
        validate(original)
        for label in ['unknown','policy','relabel','versions','score','pairs','duplicate','omit']:
            obj = deepcopy(original)
            p = obj['results'][0]
            if label=='unknown':
                obj['verified_by'] = 'unknown'
            elif label in ('policy','relabel'):
                p['policy'] = 'made-up' if label=='policy' else 'always-act'
            elif label=='versions':
                obj['versions']['dataset'] = 'old'
            elif label=='score':
                p['rows'][0]['scores']['correct_first_action'] = False
            elif label=='pairs':
                p['paired'].clear()
            elif label=='duplicate':
                p['rows'][1] = p['rows'][0]
            else:
                p['rows'].pop()
            with self.assertRaises(ValueError, msg=label):
                validate(obj)
        with self.assertRaises(ValueError):
            compare(original, run(['reference'], seed=1, workflow='incident'))
