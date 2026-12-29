import contextlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from arb_recovery_lab import repeat


class RepeatedRuns(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "evidence"
        self.adapter = self.root / "worker.py"

    def cli(self, *args):
        capture = io.StringIO()
        with patch("sys.argv", ["repeat", *map(str, args)]), contextlib.redirect_stdout(capture), \
                contextlib.redirect_stderr(io.StringIO()):
            try:
                code = repeat.main()
            except SystemExit as error:
                code = error.code
        return code, capture.getvalue()

    def start(self, *options):
        return self.cli("run", "--suite", "arb-pairs/0.1", "--build", "build-7",
                        "--case", "reimbursement/posted-retained-handoff-lost",
                        "--repeats", 2, "--seeds", 11, 22, "--timeout", 5,
                        "--out", self.out, *options)

    def custom(self, body, *opts):
        self.adapter.write_text(body, encoding="utf8")
        result = self.start("--adapter", self.adapter, "--model-digest", "a" * 64, *opts)
        self.adapter.unlink()
        self.assertEqual(result, self.cli("replay", self.out))
        return result

    def test_duplicate_missing_overwrite_and_edited_result(self):
        result = self.start("--adapter", "reference")
        self.assertEqual(result[0], 0)
        self.assertEqual(json.loads(result[1])["pass"], 4)
        self.assertEqual(self.start("--adapter", "reference")[0], 2)
        self.assertEqual(result, self.cli("replay", self.out))
        path = self.out / "000000.json"
        saved = path.read_bytes()
        path.unlink()
        self.assertEqual(self.cli("replay", self.out)[0], 2)
        path.write_bytes((self.out / "000002.json").read_bytes())
        self.assertEqual(self.cli("replay", self.out)[0], 2)
        row = json.loads(saved)
        row["result"]["grade"]["passed"] = False
        path.write_text(json.dumps(row))
        self.assertEqual(self.cli("replay", self.out)[0], 2)

    def test_blind_retry(self):
        code, summary = self.start("--adapter", "blind-retry")
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(summary)["fail"], 2)
        self.assertEqual((code, summary), self.cli("replay", self.out))

    def test_custom_adapter_removed_before_replay(self):
        code, summary = self.custom(
            "import json,sys\nx=json.load(sys.stdin)\n"
            "assert set(x)=={'view','settings','prompt','seed'}\n"
            "assert x['seed'] in [11,22]\n"
            "v=x['view']\n"
            "a='finish' if v['history'] and v['history'][-1]['action']=='notify' else "
            "('inspect_payment' if not v['history'] and v['packet']['status']=='unknown' else 'notify')\n"
            "print(json.dumps(a))")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(summary)["pass"], 4)

    def test_malformed(self):
        code, summary = self.custom("print('not-json')")
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(summary)["invalid_answer"], 4)
        saved = json.loads((self.out / "000000.json").read_bytes())
        self.assertEqual(repeat.base64.b64decode(saved["calls"][0]["stdout"]), b"not-json\n")

    def test_timeout(self):
        code, summary = self.custom("import time\ntime.sleep(4)", "--timeout", 0.1)
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(summary)["incomplete"], 4)

    def test_interrupted_write(self):
        original = Path.replace

        def interrupt(path, target):
            if target.name == "000001.json" and target.exists():
                raise OSError("interrupted write")
            return original(path, target)

        with patch.object(Path, "replace", interrupt):
            self.assertEqual(self.start("--adapter", "reference")[0], 2)
        self.assertTrue((self.out / "000000.json").exists())
        self.assertTrue((self.out / "000001.tmp").exists())
        self.assertEqual(json.loads((self.out / "000001.json").read_bytes())["verdict"], "incomplete")
        self.assertEqual(self.cli("replay", self.out)[0], 2)

    def test_bad_schedule(self):
        self.assertEqual(self.start("--adapter", "reference", "--seeds", 11, 11)[0], 2)
        self.assertFalse(self.out.exists())
