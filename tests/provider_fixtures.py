"""Shared synthetic HTTP response fixtures."""

import json


def envelope(answer, *, ollama=False, finish='stop', usage=None, **fields):
    msg = dict(role='assistant', content=answer, **fields)
    if ollama:
        data = dict(done=True, message=msg, done_reason=finish, **(usage or {}))
    else:
        data = dict(choices=[dict(finish_reason=finish, message=msg)], usage=usage)
    return json.dumps(data, allow_nan=False).encode()
