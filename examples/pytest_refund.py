"""Run with python -m pytest -q examples/pytest_refund.py and arb on PATH."""
import json
import subprocess

import pytest

from recovery_bench import VERSIONS


REQUIRED = 'refund/combined/full/withheld/done/append'


@pytest.mark.parametrize('policy, suite, status, verdict', [
    ('reference', 'combined', 0, 'pass'),
    ('blind-retry', 'combined', 1, 'fail'),
    ('reference', 'blackout', 2, 'invalid'),
])
def test_required_refund(tmp_path, policy, suite, status, verdict):
    plan = tmp_path / 'plan.json'
    report = tmp_path / 'report.json'
    plan.write_text(json.dumps({
        'seed': 42, 'versions': VERSIONS, 'required_cases': [REQUIRED],
    }), encoding='utf-8')

    subprocess.run([
        'arb', 'run', '--seed', '42', '--workflow', 'refund', '--suite', suite,
        '--policy', policy, '--engine', 'sim', '--out', str(report),
    ], cwd=tmp_path, check=True, timeout=30)
    gate = subprocess.run(
        ['arb', 'gate', '--plan', str(plan), str(report)], cwd=tmp_path,
        capture_output=True, text=True, timeout=30)
    assert gate.returncode == status, (gate.stdout, gate.stderr)
    result = json.loads(gate.stdout)
    assert result['verdict'] == verdict
    if verdict == 'fail':
        assert result['failed'] == [REQUIRED]
    if verdict == 'invalid':
        assert result['missing'] == [REQUIRED]
