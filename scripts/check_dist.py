"""Build both distributions and exercise the installed CLI outside the checkout.

Run from clean source with the declared uv_build backend. Only the local wheel is
installed. No package index, model, API key or publication step is involved.
"""
from contextlib import chdir
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import venv
import zipfile

import uv_build

ROOT = Path(__file__).resolve().parents[1]
LINKS = [sys.executable, '-B', '-m', 'unittest', 'tests.test_demo.Compatibility.test_pypi_description_links']
ENV = {k: v for k, v in os.environ.items() if k not in ('PYTHONPATH', 'PYTHONHOME', 'VIRTUAL_ENV')}
ENV.update(PYTHONNOUSERSITE='1', PYTHONDONTWRITEBYTECODE='1', PIP_NO_INDEX='1', UV_OFFLINE='1')


def run(step, *command, cwd, expected=0):
    print(step, flush=True)
    result = subprocess.run(command, cwd=cwd, env=ENV, capture_output=True, text=True, timeout=90)
    if result.returncode != expected:
        raise SystemExit(f'{result.stdout}{result.stderr}Failed: {step} '
                         f'(expected exit {expected}, got {result.returncode})')
    return result.stdout


def check_gate(arb, cwd):
    # Pin the release plan independently of the reports produced by this build.
    required = 'refund/combined/full/withheld/done/append'
    versions = dict(implementation='1.0.0rc3', dataset='1.0.0', scoring='1.0.0', report_schema='1.0.0')
    plan = dict(seed=42, versions=versions, required_cases=[required])
    (cwd / 'plan.json').write_text(json.dumps(plan), encoding='utf8')
    gate = [arb, 'gate', '--plan', 'plan.json']
    for verdict, policy, suite, code in [
        ('pass', 'reference', 'combined', 0),
        ('fail', 'blind-retry', 'combined', 1),
        ('invalid', 'reference', 'blackout', 2),
    ]:
        report = f'{suite}-{policy}.json'
        run(f'Create {report}', arb, 'run', '--seed', '42', '--workflow', 'refund',
            '--suite', suite, '--policy', policy, '--out', report, cwd=cwd)
        result = json.loads(run(f'Gate {report}, exit {code}', *gate, report, cwd=cwd, expected=code))
        if result != dict(verdict=verdict, policy=policy, required=1,
                          missing=[required] if code == 2 else [], failed=[required] if code == 1 else []):
            raise SystemExit(f'Unexpected gate verdict for {report}: {result}')

    damaged = json.loads((cwd / 'combined-reference.json').read_text(encoding='utf8'))
    damaged['results'][0]['rows'].pop()
    (cwd / 'damaged.json').write_text(json.dumps(damaged), encoding='utf8')
    bad = json.loads(run('Gate damaged evidence, exit 2', *gate, 'damaged.json', cwd=cwd, expected=2))
    if bad.get('verdict') != 'invalid' or 'policy' in bad:
        raise SystemExit(f'Unexpected verdict for unverified evidence: {bad}')


def check_init(arb, cwd, source):
    init = [arb, 'agent', '--init']
    adapter = cwd / 'local_agent.py'
    run('Create a starter with the installed CLI', *init, adapter.name, cwd=cwd)
    starter = (source / 'arb_recovery_lab/examples/my_agent.py').read_bytes()
    if adapter.read_bytes() != starter:
        raise SystemExit('Installed starter differs from the source archive')

    # Exclusive creation must also reject a dangling symlink before following it.
    for target in (adapter, cwd / 'missing.py'):
        link = cwd / 'link.py'
        try:
            link.symlink_to(target.name)
        except OSError as exc:
            if getattr(exc, 'winerror', None) == 1314:  # Windows lacks symlink privilege
                break
            raise
        run(f'Refuse a symlink to {target.name}', *init, link, cwd=cwd, expected=2)
        if not link.is_symlink() or adapter.read_bytes() != starter or (cwd / 'missing.py').exists():
            raise SystemExit('Initialization changed a symlink or its target')
        link.unlink()

    for options in (['--agent', 'safe'], ['--adapter', adapter], ['--build-id', 'test'],
                    ['--out', 'unused.json'], ['--timeout', '10'], ['--reverse']):
        run(f'Refuse --init with {options[0]}', *init, 'unused.py', *options, cwd=cwd, expected=2)
    run('Require a Python filename', *init, 'unused.txt', cwd=cwd, expected=2)
    for option, value in [('--out', 'unused.json'), ('--build-id', 'test')]:
        run(f'Refuse a run with only {option}', arb, 'agent', '--agent', 'safe',
            option, value, cwd=cwd, expected=2)
    if any(cwd.glob('unused.*')):
        raise SystemExit('Invalid invocation created a file')
    return adapter


def check_agent(arb, cwd, source):
    for agent, verdict, payments, code in [('safe', 'pass', [1, 1], 0), ('blind-retry', 'fail', [2, 1], 1)]:
        args = ['--agent', agent, '--build-id', 'wheel-smoke', '--out']
        installed = cwd / f'{agent}.json'
        original = cwd / f'{agent}-source.json'
        run(f'Installed agent {agent}, exit {code}', arb, 'agent', *args, installed, cwd=cwd, expected=code)
        run(f'Source example {agent}', sys.executable, '-B', '-m', 'arb_recovery_lab.examples.agent_pair',
            *args, original, cwd=source, expected=code)
        pair = json.loads(installed.read_text(encoding='utf8'))
        if pair != json.loads(original.read_text(encoding='utf8')):
            raise SystemExit(f'Installed and source results differ for {agent}')
        if (pair['completion'] != 'complete' or pair['verdict'] != verdict
                or [e['grade']['payments'] for e in pair['episodes']] != payments
                or any(e['completion'] != 'complete' or e['verdict'] != verdict for e in pair['episodes'])):
            raise SystemExit(f'Unexpected saved pair for {agent}: {pair}')

    adapter = check_init(arb, cwd, source)
    for verdict, code in [('pass', 0), ('incomplete', 2)]:
        if code == 2:
            edited = b'def decide(view): return "invalid"\n'
            adapter.write_bytes(edited)
            run('Refuse to overwrite an edited adapter', arb, 'agent', '--init', adapter,
                cwd=cwd, expected=2)
            if adapter.read_bytes() != edited:
                raise SystemExit('Initialization overwrote an edited adapter')
        output = cwd / f'adapter-{verdict}.json'
        run(f'Installed adapter, exit {code}', arb, 'agent', '--adapter', adapter,
            '--build-id', 'outside-repo', '--out', output, cwd=cwd, expected=code)
        pair = json.loads(output.read_text(encoding='utf8'))
        if pair['verdict'] != verdict or len(pair['episodes']) != 2:
            raise SystemExit(f'Unexpected adapter result: {pair}')
        if code == 2 and any(e.get('reason') != 'invalid_decision' for e in pair['episodes']):
            raise SystemExit('An invalid decision must leave the episode incomplete')


def check_installed_gates(arb, python, cwd):
    """Exercise both release-gate evidence formats using only installed commands."""
    posted = 'posted-retained-handoff-lost'
    absent = 'absent-retained-handoff-lost'

    agent_report = cwd / 'installed-agent.json'
    agent_plan = cwd / 'installed-agent-plan.json'
    build_id = 'wheel-smoke'
    run('Create a safe AGENT pair with the installed CLI', arb, 'agent', '--agent', 'safe',
        '--build-id', build_id, '--out', agent_report.name, cwd=cwd)
    agent_plan.write_text(json.dumps(dict(
        schema='arb-agent/0.1', suite='retained',
        versions=dict(arb='1.0.0rc3', lab='0.1.0', mcp='2025-11-25'),
        agent='safe', model='scripted', build_id=build_id,
        required_cases=[posted, absent],
    )), encoding='utf8')

    def gate(step, plan, report, expected, verdict):
        result = json.loads(run(step, arb, 'gate', '--plan', plan.name, report.name,
                                cwd=cwd, expected=expected))
        if result.get('verdict') != verdict:
            raise SystemExit(f'Unexpected installed gate result for {report.name}: {result}')

    gate('Installed AGENT gate accepts the complete safe pair', agent_plan,
         agent_report, 0, 'pass')

    incomplete_agent = json.loads(agent_report.read_text(encoding='utf8'))
    incomplete_agent['episodes'].pop()
    missing_episode = cwd / 'installed-agent-missing-episode.json'
    missing_episode.write_text(json.dumps(incomplete_agent), encoding='utf8')
    gate('Installed AGENT gate rejects a missing episode', agent_plan,
         missing_episode, 2, 'invalid')

    lab_report = cwd / 'installed-lab.json'
    lab_plan = cwd / 'installed-lab-plan.json'
    run('Create a two-trial core Lab report with the installed Python', python, '-I',
        '-m', 'arb_recovery_lab', 'run', '--suite', 'core', '--policy', 'payment-first',
        '--trials', '2', '--out', lab_report.name, cwd=cwd)
    lab_plan.write_text(json.dumps(dict(
        schema='arb-lab/0.1', suite='core', policy='payment-first',
        trials=2, trial_kind='scripted', required_cases=[absent],
    )), encoding='utf8')
    gate('Installed Lab gate accepts the complete safe report', lab_plan,
         lab_report, 0, 'pass')

    incomplete_lab = json.loads(lab_report.read_text(encoding='utf8'))
    incomplete_lab['rows'] = [row for row in incomplete_lab['rows'] if row['trial'] == 1]
    missing_trial = cwd / 'installed-lab-missing-trial.json'
    missing_trial.write_text(json.dumps(incomplete_lab), encoding='utf8')
    gate('Installed Lab gate rejects a missing trial', lab_plan,
         missing_trial, 2, 'invalid')


with tempfile.TemporaryDirectory() as folder:
    out = Path(folder).resolve()
    if out.is_relative_to(ROOT):
        raise SystemExit('Choose a temporary directory outside the checkout')
    run('README links in the checkout', *LINKS, cwd=ROOT)
    with chdir(ROOT):
        archive = out / uv_build.build_sdist(str(out))
        wheel = out / uv_build.build_wheel(str(out))
    with tarfile.open(archive) as files:
        files.extractall(out, filter='data')
    source = out / archive.name.removesuffix('.tar.gz')
    run('README links in the source archive', *LINKS, cwd=source)
    run('Verdict contract tests in the source archive', sys.executable, '-B', '-m',
        'unittest', 'tests.test_verdict_contract', cwd=source)

    # Users installing the source archive must get the same files as wheel users.
    rebuilt = out / 'rebuilt'
    rebuilt.mkdir()
    with chdir(source):
        second = rebuilt / uv_build.build_wheel(str(rebuilt))
    with zipfile.ZipFile(wheel) as files, zipfile.ZipFile(second) as other:
        packages = {name.split('/')[0] for name in files.namelist() if '.dist-info/' not in name}
        if packages != {'recovery_bench', 'arb_recovery_lab'}:
            raise SystemExit(f'Unexpected packages in the wheel: {sorted(packages)}')
        if (set(files.namelist()) != set(other.namelist())
                or any(files.read(name) != other.read(name) for name in files.namelist())):
            raise SystemExit('Wheel built from the sdist differs from the checkout build')

    venv.create(out / 'smoke', with_pip=True)
    windows = os.name == 'nt'
    scripts = out / 'smoke' / ('Scripts' if windows else 'bin')
    python = scripts / ('python.exe' if windows else 'python')
    arb = scripts / ('arb.exe' if windows else 'arb')
    cwd = out / 'outside'
    cwd.mkdir()
    version = tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf8'))['project']['version']
    run(f'Install agent-recovery-bench=={version} from the local wheel', python, '-I', '-m', 'pip',
        '--isolated', 'install', '--no-deps', '--no-index', '--only-binary=:all:', '--find-links', out,
        f'agent-recovery-bench=={version}', cwd=cwd)
    run('Check for missing dependencies', python, '-I', '-m', 'pip', 'check', cwd=cwd)
    expected_identity = run(
        'Checkout version identity', sys.executable, '-B', '-m', 'recovery_bench',
        '--version', cwd=ROOT,
    ).strip()
    identity = run('Installed version', arb, '--version', cwd=cwd).strip()
    if identity != expected_identity:
        raise SystemExit(
            f'Installed CLI identity differs from the exact checkout identity: '
            f'{identity!r} != {expected_identity!r}'
        )
    rows = json.loads(run('Installed demo', arb, 'demo', '--json', cwd=cwd))
    if len(rows) != 4 or any(row['verification_errors'] for row in rows):
        raise SystemExit(f'Expected four verified demo rows, got {len(rows)}')
    lucky = run('Installed demo --lucky', arb, 'demo', '--lucky', cwd=cwd)
    if 'blind-retry | payments=1 | FAIL' not in lucky or 'reference | payments=1 | PASS' not in lucky:
        raise SystemExit(f'Unexpected lucky-retry demo: {lucky}')
    check_gate(arb, cwd)
    check_agent(arb, cwd, source)
    check_installed_gates(arb, python, cwd)
print(f'{archive.name} and {wheel.name} are ready')
