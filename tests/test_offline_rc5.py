from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from examples import offline_rc5 as offline


class Bundle(unittest.TestCase):
    def test_missing_or_changed_wheel_stops_before_install(self):
        with TemporaryDirectory() as tmp, patch.object(offline.subprocess, "run") as run:
            root = Path(tmp)
            with self.assertRaises(ValueError):
                offline.check(root)
            (root / offline.WHEEL).write_bytes(b"x" * 214535)
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                offline.check(root)
            run.assert_not_called()
