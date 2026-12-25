"""Control plane. Only the parent can send requests or update an experiment."""

import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from itertools import batched
from pathlib import Path
from tempfile import TemporaryDirectory

from ..engine import DecisionUnavailable, StepPolicy, simulate
from ..graph import collect, launch, prepare
from ..reporting import comparable
from ..scenarios import canonical, digest
from ..scoring import grade
from ..validation import decode, expected_view, require, same
from . import providers
from .config import check, config, missing_packages
from .integrity import fingerprint, next_view, validate
from .prompt import serialize
from .storage import Incomplete, create, opened


def duration(rec):
    return max(0, time.time() - rec['started'])


class Session:
    """A fresh binding for precisely one episode, with no provider conversation state."""

    def __init__(self, journal, ep):
        self.journal = journal
        self.ep = ep
        self.record = journal.records[ep.key]
        self.step = 0
        self.current = expected_view(ep.case), ep.case.completed
        if self.record['status'] == 'waiting':
            self.record.update(status='active', started=time.time())
            journal.save(ep, self.record)

    def request(self, view, step):
        require(
            self.current
            and type(step) is int
            and step == self.step + 1
            and step <= self.ep.case.spec.budget,
            'duplicate or unexpected model step',
        )
        same(view, self.current[0], 'unpermitted model input')
        self.step = step
        body = serialize(self.ep.model, view)
        if step <= len(self.record['steps']):
            # A previous interpreter durably completed this exact decision.
            answer = providers.replay(self.record['steps'][step - 1], body)
            if answer is None:
                raise Incomplete('request has no recorded response')
        else:
            decision = dict(
                step=step,
                body=body,
                fingerprint=fingerprint(body),
                attempts=[],
                answer=None,
                failure=None,
            )
            self.issue(decision)
            answer = decision['answer']
        self.current = next_view(self.ep.case, self.current, answer['parsed'])
        return answer['parsed']

    def issue(self, decision):
        j, ep, rec = self.journal, self.ep, self.record
        model = ep.model
        if j.tape is not None:
            source = j.tape[ep.key]['steps'][self.step - 1]
            decision.update(
                answer=providers.replay(source, decision['body']), failure=source['failure']
            )
            rec['steps'].append(decision)
        else:
            for index in range(1 + model['transport_retries']):
                attempt = j.reserve(ep, rec, decision)
                then = time.monotonic()
                try:
                    result, usage = providers.infer(
                        model, decision['body'], min(model['timeout_s'], max(0.001, j.remaining()))
                    )
                except providers.Failure as error:
                    attempt.update(
                        status=error.kind, http=error.status, latency=time.monotonic() - then
                    )
                    decision['failure'] = error.kind
                    if error.kind in providers.RETRYABLE and index < model['transport_retries']:
                        j.save(ep, rec)
                        time.sleep(min(0.1 * 2**index, max(0, j.remaining())))
                        continue
                else:
                    attempt.update(
                        status='ok',
                        http=200 if j.meta['mode'] == 'live' else None,
                        usage=usage,
                        latency=time.monotonic() - then,
                    )
                    decision['answer'] = result
                break
        if decision['failure']:
            rec.update(status='failed', elapsed=duration(rec))
        j.save(ep, rec)
        if decision['failure']:
            raise DecisionUnavailable()

    def finish(self, raw):
        if self.record['status'] == 'failed':
            # Keep actual observed calls/effects, but never grade an infrastructure abort.
            self.record['partial'] = raw
            self.journal.save(self.ep, self.record)
            return
        row = grade(self.ep.case, raw, self.journal.cfg['engine'])
        require(not row['verification_errors'], 'invalid execution evidence')
        require(self.step == len(self.record['steps']), 'incomplete decision sequence')
        self.record.update(status='complete', elapsed=duration(self.record), row=row)
        self.journal.save(self.ep, self.record)


def simulator(journal, episodes):
    for ep in episodes:
        session = Session(journal, ep)
        session.finish(simulate(ep.case, StepPolicy(session.request)))


def graph_batch(journal, episodes):
    """One interrupt process followed by a fresh resume process with a private pipe."""
    with TemporaryDirectory() as tmp:
        jobs = prepare(Path(tmp), [e.case for e in episodes])
        sessions = {f: Session(journal, e) for f, e in zip(jobs, episodes, strict=True)}
        launch(jobs, 'start', 'reference')  # start never instantiates a decision policy
        command = [
            sys.executable,
            '-E',
            '-s',
            '-B',
            '-m',
            'recovery_bench.worker',
            'resume',
            'experiment',
        ]
        with subprocess.Popen(
            command,
            cwd=Path(__file__).resolve().parents[2],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            env={'LANGSMITH_TRACING': 'false', 'LANGCHAIN_TRACING_V2': 'false'},
        ) as child:
            try:
                print(
                    canonical([dict(folder=str(f.resolve())) for f in jobs]),
                    file=child.stdin,
                    flush=True,
                )
                for folder, session in sessions.items():
                    while True:
                        event = decode(child.stdout.readline())
                        require(event['thread'] == folder.name, 'incorrect worker identity')
                        if event.get('done') is True:
                            break
                        try:
                            reply = dict(decision=session.request(event['view'], event['step']))
                        except DecisionUnavailable:
                            reply = {}
                        print(canonical(reply), file=child.stdin, flush=True)
                    session.finish(collect(folder, jobs[folder]))
                    if session.record['status'] == 'failed' and journal.tape is None:
                        return
                require(child.wait(timeout=30) == 0, 'worker exit')
            finally:
                if child.poll() is None:
                    child.kill()


def eligible(rec):
    return rec['status'] in ('waiting', 'active') and (
        not rec['steps'] or rec['steps'][-1]['answer'] is not None
    )


def execute(journal, limit=None, allow_live=False):
    validate(journal)
    cfg = journal.cfg
    if journal.meta['mode'] == 'live':
        check(allow_live, 'live endpoints require explicit --allow-live')
    records = list(journal.records.values())
    if journal.tape is None and any(r['status'] == 'failed' for r in records):
        return
    if any(r['status'] == 'active' and not eligible(r) for r in records):
        raise Incomplete('unresolved request, no automatic resubmission')
    pending = [
        ep
        for ep in journal.episodes
        if eligible(journal.records[ep.key])
        and (journal.tape is None or journal.tape[ep.key] is not None)
    ]
    if limit is not None:
        check(type(limit) is int and limit > 0, 'invalid episode tranche')
        pending = pending[:limit]
    check(not missing_packages(cfg), 'install requirements/requirements-langgraph.txt')
    if pending and journal.meta['mode'] == 'live' and journal.remaining() > 0:
        for model in cfg['models']:
            providers.verify_local(model)
    graph = cfg['engine'] == 'langgraph'
    size = 32 if graph else 1
    batches = batched(pending, size)
    with ThreadPoolExecutor(max_workers=cfg['concurrency']) as pool:
        for wave in batched(batches, cfg['concurrency']):
            if journal.remaining() <= 0:
                break
            tasks = [pool.submit(graph_batch if graph else simulator, journal, b) for b in wave]
            stop = False
            for task in tasks:
                try:
                    task.result()
                except Incomplete:
                    stop = True
            if stop or (
                journal.tape is None
                and any(journal.records[e.key]['status'] == 'failed' for b in wave for e in b)
            ):
                break
    validate(journal)


def make_replay(source, destination, engine=None):
    """Copy only the transcript and comparable business outcome, never live credentials."""
    with opened(source) as prior:
        validate(prior)
        cfg = prior.cfg.copy()
        if engine is not None:
            cfg['engine'] = engine
            if engine == 'langgraph':
                check('combined' in cfg['suites'], 'no combined cases to replay')
                cfg['suites'] = ['combined']
        cfg = config(cfg)
        tape = {}
        for ep in prior.episodes:
            if ep.case.suite not in cfg['suites']:
                continue
            rec = prior.records[ep.key]
            if rec['status'] == 'waiting' or (rec['status'] == 'active' and not rec['steps']):
                tape[ep.key] = None
                continue
            if rec['status'] == 'active' or (rec['status'] == 'failed' and not rec['partial']):
                raise Incomplete('incomplete recording')
            tape[ep.key] = dict(
                steps=[dict(s, attempts=[]) for s in rec['steps']],
                outcome=comparable(rec['row'] or dict(evidence=rec['partial'])),
            )
        check(any(tape.values()), 'no recorded episodes to replay')
        source_info = dict(
            experiment_id=prior.meta['experiment_id'],
            mode=prior.meta['mode'],
            configuration_sha256=prior.meta['configuration_sha256'],
            sha256=digest(tape),
        )
        return create(destination, cfg, source_info, tape)
