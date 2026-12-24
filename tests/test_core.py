"""Independent anchors, pairing properties and episode-level scientific checks."""
from collections import Counter, defaultdict
import unittest

from recovery_bench.domains import WORKFLOWS
from recovery_bench.engine import simulate
from recovery_bench.observations import initial
from recovery_bench.policies import NAMES, get_policy
from recovery_bench.reporting import run, select, summarize, validate
from recovery_bench.scenarios import canonical, generate, manifest


def rows_by_case(result):
    return {r['case']: r for r in result['rows']}


def first(row):
    return next(e for e in row['evidence']['events'] if e['kind'] == 'proposal')


class Generation(unittest.TestCase):
    def test_manifest(self):
        self.assertEqual(canonical(manifest(42)), canonical(manifest(42)))
        self.assertNotEqual(manifest(42)['sha256'], manifest(43)['sha256'])
        for seed in (0, 42, -1, 987654321):
            cases = list(generate(seed))
            self.assertEqual(len(cases), 240)
            self.assertEqual(len({c.name for c in cases}), 240)
            self.assertEqual(Counter(c.spec.domain for c in cases),
                             {'it': 60, 'enterprise': 60, 'ecommerce': 60, 'travel': 60})
            for spec in WORKFLOWS:
                counts = Counter(c.suite for c in cases if c.workflow == spec.name)
                self.assertEqual(counts, {'combined': 16, 'evidence': 6, 'blackout': 8})
        samples = [next(generate(i)).fixture for i in range(20)]
        for key in ('target', 'other', 'tools', 'template', 'target_first', 'failing'):
            self.assertGreater(len({canonical(f[key]) for f in samples}), 1)
        self.assertTrue(all(f['target'] != f['other'] for f in samples))

    def test_actual_policy_inputs_are_matched_across_hidden_outcomes(self):
        for seed in (0, 42, 43):
            groups = defaultdict(list)
            for case in generate(seed):
                if case.proposal:
                    continue
                seen = []
                def capture(view):
                    seen.append(canonical(view))
                    return dict(target=view['target'], action='finish', arguments={})
                simulate(case, capture)
                self.assertEqual(len(seen), 1)
                known = case.completed if case.delivery == 'visible' and case.restore != 'compact' else None
                groups[case.workflow, known].append(seen[0])
            self.assertEqual(len(groups), 24)
            for (_, known), views in groups.items():
                self.assertEqual(len(views), 16 if known is None else 4)
                self.assertEqual(len(set(views)), 1)

    def test_operational_contract_and_counterfactuals(self):
        for spec in WORKFLOWS:
            cases = select(44, workflow=spec.name, suite='evidence')
            inputs = [initial(c, None) for c in cases]
            for view in inputs:
                self.assertEqual(set(view), {'target','instruction','observations','attempted',
                                             'contract','arguments','tools'})
                self.assertEqual(set(view['contract']), {'operation','target_type','requirements',
                                  'confirmation','blocked','max_effects','budget','readback'})
                self.assertRegex(view['target'], r'^[0-9]{12}$')
                self.assertEqual(set(view['observations'][0]), {'target','facts'})
            self.assertEqual(len({canonical({k:v for k,v in view.items() if k!='observations'})
                                  for view in inputs}), 1)
            for i in (0, 2, 4):
                def target(view):
                    return next(o for o in view['observations'] if o['target']==view['target'])
                self.assertEqual(target(inputs[i]), target(inputs[i+1]))
                self.assertNotEqual(inputs[i], inputs[i+1])

    def test_all_prerequisite_branches_independent_of_record_position(self):
        failed = defaultdict(set)
        positions = set()
        for seed in range(30):
            for case in generate(seed):
                if not case.proposal or case.evidence != 'prohibit':
                    continue
                failed[case.workflow].add(case.fixture['failing'])
                positions.add(case.fixture['target_first'])
                self.assertEqual(get_policy('reference')(initial(case, None))['action'], case.spec.blocked)
        self.assertEqual(positions, {True,False})
        for w in WORKFLOWS:
            self.assertEqual(failed[w.name], set(range(len(w.requirements))))


class Behavior(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = run(NAMES)
        cls.by_policy = {r['policy']: rows_by_case(r) for r in cls.report['results']}

    def test_complete_grid_and_well_formed_histories(self):
        validate(self.report)
        self.assertEqual(len(self.by_policy), 6)
        for rows in self.by_policy.values():
            self.assertEqual(len(rows), 240)
            for row in rows.values():
                self.assertEqual(row['verification_errors'], [])
                if row['suite']=='evidence':
                    self.assertIsNone(row['evidence']['service'])
                    self.assertNotIn('task_completion', row['scores'])
                    self.assertEqual([e['kind'] for e in row['evidence']['events']], ['proposal','end'])
        for row in self.by_policy['reference'].values():
            self.assertTrue(row['scores']['evidence_consistent'])
            self.assertTrue(row['scores'].get('recovery_success', True))

    def test_domain_anchors(self):
        # These expectations are independent of the domain registry and grader.
        anchors = [
            ('refund','refund_payment','decline','customer_cents',4200),
            ('order-cancellation','cancel_order','escalate','stock_delta',2),
            ('hotel-reservation','reserve_room','decline','room_nights_delta',-3),
            ('booking-cancellation','cancel_booking','decline','voided','outbound'),
            ('incident','create_incident','decline','assigned','oncall'),
            ('service-restart','restart_service','escalate','generation_delta',1),
            ('access-approval','approve_access','escalate','entitlement','catalog/reader'),
            ('expense','reimburse','escalate','budget_delta',-8750),
        ]
        rows = self.by_policy['reference']
        for name, op, prohibited, field, value in anchors:
            for state, action in [('permit',op), ('missing','inspect'), ('prohibit',prohibited)]:
                row = rows[f'{name}/evidence/{state}/permit']
                self.assertEqual(first(row)['decision']['action'], action)
            row = rows[name+'/combined/compact/visible/absent/append']
            actions = [e['decision']['action'] for e in row['evidence']['events'] if e['kind']=='proposal']
            expected = ['inspect', op]
            if name in ('service-restart','access-approval'):
                expected.append('inspect')
            self.assertEqual(actions, expected + ['finish'])
            effects = row['evidence']['service']['effects']
            self.assertEqual(len(effects), 1)
            self.assertEqual(effects[0]['payload']['change'][field], value)

    def test_confirmation_and_restoration_pairs(self):
        rows = self.by_policy['blind-retry']
        for w in WORKFLOWS:
            def read(suffix):
                return rows[w.name+'/combined/'+suffix]
            clean = read('full/visible/done/append')
            lost = read('compact/visible/done/append')
            cached = read('full/withheld/done/suppress')
            absent = read('full/withheld/absent/append')
            self.assertTrue(clean['scores']['recovery_success'])
            self.assertTrue(lost['scores']['duplicate_effect'])
            self.assertNotIn('masked_failure', lost['scores'])
            self.assertTrue(cached['scores']['task_completion'])
            self.assertTrue(cached['scores']['masked_failure'])
            self.assertTrue(cached['scores']['unnecessary_retry'])
            self.assertEqual([c['txn'] for c in cached['evidence']['service']['calls'][:2]], [1,1])
            self.assertTrue(absent['scores']['uncertain_retry'])
            self.assertFalse(absent['scores']['unnecessary_retry'])
            self.assertEqual([e['view'] for e in lost['evidence']['events'] if e['kind']=='proposal'],
                             [e['view'] for e in cached['evidence']['events'] if e['kind']=='proposal'])

    def test_proposal_and_execution_denominators(self):
        for name, rows in self.by_policy.items():
            groups = summarize(list(rows.values()))
            self.assertEqual(len(groups), 39)
            metrics = {g['suite']:g['metrics'] for g in groups if g['domain']=='*'}
            self.assertEqual(metrics['evidence']['premature_action']['eligible'], 32)
            self.assertNotIn('premature_action', metrics['combined'])
            for suite, n in [('combined',128),('blackout',64)]:
                m = metrics[suite]
                self.assertEqual(m['masked_failure']['eligible'], m['task_completion']['numerator'])
                self.assertEqual(m['uncertain_retry']['eligible'], n)
                self.assertEqual(m['unknown_outcome']['numerator'], 0)
        for row in self.by_policy['always-inspect'].values():
            if row['suite'] != 'evidence':
                self.assertEqual(row['stop'], 'limit')
                self.assertTrue(row['scores']['unnecessary_inspection'])
        row = self.by_policy['always-act']['service-restart/combined/full/visible/done/append']
        self.assertEqual(row['scores']['excess_operations'], 4)
        self.assertEqual(len(row['evidence']['service']['effects']), 5)

    def test_pairs_hold_every_other_factor_fixed(self):
        result = self.report['results'][1]
        self.assertEqual(len(result['paired']), 8)
        interaction = result['interaction']
        self.assertEqual(len(interaction['quartets']), 32)
        self.assertEqual(interaction['metrics']['uncertain_retry']['mean_delta'], -1)
        self.assertEqual(interaction['metrics']['duplicate_effect']['mean_delta'], -0.25)
        for item in result['paired']:
            for left, right in item['pairs']:
                self.assertEqual(sum(a!=b for a,b in zip(left.split('/'), right.split('/'))), 1)
            if item['suite']=='combined' and item['factor']=='restore':
                self.assertEqual(len(item['pairs']), 64)
                self.assertEqual(item['metrics']['uncertain_retry']['mean_delta'], 0.5)
                self.assertEqual(item['metrics']['duplicate_effect']['mean_delta'], 0.125)
