"""Private stdio bridge for a trusted local decide(view) adapter."""

import json
import sys
from contextlib import redirect_stdout

from ..__main__ import adapter
from ..policies import builtin
from ..report import dump


def allowed(decision, actions, versioned):
    """An action by name, or one that also names the approval version it relies on."""
    if type(decision) is dict and set(decision) == {"action", "version"}:
        return decision["action"] in versioned and type(decision["version"]) is int
    return type(decision) is str and decision in actions


def main():
    # Reserve stdout for decisions. Never put operator arguments on this command line.
    mode, name = sys.argv[1:]
    with redirect_stdout(sys.stderr):
        decide = adapter(name) if mode == "--adapter" else builtin(name)
        for line in sys.stdin:
            view = json.loads(line)
            if view is None:
                # A clean exit before the terminal handshake is still an incomplete run.
                print("null", file=sys.__stdout__, flush=True)
                return
            # Never serialize arbitrary return values or model text into the protocol.
            actions, versioned = tuple(view["actions"]), tuple(view.get("versioned", ()))
            decision = decide(view)
            valid = allowed(decision, actions, versioned)
            print(dump(decision if valid else None), file=sys.__stdout__, flush=True)


if __name__ == "__main__":
    main()
