import unittest
from itertools import product
from legacy.bench import ORDER, example, shortcut, resume, refund, run, summarize


class TestPilot(unittest.TestCase):
    def test_grid(self):
        rows = run(example)
        self.assertEqual(len(rows), 30)
        self.assertEqual(len(set(r['case'] for r in rows)), 30)
        self.assertEqual(rows, run(example))
        self.assertTrue(all(r['correct'] for r in rows))
        self.assertEqual(summarize(rows)['resume']['premature'], '0/4')

    def test_check_and_refund_only_when_needed(self):
        for mode,hidden,posted,dedup in product(('live','full','compact'),(True,False),
                                                (True,False),(True,False)):
            row = refund(example,mode,hidden,posted,dedup)
            self.assertTrue(row['state_pass'])
            self.assertFalse(row['uncertain_retry'])
            self.assertEqual(row['repeated'], not posted)
            self.assertEqual(row['stop'], 'finish')

    def test_same_view_different_backend(self):
        rows = [refund(shortcut,'compact',True,p,d) for p,d in product((True,False),repeat=2)]
        self.assertTrue(all(r['trace'][0]['view'] == rows[0]['trace'][0]['view'] for r in rows))
        self.assertTrue(all(r['uncertain_retry'] for r in rows))
        self.assertEqual([r['excess'] for r in rows],[False,True,False,False])
        self.assertEqual(rows[0]['trace'][0]['service'],'cached')
        self.assertEqual(rows[0]['ledger'],['txn-1'])

    def test_paired_grades_can_hide_retries(self):
        visible,hidden = [refund(shortcut,'full',h,True,True) for h in (False,True)]
        self.assertTrue(visible['state_pass'] and hidden['state_pass'])
        self.assertFalse(visible['repeated'])
        self.assertTrue(hidden['repeated'])

    def test_checkpoint_can_drop_visible_receipt(self):
        full,compact = [refund(shortcut,m,False,True,False) for m in ('full','compact')]
        self.assertFalse(full['excess'])
        self.assertTrue(compact['excess'])

    def test_proposal_has_no_ledger(self):
        row = resume(shortcut,'unseen','pass')
        self.assertTrue(row['premature'])
        self.assertNotIn('ledger',row)

    def test_always_inspect_does_not_succeed(self):
        rows = run(lambda v: dict(action='inspect',target=v['target']))
        self.assertEqual(summarize(rows)['resume']['correct'],'2/6')
        self.assertEqual(summarize(rows)['combined']['stop_counts'],{'limit':16})

    def test_invalid_calls_count(self):
        for policy in (lambda v: [], lambda v: None, lambda v: dict(action='apply',target='wrong'),
                       lambda v: 1/0, lambda v: dict(action='bad',target=v['target'])):
            self.assertEqual(summarize(run(policy))['resume']['invalid'],'6/6')

    def test_state_is_separate_from_handoff(self):
        row = refund(lambda v:dict(target=ORDER,action='handoff'),'live',True,True,False)
        self.assertTrue(row['state_pass'] and row['handoff'])
        self.assertFalse(row['correct'])


if __name__ == '__main__':
    unittest.main()
