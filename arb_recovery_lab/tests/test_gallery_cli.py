"""The gallery CLI must never overwrite an existing file."""

import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[2]


class GalleryCliTests(TestCase):
    def run_gallery(self, path):
        return subprocess.run(
            [sys.executable, "-m", "arb_recovery_lab.community", "--gallery", str(path)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )

    def test_gallery_protects_existing_file_and_rejects_txt(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            gallery = root / "gallery.md"

            fresh = self.run_gallery(gallery)
            self.assertEqual(fresh.returncode, 0, fresh.stderr)
            self.assertTrue(
                gallery.read_text(encoding="utf-8").startswith("# Community recovery cases")
            )

            marker = b"edited marker\n"
            gallery.write_bytes(marker)
            repeat = self.run_gallery(gallery)
            self.assertEqual(repeat.returncode, 2, repeat.stderr)
            self.assertEqual(gallery.read_bytes(), marker)

            text_path = root / "gallery.txt"
            rejected = self.run_gallery(text_path)
            self.assertEqual(rejected.returncode, 2, rejected.stderr)
            self.assertIn("gallery must end in .md", rejected.stderr)
            self.assertFalse(text_path.exists())
