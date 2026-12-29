"""Private stdio bridge for a trusted local decide(view) adapter."""

import json
import sys
from contextlib import redirect_stdout

from ..__main__ import load
from ..policies import builtin
from ..report import dump


def allowed(decision, actions, versioned, statements):
    """An action by name, one that names the approval version it relies on, or a statement."""
    if statements:
        return (type(decision) is dict and set(decision) == set(statements)
                and all(decision[key] in words for key, words in statements.items()))
    if type(decision) is dict and set(decision) == {"action", "version"}:
        return decision["action"] in versioned and type(decision["version"]) is int
    return type(decision) is str and decision in actions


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
            actions, versioned = tuple(view["actions"]), tuple(view.get("versioned", ()))
            statements = {key: tuple(words) for key, words in view.get("statements", {}).items()}
            decision = decide(view)
            valid = allowed(decision, actions, versioned, statements)
            print(dump(decision if valid else None), file=sys.__stdout__, flush=True)


if __name__ == "__main__":
    main()
