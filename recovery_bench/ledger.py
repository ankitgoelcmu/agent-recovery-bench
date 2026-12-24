"""Synthetic single-operation service. The observer never writes effects."""
from contextlib import contextmanager
import os
import sqlite3

from .domains import BY_NAME
from .scenarios import canonical
from .validation import decode


def stored_object(value):
    # Treat ambiguous fields as unavailable. Keep the other evidence stream.
    try:
        obj = decode(value) if type(value) is str else None
        if type(obj) is dict:
            canonical(obj)
            return obj
    except (ValueError, TypeError, RecursionError):
        pass
    return None


def configuration(case):
    # SQLite stores the initial completion flag as an integer. Matched cases
    # may share the operation key even when their service settings differ.
    return (case.workflow, case.fixture['target'], case.key, int(case.completed), case.backend)


def initial_request(case):
    return dict(target=case.fixture['target'], action=case.spec.operation, arguments=case.spec.request)


class Ledger:
    def __init__(self, db, pid):
        self.db = db
        self.pid = pid

    def create(self, case, owner):
        self.db.executescript("""
            CREATE TABLE binding (owner TEXT, expected TEXT);
            CREATE TABLE settings (workflow TEXT, target TEXT, op TEXT, completed INTEGER, backend TEXT);
            CREATE TABLE effects (id INTEGER PRIMARY KEY, op TEXT, payload TEXT);
            CREATE TABLE calls (seq INTEGER PRIMARY KEY, step INTEGER, pid INTEGER, op TEXT,
                                request TEXT, prior INTEGER, result TEXT, txn INTEGER, receipt TEXT);
        """)
        with self.db:
            values = configuration(case)
            self.db.execute('INSERT INTO settings VALUES (?, ?, ?, ?, ?)', values)
            self.db.execute('INSERT INTO binding VALUES (?, ?)', (owner, canonical(values)))

    def check_binding(self, owner, expected_case):
        # Detect accidental substitutions. This is not an authenticated journal.
        settings = self.db.execute('SELECT * FROM settings').fetchmany(2)
        bound = self.db.execute('SELECT owner, expected FROM binding').fetchmany(2)
        if len(settings) != 1 or len(bound) != 1:
            raise ValueError('ambiguous service identity')
        actual = canonical(tuple(settings[0]))
        if tuple(bound[0]) != (owner, actual):
            raise ValueError('wrong service owner or settings')
        if expected_case is not None and actual != canonical(configuration(expected_case)):
            raise ValueError('service does not match selected case')

    def invoke(self, request, step):
        """Commit the invocation and possible effect before exposing a receipt."""
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            name, target, key, done, backend = self.db.execute('SELECT * FROM settings').fetchone()
            spec = BY_NAME[name]
            action = request['action']
            if action not in (spec.operation, 'inspect'):
                raise ValueError('unsupported tool')
            expected = dict(target=target, action=action,
                            arguments=spec.request if action == spec.operation else {})
            if canonical(request) != canonical(expected):
                raise ValueError('wrong request')
            prior, count = self.db.execute('SELECT max(id),count(*) FROM effects WHERE op=?',
                                           (key,)).fetchone()
            txn = None
            if action == 'inspect':
                result = 'observed'
                receipt = (spec.readback or spec.confirmed) if prior else 'absent'
            elif step == 0 and not done:
                result = receipt = 'absent'
            elif prior and backend == 'suppress':
                result, txn, receipt = 'cached', prior, spec.confirmed
            else:
                effect = spec.business_effect(target, request['arguments'], count + 1)
                txn = self.db.execute('INSERT INTO effects(op,payload) VALUES (?,?)',
                                      (key, canonical(effect))).lastrowid
                result, receipt = 'created', spec.confirmed
            self.db.execute('''INSERT INTO calls(step,pid,op,request,prior,result,txn,receipt)
                               VALUES (?,?,?,?,?,?,?,?)''',
                            (step, self.pid, key, canonical(request), prior, result, txn, receipt))
        return receipt

    def _records(self, sql, field):
        """Isolate each evidence stream, including unreadable SQLite values."""
        try:
            rows = [dict(r) for r in self.db.execute(sql)]
            for row in rows:
                row[field] = stored_object(row.get(field))
            canonical(rows)
            return rows
        except (sqlite3.Error, ValueError, TypeError, RecursionError):
            return None

    def snapshot(self):
        return dict(calls=self._records('SELECT * FROM calls ORDER BY seq', 'request'),
                    effects=self._records('SELECT * FROM effects ORDER BY id', 'payload'))


@contextmanager
def service(path=None, case=None, *, readonly=False, expected_case=None):
    if path is None:
        db = sqlite3.connect(':memory:')
    else:
        if case is not None:
            path.touch(exist_ok=False)
        mode = 'ro' if readonly else 'rw'
        db = sqlite3.connect(path.resolve().as_uri() + '?mode=' + mode, uri=True)
    try:
        db.row_factory = sqlite3.Row
        ledger = Ledger(db, 0 if path is None else os.getpid())
        owner = path.parent.name if path is not None else None
        if case is not None:
            ledger.create(case, owner)
        if path is not None:
            ledger.check_binding(owner, expected_case or case)
        yield ledger
    finally:
        db.close()
