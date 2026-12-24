"""CLI dispatch for experiment directories. Legacy file commands stay independent."""

import platform
import sqlite3
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from uuid import uuid4

from ..reporting import read
from ..scenarios import canonical, digest
from ..validation import same
from . import providers
from .analysis import compare_runs, csv_text, export, status
from .config import ConfigurationError, check, config, plan
from .integrity import validate
from .runner import execute, make_replay
from .storage import Incomplete, create, opened


def load_config(path):
    try:
        return read(path)
    except (OSError, ValueError, RecursionError):
        raise ConfigurationError('unreadable or ambiguous JSON configuration') from None


def options(args):
    if args.config:
        check(
            all(
                getattr(args, k) is None
                for k in (
                    'model',
                    'endpoint',
                    'engine',
                    'source',
                    'domain',
                    'workflow',
                    'suite',
                    'seed',
                )
            ),
            'edit the configuration instead of mixing overrides',
        )
        data = load_config(args.config)
        if isinstance(data, dict) and data.get('provider') == 'replay':
            check(
                set(data) <= {'provider', 'source', 'engine'}
                and type(data.get('source')) is str
                and data.get('engine') in (None, 'sim', 'langgraph'),
                'invalid replay configuration',
            )
            return None, Path(data['source']), data.get('engine')
        return config(data), None, None
    check(args.provider is not None, 'supply --provider or --config')
    if args.provider == 'replay':
        check(
            args.source
            and all(
                getattr(args, k) is None
                for k in ('model', 'endpoint', 'seed', 'domain', 'workflow', 'suite')
            ),
            'provide --source for replay',
        )
        return None, args.source, args.engine
    check(not args.source, '--source requires replay')
    model = dict(
        provider=args.provider, model=args.model or ('careful' if args.provider == 'mock' else None)
    )
    if args.endpoint is not None:
        model['endpoint'] = args.endpoint
    data = dict(models=[model], engine=args.engine or 'sim')
    for field in ('domain', 'workflow', 'suite'):
        if getattr(args, field):
            data[field + 's'] = [getattr(args, field)]
    if args.seed is not None:
        data['dataset_seeds'] = [args.seed]
    return config(data), None, None


def summary(folder, result):
    meta = result['run']
    print(meta['mode'], meta['config']['engine'], folder, canonical(result['coverage']))
    names = {digest(m): m['model'] for m in meta['config']['models']}
    print(
        'model configuration seed suite graded/scheduled decisions physical valid/answered first recovered duplicate'
    )
    for group in result['groups']:
        if group['by'] == 'all':
            info = group['diagnostics']
            counts = info['counts']
            valid = info['metrics']['valid_response']
            scores = group['benchmark']
            outcomes = []
            for name in ('correct_first_action', 'recovery_success', 'duplicate_effect'):
                metric = scores.get(name)
                outcomes.append(f'{metric["numerator"]}/{metric["eligible"]}' if metric else '-')
            print(
                names[group['model_id']],
                group['model_id'][:10],
                group['seed'],
                group['suite'],
                f'{group["graded"]}/{group["scheduled"]}',
                counts['logical_decisions'],
                counts['physical_requests'],
                f'{valid["numerator"]}/{valid["eligible"]}',
                *outcomes,
            )


def inspect_run(j):
    validate(j)
    if not j.exported():
        raise Incomplete('unfinished run, see the journal and resume command')
    return export(j, verify=True)


def handle(args):
    cmd = args.command
    if cmd == 'providers':
        print(
            canonical(
                {
                    'mock': ['json', 'tools', 'offline'],
                    'replay': ['recorded only', 'offline'],
                    'ollama': ['json', 'tools', 'loopback', 'context', 'top_k', 'think off'],
                    'openai-compatible': ['json', 'tools', 'loopback', 'reasoning_effort none'],
                }
            )
        )
        return 0
    if cmd == 'models':
        print(canonical(providers.inventory()))
        return 0
    if cmd == 'doctor':
        info = dict(python=platform.python_version(), sqlite=sqlite3.sqlite_version)
        for name in ('agent-recovery-bench', 'langgraph', 'langgraph-checkpoint-sqlite'):
            try:
                info[name] = version(name)
            except PackageNotFoundError:
                info[name] = None
        print(canonical(info))
        return 0
    if cmd in ('report', 'validate'):
        with opened(args.file) as j:
            result = inspect_run(j)
            if cmd == 'validate':
                print('verified', canonical(result['coverage']))
            else:
                if args.csv:
                    with args.csv.open('x', encoding='utf8', newline='') as f:
                        f.write(csv_text(result))
                if args.json:
                    print(canonical(result))
                else:
                    summary(args.file, result)
            return status(j)
    if cmd == 'compare':
        check(len(args.files) == 2, 'supply two run directories')
        if Path(args.files[0]).samefile(args.files[1]):
            with opened(args.files[0]) as j:
                inspect_run(j)
                print(canonical(compare_runs(j, j)))
                return status(j)
        with opened(args.files[0]) as left, opened(args.files[1]) as right:
            inspect_run(left)
            inspect_run(right)
            print(canonical(compare_runs(left, right)))
            return status(left) or status(right)
    if cmd == 'resume':
        folder = args.run
    else:
        if cmd == 'run':
            check(not (args.run and args.out), 'choose one new run directory')
            cfg, source, engine = options(args)
            folder = args.run or args.out
        else:
            cfg, source, engine = None, args.run, args.engine
            folder = args.out
        folder = folder or Path('runs') / uuid4().hex
        if source:
            with opened(source) as prior:
                inspect_run(prior)
                cfg = prior.cfg.copy()
                if engine:
                    cfg['engine'] = engine
                    if engine == 'langgraph':
                        check('combined' in cfg['suites'], 'no combined cases to replay')
                        cfg['suites'] = ['combined']
                cfg = config(cfg)
        if args.max_episodes is not None:
            check(args.max_episodes > 0, 'invalid episode tranche')
        if getattr(args, 'csv', None):
            check(not args.csv.exists(), 'CSV destination exists')
        if getattr(args, 'dry_run', False):
            print(canonical(plan(cfg, folder, replay=bool(source))))
            return 0
        if not source and cfg['models'][0]['provider'] != 'mock':
            check(args.allow_live, 'live endpoints require explicit --allow-live')
        check(not folder.exists(), 'run directory already exists')
        if source:
            make_replay(source, folder, engine)
        else:
            create(folder, cfg)
    with opened(folder) as j:
        if cmd == 'resume' and args.config:
            same(j.cfg, config(load_config(args.config)), 'resume configuration mismatch')
        if cmd == 'resume' and j.exported():
            inspect_run(j)
        if cmd == 'resume' and status(j) != 5:
            validate(j)
            result = export(j, verify=j.exported())
        else:
            try:
                execute(j, args.max_episodes, getattr(args, 'allow_live', False))
            except Incomplete:
                validate(j)
                export(j)
                raise
            result = export(j)
        summary(folder, result)
        if getattr(args, 'csv', None):
            with args.csv.open('x', encoding='utf8', newline='') as f:
                f.write(csv_text(result))
        return status(j, args.strict)


def dispatch(args):
    try:
        return handle(args)
    except ConfigurationError as exc:
        print('arb: configuration:', exc, file=sys.stderr)
        return 3
    except providers.Failure as exc:
        print('arb: provider:', exc.kind, file=sys.stderr)
        return 4
    except (Incomplete, KeyboardInterrupt) as exc:
        print('arb: incomplete:', str(exc) or 'interrupted', file=sys.stderr)
        return 5
    except (
        OSError,
        ValueError,
        TypeError,
        ImportError,
        KeyError,
        IndexError,
        AttributeError,
        RecursionError,
        sqlite3.Error,
        subprocess.SubprocessError,
    ) as exc:
        # Never forward arbitrary endpoint data, configuration values or secret-bearing exceptions.
        print('arb: verification or storage failure', type(exc).__name__, file=sys.stderr)
        return 2
