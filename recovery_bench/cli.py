"""Local, synthetic Agent Recovery Bench."""
import argparse
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

from . import VERSIONS
from .domains import WORKFLOWS, BY_NAME
from .policies import NAMES
from .reporting import compare, exit_code, read, run, select, validate, write_csv
from .scenarios import canonical, manifest, SUITES
from .validation import require, same


def parser():
    p = argparse.ArgumentParser(prog='arb', description=__doc__)
    p.add_argument('--version', action='version',
                   version=f"ARB 1.0.0rc4 (report implementation {VERSIONS['implementation']})")
    sub = p.add_subparsers(dest='command', required=True)
    demo = sub.add_parser('demo', help='Compare retry and inspection after a hidden refund')
    from . import gate
    from arb_recovery_lab.examples import agent_pair
    for name, module in [('gate', gate), ('agent', agent_pair)]:
        command = sub.add_parser(name, help=module.__doc__, description=module.__doc__)
        module.configure(command)
        command.set_defaults(handle=module.execute, command_parser=command)
    output = demo.add_mutually_exclusive_group()
    output.add_argument('--lucky', action='store_true', help='Compare two one-payment outcomes')
    output.add_argument('--json', action='store_true', help='Show the four full graded traces')
    sub.add_parser('list', help='Show workflows and policies')
    g = sub.add_parser('generate', help='Emit a deterministic evaluator manifest')
    g.add_argument('--seed', type=int, default=42)
    g.add_argument('--out', type=Path)
    plan = sub.add_parser('plan', help='Write a release plan for arb gate from the case catalog, without a run')
    plan.add_argument('--seed', type=int, default=42)
    plan.add_argument('--domain', choices=sorted({w.domain for w in WORKFLOWS}))
    plan.add_argument('--workflow', choices=sorted(BY_NAME))
    plan.add_argument('--suite', choices=SUITES)
    plan.add_argument('--out', type=Path, required=True, help='New JSON plan')
    r = sub.add_parser('run', help='Run selected episodes')
    r.add_argument('--seed', type=int)
    r.add_argument('--engine', choices=('sim','langgraph'))
    r.add_argument('--domain', choices=sorted({w.domain for w in WORKFLOWS}))
    r.add_argument('--workflow', choices=sorted(BY_NAME))
    r.add_argument('--suite', choices=SUITES)
    choice = r.add_mutually_exclusive_group()
    choice.add_argument('--policy', choices=NAMES)
    choice.add_argument('--all-policies', action='store_true')
    choice.add_argument('--adapter', type=Path, help='Trusted local .py file exporting decide(view)')
    choice.add_argument('--provider',help='mock, ollama, openai-compatible or replay')
    choice.add_argument('--config',type=Path,help='JSON experiment configuration')
    r.add_argument('--model')
    r.add_argument('--endpoint')
    r.add_argument('--source',type=Path,help='Recorded run for replay')
    r.add_argument('--dry-run',action='store_true')
    r.add_argument('--allow-live',action='store_true',help='Permit loopback inference')
    r.add_argument('--max-episodes',type=int)
    r.add_argument('--run',type=Path,help='New experiment directory')
    r.add_argument('--out', type=Path, help='New JSON report')
    r.add_argument('--csv', type=Path, help='New grouped metrics CSV')
    r.add_argument('--strict', action='store_true')
    v = sub.add_parser('validate', help='Recheck a manifest or report, or smoke-test the default grid')
    v.add_argument('file', nargs='?')
    c = sub.add_parser('compare', help='Show paired contrasts or verify parity of two reports')
    c.add_argument('files', nargs='*')
    t = sub.add_parser('report', help='Summarize a verified report')
    t.add_argument('file', nargs='?')
    t.add_argument('--csv', type=Path)
    t.add_argument('--json',action='store_true')
    sub.add_parser('providers',help='List provider capabilities')
    sub.add_parser('doctor',help='Check dependencies without contacting a service')
    m=sub.add_parser('models',help='Read local Ollama tags')
    m.add_argument('--provider',choices=['ollama'],required=True)
    for cmd in ('resume','replay'):
        a=sub.add_parser(cmd)
        a.add_argument('--run',type=Path,required=True)
        a.add_argument('--max-episodes',type=int)
        a.add_argument('--strict',action='store_true')
        if cmd=='resume':
            a.add_argument('--config',type=Path)
            a.add_argument('--allow-live',action='store_true')
        else:
            a.add_argument('--engine',choices=('sim','langgraph'))
            a.add_argument('--out',type=Path)
    return p


def display(report):
    print('policy suite n first completed uncertain duplicate recovered unverified')
    for result in report['results']:
        for g in result['groups']:
            if g['domain'] != '*':
                continue
            fields = []
            for key in ('correct_first_action','task_completion','uncertain_retry','duplicate_effect',
                        'recovery_success','verification_failure'):
                m = g['metrics'].get(key)
                fields.append('-' if not m else f"{m['numerator']}/{m['eligible']}" if not m['unknown']
                              else 'unknown')
            print(result['policy'], g['suite'], g['n'], *fields)


def write_json(path, data):
    with path.open('x', encoding='utf8') as out:
        out.write(canonical(data) + '\n')


def execute(args):
    if hasattr(args, 'handle'):
        return args.handle(args, args.command_parser)
    cmd = args.command
    if cmd == 'demo':
        from .demo import examples, lucky, render
        rows = examples()
        print(canonical(rows) if args.json else lucky(rows) if args.lucky else render(rows))
        return 0
    if (cmd in ('providers','doctor','models','resume','replay')
        or cmd=='run' and (args.provider is not None or args.config or args.model is not None
            or args.endpoint or args.source or args.run or args.dry_run or args.allow_live
            or args.max_episodes is not None)
        or cmd in ('report','validate') and args.file and Path(args.file).is_dir()
        or cmd=='compare' and any(Path(f).is_dir() for f in args.files)):
        from .models.commands import dispatch
        return dispatch(args)
    if cmd=='run':
        args.engine=args.engine or 'sim'
        args.seed=42 if args.seed is None else args.seed
        args.policy=args.policy or 'reference'
    if cmd == 'list':
        print('Policies', *NAMES)
        for w in WORKFLOWS:
            print(w.domain, w.name, w.operation)
    elif cmd == 'generate':
        data = manifest(args.seed)
        if args.out:
            write_json(args.out, data)
            print(len(data['cases']), 'cases', data['sha256'])
        else:
            print(canonical(data))
    elif cmd == 'plan':
        cases = sorted(c.name for c in select(args.seed, args.domain, args.workflow, args.suite))
        text = json.dumps(dict(seed=args.seed, versions=VERSIONS, required_cases=cases), indent=2)
        with args.out.open('x', encoding='utf8') as out:
            out.write(text + '\n')
        print(len(cases), 'required cases')
    elif cmd == 'validate':
        obj = read(args.file) if args.file else run(['reference'])
        if 'cases' in obj:
            require(type(obj['seed']) is int, 'bad seed')
            same(obj, manifest(obj['seed']), 'invalid manifest')
        else:
            validate(obj)
        print('verified')
    elif cmd == 'compare':
        require(len(args.files) <= 2, 'compare accepts up to two paths')
        if len(args.files) == 2:
            print(json.dumps(compare(*map(read, args.files))))
        else:
            report = read(args.files[0]) if args.files else run(['blind-retry'])
            validate(report)
            print(canonical({r['policy']: dict(paired=r['paired'], interaction=r['interaction']) for r in report['results']}))
    else:
        if cmd == 'run':
            for path in (args.out, args.csv):
                require(not path or not path.exists(), 'destination already exists')
            require(not args.csv or not args.out or args.csv.resolve() != args.out.resolve(),
                    'choose distinct destinations')
            names = NAMES if args.all_policies else ['custom' if args.adapter else args.policy]
            adapter = str(args.adapter.resolve()) if args.adapter else None
            report = run(names, args.seed, args.engine, args.domain, args.workflow, args.suite, adapter)
            if args.out:
                write_json(args.out, report)
        else:
            report = read(args.file) if args.file else run(NAMES)
            validate(report)
            if args.json:
                print(canonical(report))
                return exit_code(report)
        if args.csv:
            write_csv(report, args.csv)
        display(report)
        return exit_code(report, getattr(args, 'strict', False))
    return 0


def main():
    args = parser().parse_args()
    try:
        return execute(args)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError, RecursionError,
            ImportError, sqlite3.Error, subprocess.CalledProcessError) as exc:
        print(f'arb: {exc}', file=sys.stderr)
        return 2
