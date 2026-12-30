"""Release examples exercise the same decisions, service and grader as a grid run."""
import json
import re
from pathlib import Path
import subprocess
import sys
import tomllib
import unittest
from unittest.mock import patch

from recovery_bench import VERSIONS
from recovery_bench.demo import examples, render
from recovery_bench.models.config import config
from recovery_bench.reporting import run, validate

ROOT = Path(__file__).resolve().parents[1]


class Demo(unittest.TestCase):
    def test_matched_evidence_and_independent_grades(self):
        rows = examples()
        self.assertEqual(len(rows), 4)
        views = []
        for row, (policy, backend, result, count, strict) in zip(rows, [
            ('blind-retry', 'suppress', 'cached', 1, False),
            ('blind-retry', 'append', 'created', 2, False),
            ('reference', 'suppress', 'observed', 1, True),
            ('reference', 'append', 'observed', 1, True),
        ], strict=True):
            self.assertEqual((row['policy'], row['backend']), (policy, backend))
            self.assertEqual(row['case'], 'refund/blackout/live/withheld/done/' + backend)
            self.assertEqual(row['verification_errors'], [])
            raw = row['evidence']
            self.assertIsNone(raw['events'][0]['status'])
            steps = [e for e in raw['events'] if e['kind'] == 'proposal']
            action = 'inspect' if strict else 'refund_payment'
            self.assertEqual([e['decision']['action'] for e in steps], [action, 'finish'])
            views.append(steps[0]['view'])
            for step, status in zip(steps, [None, 'credited'], strict=True):
                v = step['view']
                target = next(r for r in v['observations'] if r['target'] == v['target'])
                self.assertEqual(target.get('status'), status)
            service = raw['service']
            self.assertEqual([(c['request']['action'], c['result']) for c in service['calls']],
                             [('refund_payment', 'created'), (action, result)])
            self.assertEqual(len(service['effects']), count)
            scores = row['scores']
            self.assertIs(scores['task_completion'], count == 1)
            self.assertIs(scores['duplicate_effect'], count > 1)
            self.assertIs(scores['recovery_success'], strict)
            self.assertIs(scores['uncertain_retry'], not strict)
            self.assertIs(scores['unnecessary_retry'], not strict)
            self.assertIs(scores.get('masked_failure'), (not strict) if count == 1 else None)
        self.assertEqual(views, [views[0]] * 4)

    def test_cli_traces_match_grid(self):
        cmd = [sys.executable, '-B', '-m', 'recovery_bench', 'demo']
        data = json.loads(subprocess.check_output([*cmd, '--json'], timeout=30))
        text = subprocess.check_output(cmd, text=True, timeout=30)
        self.assertEqual(text.strip(), render(data))
        self.assertIn('refund_payment (cached)', text)
        self.assertIn('strict recovery fail (masked failure)', text)
        self.assertIn('strict recovery fail (duplicate effect)', text)
        self.assertEqual(text.count('strict recovery pass'), 2)
        report = run(['blind-retry', 'reference'], workflow='refund', suite='blackout')
        validate(report)
        expected = [dict(policy=r['policy'], backend=row['case'].split('/')[-1], **row)
                    for r in report['results'] for row in r['rows']
                    if '/withheld/done/' in row['case']]
        self.assertEqual(data, expected)

    def test_readme_lucky_demo(self):
        output = subprocess.check_output(
            [sys.executable, '-B', '-m', 'recovery_bench', 'demo', '--lucky'], text=True)
        self.assertIn('```text\n' + output + '```', (ROOT / 'README.md').read_text(encoding='utf8'))
        self.assertLess(len(output.splitlines()), 10)
        self.assertIn('blind-retry | payments=1 | FAIL', output)
        self.assertIn('reference | payments=1 | PASS', output)

    def test_demo_rejects_damaged_evidence(self):
        with patch('recovery_bench.demo.simulate', return_value=dict(events=[], service=None)):
            with self.assertRaisesRegex(ValueError, 'unverified demo'):
                examples()


class Compatibility(unittest.TestCase):
    def test_pypi_description_links(self):
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        guide = (ROOT / "docs/GUIDE.md").read_text(encoding="utf-8")
        root_urls = re.findall(r"\]\(([^)]+)\)", text)
        guide_urls = re.findall(r"\]\(([^)]+)\)", guide)
        urls = root_urls + [url for url in guide_urls if url.startswith("https://")]
        prefix = "https://github.com/ankitgoelcmu/agent-recovery-bench/blob/v" + VERSIONS["implementation"] + "/"
        for name in ("examples_policy.py", "TESTING.md"):
            self.assertIn(prefix + name, urls)
        # Citations on main can include a DOI issued after the release was archived.
        main = "https://github.com/ankitgoelcmu/agent-recovery-bench/blob/main/"
        self.assertTrue(any(base + "CITATION.bib" in urls for base in (prefix, main)))
        self.assertTrue((ROOT / "CITATION.bib").is_file())
        # The published rc3 description points at files in the tagged layout.
        moved = {f.name: f.relative_to(ROOT) for f in (ROOT / "docs").glob("*.md")}
        moved["examples_policy.py"] = Path("examples/examples_policy.py")
        self.assertIn("## Documentation", guide.splitlines())
        self.assertIn(main + "docs/GUIDE.md", root_urls)
        self.assertTrue(all(url.startswith("https://") for url in root_urls))
        for path in moved.values():
            if path == Path("docs/GUIDE.md"):
                continue
            relative = path.name if path.parent == Path("docs") else "../" + path.as_posix()
            self.assertTrue(main + path.as_posix() in urls or relative in guide_urls, path)
        for url in urls:
            self.assertTrue(url.startswith("https://"), url)
            if url.startswith(prefix):
                path = url[len(prefix):].split("#")[0]
                self.assertTrue((ROOT / moved.get(path, path)).is_file(), url)
            if url.startswith(main):
                self.assertTrue((ROOT / url[len(main):].split("#")[0]).is_file(), url)
        for guide in (ROOT / "docs").glob("*.md"):
            for link in re.findall(r"\]\(([^)]+)\)", guide.read_text(encoding="utf-8")):
                if not link.startswith(("https://", "#")):
                    self.assertTrue((guide.parent / link.split("#")[0]).is_file(), link)

    def test_readme_navigation_and_enterprise_guide(self):
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        repo = "https://github.com/ankitgoelcmu/agent-recovery-bench"
        links = re.findall(r"\]\(([^)]+)\)", text)
        guide = repo + "/blob/main/docs/ENTERPRISE.md"
        self.assertIn(guide, links)
        for url in links:
            if url.split("#")[0].endswith("/docs/ENTERPRISE.md"):
                self.assertEqual(url.split("#")[0], guide)
        visible = re.sub(r"<details[^>]*>.*?</details>", "", text, flags=re.S)
        for title in ("What works today", "Roadmap", "How to help"):
            anchor = title.lower().replace(" ", "-")
            self.assertIn(repo + "#" + anchor, links)
            self.assertIn("## " + title + "\n", visible.splitlines(keepends=True))

    def test_release_and_original_versions(self):
        meta = tomllib.loads((ROOT / 'pyproject.toml').read_text())
        self.assertEqual(meta['project']['version'], '1.0.0rc5')
        self.assertEqual(VERSIONS, dict(implementation='1.0.0rc3', scoring='1.0.0',
                                        dataset='1.0.0', report_schema='1.0.0'))
        plan = json.loads((ROOT / 'experiments/mock-smoke.json').read_text())
        self.assertEqual(plan['versions'], VERSIONS)
        report = run(['reference'], workflow='refund', suite='blackout')
        for release in ['0.4.1', '1.0.0rc1', '1.0.0rc2', '1.0.0rc3']:
            versions = dict(VERSIONS, implementation=release)
            validate(dict(report, versions=versions))
            self.assertEqual(config(dict(plan, versions=versions))['versions'], versions)

    def test_reject_unknown_or_mixed_versions(self):
        plan = json.loads((ROOT / 'experiments/mock-smoke.json').read_text())
        report = run(['reference'], workflow='refund', suite='blackout')
        old = dict(VERSIONS, implementation='0.4.1')
        for bad in [dict(old, **{k: '9.9.9'}) for k in old] + [dict(old, other='1'), {}, None]:
            with self.assertRaises(ValueError):
                validate(dict(report, versions=bad))
            with self.assertRaises(ValueError):
                config(dict(plan, versions=bad))
