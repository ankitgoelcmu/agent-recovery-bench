"""Run from the checkout. Full mode treats any skip as a failed integration gate."""
import argparse
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
args = argparse.ArgumentParser()
args.add_argument('--full', action='store_true')
options = args.parse_args()
# Provider tests use injected responses. Fail even if a provider swallows
# a blocked connection exception. Workers receive no endpoint configuration.
connections = []


def offline(event, args):
    if event == 'socket.connect':
        connections.append(event)
        raise AssertionError('Network disabled for test discovery and execution')


sys.addaudithook(offline)
suite = unittest.defaultTestLoader.discover(str(ROOT))


def tests(items):
    for item in items:
        if isinstance(item, unittest.TestSuite):
            yield from tests(item)
        else:
            yield item


# Require the regression inventory in both modes. Extra tests are welcome,
# but cannot compensate for a dropped module or a missing individual test.
inventory = Path(__file__).with_name('required_tests.txt')
if not inventory.is_file():
    raise SystemExit('Missing required test inventory')
required = set(inventory.read_text(encoding='utf8').splitlines())
if len(required) < 109:
    raise SystemExit('Incomplete required test inventory')
if unittest.defaultTestLoader.errors:
    raise SystemExit('Incomplete discovery\n' + '\n'.join(unittest.defaultTestLoader.errors))
ids = [t.id() for t in tests(suite)]
missing = sorted(required.difference(ids))
if missing:
    raise SystemExit('Incomplete discovery, missing tests\n' + '\n'.join(missing))
if len(set(ids)) != len(ids):
    raise SystemExit('Duplicate test IDs in discovery')
result = unittest.TextTestRunner(verbosity=2).run(suite)
if connections:
    raise SystemExit('Unexpected socket access during tests')
if options.full and result.skipped:
    raise SystemExit('Full verification requires zero skips')
raise SystemExit(not result.wasSuccessful())
