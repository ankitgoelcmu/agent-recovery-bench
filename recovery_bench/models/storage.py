"""Atomic local episode journal. State transitions are committed before external I/O."""

import fcntl
import os
import sqlite3
import time
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from uuid import uuid4

from ..scenarios import canonical, digest, manifest
from ..validation import decode, require, same
from .config import FORMAT, config, schedule
from .prompt import JSON_FORMAT, SYSTEM, TOOL_FORMAT


class Incomplete(Exception):
    pass


def atomic(path, text):
    with NamedTemporaryFile('w', dir=path.parent, delete=False, encoding='utf8') as out:
        out.write(text)
        out.flush()
        os.fsync(out.fileno())
    os.replace(out.name, path)


def initial(run_id, episode):
    return dict(
        experiment_id=run_id,
        **episode.identity,
        status='waiting',
        started=None,
        elapsed=None,
        steps=[],
        row=None,
        partial=None,
    )


def metadata(cfg, run_id, created, episodes, source):
    return dict(
        format=FORMAT,
        experiment_id=run_id,
        created=created,
        config=cfg,
        configuration_sha256=digest(cfg),
        prompt_sha256=digest([SYSTEM, JSON_FORMAT, TOOL_FORMAT]),
        manifests={str(seed): manifest(seed)['sha256'] for seed in cfg['dataset_seeds']},
        schedule_sha256=digest([ep.key for ep in episodes]),
        mode='replay' if source else ('mock' if cfg['models'][0]['provider'] == 'mock' else 'live'),
        source=source,
    )


def create(folder, cfg, source=None, tape=None):
    cfg = config(cfg)
    episodes = list(schedule(cfg))
    run_id = uuid4().hex
    meta = metadata(cfg, run_id, time.time(), episodes, source)
    folder = Path(folder)
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    atomic(folder / 'run.json', canonical(meta) + '\n')
    if source:
        atomic(folder / 'tape.json', canonical(tape) + '\n')
    with closing(sqlite3.connect(folder / 'run.sqlite')) as db, db:
        db.executescript("""
            CREATE TABLE header (checksum TEXT NOT NULL);
            CREATE TABLE episodes (id TEXT PRIMARY KEY, value TEXT NOT NULL, checksum TEXT NOT NULL);
            CREATE TABLE exported (id INTEGER PRIMARY KEY CHECK(id=1));
        """)
        db.execute('INSERT INTO header VALUES (?)', (digest(meta),))
        for ep in episodes:
            rec = initial(run_id, ep)
            db.execute('INSERT INTO episodes VALUES (?,?,?)', (ep.key, canonical(rec), digest(rec)))
    return folder


class Journal:
    def __init__(self, folder, db):
        self.folder, self.db = folder, db
        meta = decode((folder / 'run.json').read_text('utf8'))
        self.meta = meta
        self.cfg = config(meta['config'])
        self.episodes = list(schedule(self.cfg))
        same(
            meta,
            metadata(
                self.cfg, meta['experiment_id'], meta['created'], self.episodes, meta['source']
            ),
            'experiment metadata mismatch',
        )
        require(
            db.execute('SELECT * FROM header').fetchall() == [(digest(meta),)],
            'configuration mismatch',
        )
        self.tape = None
        if meta['source']:
            self.tape = decode((folder / 'tape.json').read_text('utf8'))
            require(
                digest(self.tape) == meta['source']['sha256']
                and set(self.tape) == {e.key for e in self.episodes},
                'replay tape mismatch',
            )
        self.records = {}
        for key, value, checksum in db.execute('SELECT * FROM episodes'):
            record = decode(value)
            require(
                key not in self.records and digest(record) == checksum,
                'duplicate or corrupt episode',
            )
            self.records[key] = record
        keys = [ep.key for ep in self.episodes]
        require(
            len(set(keys)) == len(keys) and set(keys) == set(self.records),
            'missing or duplicate episode',
        )
        self.lock = Lock()
        self.stopped = any(r['status'] == 'failed' for r in self.records.values())
        self.physical = sum(
            len(s['attempts'])
            for r in self.records.values()
            for s in r['steps']
            if meta['mode'] == 'live'
        )
        require(self.physical <= self.cfg['request_budget'], 'request budget exceeded')

    def exported(self):
        """An export is current only after both derived files reached disk."""
        return bool(self.db.execute('SELECT id FROM exported').fetchone())

    def mark_exported(self):
        with self.db:
            self.db.execute('INSERT OR IGNORE INTO exported VALUES (1)')

    def save(self, ep, rec):
        with self.lock:
            self._commit(ep, rec)

    def _commit(self, ep, rec):
        with self.db:
            self.db.execute('DELETE FROM exported')
            changed = self.db.execute(
                'UPDATE episodes SET value=?, checksum=? WHERE id=?',
                (canonical(rec), digest(rec), ep.key),
            )
            require(changed.rowcount == 1, 'unknown episode')
        # Serialize a terminal stop with reservations across all workers.
        # Already reserved attempts can still record their actual outcomes.
        if rec['status'] == 'failed':
            self.stopped = True

    def remaining(self):
        return self.meta['created'] + self.cfg['runtime_budget_s'] - time.time()

    def reserve(self, ep, rec, decision):
        with self.lock:
            if self.stopped:
                raise Incomplete('provider failure stopped new requests')
            live = self.meta['mode'] == 'live'
            if self.remaining() <= 0 or (live and self.physical >= self.cfg['request_budget']):
                raise Incomplete('experiment limit reached')
            self.physical += int(live)
            decision['failure'] = None
            attempt = dict(
                id=uuid4().hex,
                number=len(decision['attempts']) + 1,
                status='pending',
                http=None,
                latency=None,
                usage=None,
            )
            if not decision['attempts']:
                rec['steps'].append(decision)
            decision['attempts'].append(attempt)
            self._commit(ep, rec)
            return attempt


@contextmanager
def opened(folder):
    folder = Path(folder)
    path = folder / 'run.sqlite'
    require(path.is_file() and not path.is_symlink(), 'missing experiment journal')
    # macOS flock on SQLite itself would conflict with its byte-range locks.
    with (folder / 'run.json').open('rb') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Incomplete('another process owns this run') from None
        with closing(
            sqlite3.connect(path.resolve().as_uri() + '?mode=rw', uri=True, check_same_thread=False)
        ) as db:
            yield Journal(folder, db)
