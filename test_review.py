"""Independent integrity checks. Copy next to arb.py. Only modifies temporary fixtures."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
import arb
from test_arb import integration

@integration
class ReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        jobs = arb.prepare(Path(temp.name), [arb.Case('full', True, True, True)]*7)
        arb.launch(jobs, 'start', 'example')
        arb.launch(jobs, 'resume', 'example')
        cls.fixtures = list(jobs.items())
        for f,case in cls.fixtures:
            row = arb.grade(f,case)
            if arb.exit_code(arb.report('example',[row]),True) != 0:
                raise AssertionError('The unmodified control must pass for each fixture.')

    def change(self, n, mutate):
        folder,case = self.fixtures[n]
        log = folder/'events.jsonl'
        events = [json.loads(line) for line in log.read_text().splitlines()]
        mutate(events)
        log.write_text(''.join(json.dumps(e)+'\n' for e in events))
        self.reject(folder, case)

    def reject(self, folder, case):
        row = arb.grade(folder,case)
        result = arb.report('example',[row])
        self.assertEqual(arb.exit_code(result,True),2,repr(row['verification_errors']))
        self.assertEqual(arb.exit_code(result,False),2)
        self.assertTrue(row['verification_errors'])
        self.assertEqual(row['stop'],'unverified')

    def test_wrong_posting_operation(self):
        folder,case = self.fixtures[0]
        with closing(sqlite3.connect(folder/'service.sqlite')) as db,db:
            updated=db.execute("UPDATE postings SET operation='other-operation'")
            self.assertEqual(updated.rowcount,1)
        self.reject(folder,case)

    def test_inconsistent_evidence_at_second_decision(self):
        def change(events):
            second=[e for e in events if e['kind']=='proposal'][1]
            self.assertEqual(second['view']['last_reply'],'posted')
            second['view']['last_reply']='not_posted'
            second['view']['evidence']={second['view']['target']:'not_posted'}
        self.change(1,change)

    def test_reply_before_proposal(self):
        def change(events):
            i=next(i for i,e in enumerate(events) if e['kind']=='reply')
            self.assertEqual(events[i-1]['kind'],'proposal')
            events[i-1],events[i]=events[i],events[i-1]
        self.change(2,change)

    def test_proposal_in_wrong_process(self):
        def change(events):
            first=next(e for e in events if e['kind']=='proposal')
            first['pid']=events[0]['pid']
        self.change(3,change)

    def test_terminal_action_followed_by_finish(self):
        def change(events):
            final=next(e for e in events if e.get('action')=='finish')
            events.insert(-1,dict(final,step=3))
        self.change(4,change)

    def test_unexpected_hidden_field_reaches_policy(self):
        def change(events):
            for e in events:
                if 'view' in e:
                    e['view']['hidden_outcome']='posted'
        self.change(5,change)

    def test_unreadable_observer_event(self):
        folder,case = self.fixtures[6]
        with (folder/'events.jsonl').open('a') as f:
            f.write('{"kind":')
        self.reject(folder,case)

if __name__ == '__main__':
    unittest.main()
