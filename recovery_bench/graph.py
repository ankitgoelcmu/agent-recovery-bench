"""Parent side of the optional adapter. One process boundary per policy batch."""
from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

from .ledger import service
from .scenarios import canonical


def prepare(root, cases):
    jobs = {}
    for case in cases:
        if case.suite != 'combined':
            raise ValueError('LangGraph supports the combined suite')
        folder = root / uuid4().hex
        folder.mkdir(mode=0o700)
        with service(folder / 'service.db', case):
            pass
        jobs[folder] = case
    return jobs


def launch(jobs, phase, policy, adapter=None):
    from dataclasses import asdict
    batch = [dict(folder=str(f.resolve()), setup=asdict(c) if phase == 'start' else None)
             for f, c in jobs.items()]
    subprocess.run([sys.executable, '-E', '-s', '-B', '-m', 'recovery_bench.worker', phase, policy],
                   cwd=Path(__file__).resolve().parent.parent,
                   input=json.dumps(dict(batch=batch, adapter=adapter if phase == 'resume' else None)),
                   text=True, check=True, env={'LANGSMITH_TRACING': 'false',
                                               'LANGCHAIN_TRACING_V2': 'false'})


def collect(folder, expected_case=None):
    try:
        from .validation import decode
        events = [decode(line) for line in (folder / 'events.jsonl').read_text('utf8').splitlines()]
    except (ValueError, OSError, RecursionError):
        events = None
    try:
        with service(folder / 'service.db', readonly=True, expected_case=expected_case) as ledger:
            snapshot = ledger.snapshot()
            canonical(snapshot)
    except (sqlite3.Error, TypeError, ValueError, RecursionError, KeyError):
        snapshot = None
    return dict(events=events, service=snapshot, thread=folder.name)


def restart(cases, policy, adapter=None):
    try:
        for package in ('langgraph', 'langgraph-checkpoint-sqlite'):
            version(package)
    except PackageNotFoundError as exc:
        raise ValueError('Install requirements/requirements-langgraph.txt to run the graph adapter') from exc
    with TemporaryDirectory() as temp:
        jobs = prepare(Path(temp), cases)
        launch(jobs, 'start', policy)
        launch(jobs, 'resume', policy, adapter)
        return [collect(folder, case) for folder, case in jobs.items()]
