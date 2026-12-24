"""One synthetic order per database. Only the mock service writes postings."""
from contextlib import closing
import os
from pathlib import Path
import sqlite3


def create(path: Path, posted: bool, dedup: bool):
    path.touch(exist_ok=False)
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript("""
            CREATE TABLE settings (initial_post INTEGER, dedup INTEGER);
            CREATE TABLE postings (id INTEGER PRIMARY KEY, operation TEXT);
            CREATE TABLE calls (id INTEGER PRIMARY KEY, operation TEXT, phase TEXT,
                                pid INTEGER, step INTEGER, tool TEXT, result TEXT,
                                txn INTEGER, prior_txn INTEGER);
        """)
        db.execute("INSERT INTO settings VALUES (?, ?)", (posted, dedup))


def connect(path, mode):
    # Never recreate a lost database during inspection, resume or grading.
    return sqlite3.connect(path.resolve().as_uri() + '?mode=' + mode, uri=True)


def invoke(path, operation, tool, step):
    """Commit the invocation and any new effect atomically before returning."""
    if tool not in ('refund', 'inspect'):
        raise ValueError(tool)
    with closing(connect(path, 'rw')) as db, db:
        db.execute('BEGIN IMMEDIATE')
        posted, dedup = db.execute('SELECT * FROM settings').fetchone()
        existing = db.execute('SELECT id FROM postings WHERE operation=? ORDER BY id DESC',
                              (operation,)).fetchone()
        txn = None
        if tool == 'inspect':
            result = 'posted' if existing else 'not_posted'
        elif step == 0 and not posted:
            result = 'not_posted'
        elif dedup and existing:
            result, txn = 'cached', existing[0]
        else:
            txn = db.execute('INSERT INTO postings(operation) VALUES (?)',
                             (operation,)).lastrowid
            result = 'created'
        phase = 'initial' if step == 0 else 'recovery'
        db.execute("""
            INSERT INTO calls(operation, phase, pid, step, tool, result, txn, prior_txn)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (operation, phase, os.getpid(), step, tool, result, txn,
              existing[0] if existing else None))
        # A fresh receipt reports current status only. Never reveal a cache hit,
        # prior posting, transaction ID or backend behavior to the agent.
        return 'posted' if txn else result


class PostingOperationError(sqlite3.DatabaseError):
    """This single-operation ledger contains a posting for a different key."""


def audit(path, *, expected_operation=None):
    with closing(connect(path, 'ro')) as db:
        db.row_factory = sqlite3.Row
        postings = list(db.execute('SELECT id, operation FROM postings ORDER BY id'))
        if expected_operation is not None and any(
                row['operation'] != expected_operation for row in postings):
            raise PostingOperationError('posting belongs to another operation')
        ledger = [f"txn-{r['id']}" for r in postings]
        calls = [dict(r) for r in db.execute("""
            SELECT id, operation, phase, pid, step, tool, result, txn, prior_txn
            FROM calls ORDER BY id
        """)]
        for call in calls:
            # SQLite's column affinities alone do not enforce a record shape.
            if (any(type(call[k]) is not int for k in ('id', 'pid', 'step'))
                    or any(not isinstance(call[k], str)
                           for k in ('operation', 'phase', 'tool', 'result'))):
                raise sqlite3.DataError('invalid invocation fields')
            for key, label in (('txn', 'transaction'), ('prior_txn', 'prior_transaction')):
                txn = call.pop(key)
                if txn is not None:
                    if type(txn) is not int or txn < 1:
                        raise sqlite3.DataError('invalid transaction ID')
                    call[label] = f'txn-{txn}'
        return ledger, calls
