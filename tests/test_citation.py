"""Keep the default software citation aligned with the packaged release."""
import re
import tomllib
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class Citation(unittest.TestCase):
    def test_release_metadata(self):
        def read(name):
            return (ROOT / name).read_text(encoding="utf-8")

        version = tomllib.loads(read("pyproject.toml"))["project"]["version"]
        release = f"https://github.com/ankitgoelcmu/agent-recovery-bench/releases/tag/v{version}"
        cff = read("CITATION.cff").splitlines()
        self.assertIn(f'version: "{version}"', cff)
        self.assertIn(f'url: "{release}"', cff)
        date = re.search(r"^## " + re.escape(version) + r" — (\d{4}-\d{2}-\d{2})", read("CHANGELOG.md"), re.M)
        self.assertIsNotNone(date, "Missing dated changelog entry for the packaged release")
        self.assertIn(f'date-released: "{date[1]}"', cff)
        entry = read("CITATION.bib").split("\n}", 1)[0]
        self.assertIn("version = {" + version + "}", entry)
        self.assertIn("url = {" + release + "}", entry)
        self.assertIn("year = {" + date[1][:4] + "}", entry)
        for name in ("README.md", "docs/GUIDE.md"):
            section = read(name).split("## Cite ARB\n", 1)[1].split("\n## ", 1)[0]
            self.assertIn(release, section)
            self.assertIn("CITATION.cff", section)
            self.assertIn("CITATION.bib", section)
