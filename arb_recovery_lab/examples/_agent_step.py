"""Private stdio bridge for a trusted local decide(view) adapter."""

import json
import sys
from contextlib import redirect_stdout

from ..__main__ import load
from ..policies import builtin
from ..report import dump


def main():
    # Reserve stdout for decisions. Never put operator arguments on this command line.
    mode, name = sys.argv[1:]
    with redirect_stdout(sys.stderr):
        decide = load(name) if mode == "--adapter" else builtin(name)
        for line in sys.stdin:
            view = json.loads(line)
            if view is None:
                # A clean exit before the terminal handshake is still an incomplete run.
                print("null", file=sys.__stdout__, flush=True)
                return
            # Never serialize arbitrary return values or model text into the protocol.
            actions = tuple(view["actions"])
            decision = decide(view)
            valid = type(decision) is str and decision in actions
            print(dump(decision if valid else None), file=sys.__stdout__, flush=True)


if __name__ == "__main__":
    main()
