"""One exchange at a time. No redirects, proxies, arbitrary plugin paths or implicit retries."""

import http.client
import operator
import os
from urllib.parse import urlsplit

from ..scenarios import canonical
from ..validation import decode
from .config import integer

FAILURES = {'timeout', 'transport', 'rate_limit', 'server', 'http', 'provider', 'envelope', 'identity'}
RETRYABLE = {'timeout', 'transport', 'rate_limit', 'server'}
INVALID = {
    'empty',
    'truncated',
    'multiple_calls',
    'unexpected_call',
    'invalid_json',
    'duplicate_key',
    'non_finite',
    'wrong_target',
    'wrong_arguments',
    'unsupported_action',
    'fields',
    'tool_shape',
}
MAX_BYTES = 1024 * 1024


class Failure(Exception):
    """Only fixed categories and numeric status codes may reach the journal."""

    def __init__(self, kind, status=None):
        self.kind = kind if kind in FAILURES else 'provider'
        self.status = status
        super().__init__(self.kind)


def exchange(origin, path, body, timeout, token=None):
    parts = urlsplit(origin)
    client = http.client.HTTPSConnection if parts.scheme == 'https' else http.client.HTTPConnection
    # Host and port are checked again here for direct library callers.
    if parts.hostname not in ('127.0.0.1', 'localhost', '::1') or parts.username or parts.password:
        raise Failure('provider')
    host = '127.0.0.1' if parts.hostname == 'localhost' else parts.hostname
    connection = client(host, parts.port, timeout=timeout)
    headers = {'Content-Type': 'application/json', 'Accept': 'application/json'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    try:
        connection.request(
            'GET' if body is None else 'POST',
            path,
            body=None if body is None else body.encode('utf8'),
            headers=headers,
        )
        response = connection.getresponse()
        code = response.status
        if code != 200:
            kind = {429: 'rate_limit', 408: 'timeout', 504: 'timeout'}.get(
                code, 'server' if code >= 500 else 'http'
            )
            raise Failure(kind, code)
        raw = response.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise Failure('envelope', 200)
        return raw
    except TimeoutError:
        raise Failure('timeout') from None
    except (OSError, http.client.HTTPException):
        raise Failure('transport') from None
    finally:
        connection.close()


def inventory():
    data = decode(exchange('http://127.0.0.1:11434', '/api/tags', None, 5))
    return [
        dict(
            model=m['name'],
            digest=m['digest'],
            bytes=m['size'],
            quantization=m.get('details', {}).get('quantization_level') or None,
        )
        for m in data['models']
    ]


def verify_local(model):
    """Check an explicitly pinned Ollama identity before the first live request."""
    if model['provider'] != 'ollama' or not (
        model['digest'] or model['quantization'] or model['backend_version']
    ):
        return
    try:
        origin = model['endpoint']
        timeout = model['timeout_s']
        if model['digest'] or model['quantization']:
            tags = decode(exchange(origin, '/api/tags', None, timeout))
            matches = [m for m in tags['models'] if m['name'] == model['model']]
            if len(matches) != 1 or (model['digest'] and matches[0]['digest'] != model['digest']):
                raise Failure('provider')
            q = matches[0].get('details', {}).get('quantization_level')
            if model['quantization'] and model['quantization'] != q:
                raise Failure('provider')
        if model['backend_version']:
            version = decode(exchange(origin, '/api/version', None, timeout))['version']
            if version != model['backend_version']:
                raise Failure('provider')
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        raise Failure('envelope') from None


def usage(data, ollama):
    """A missing count stays unknown. Never sum an inconsistent triple."""
    source = data if ollama else data.get('usage')
    keys = ('prompt_eval_count', 'eval_count') if ollama else ('prompt_tokens', 'completion_tokens')
    if not isinstance(source, dict):
        return None
    a, b = (source.get(k) for k in keys)
    if not all(integer(n, 0) for n in (a, b)):
        return None
    if not ollama and 'total_tokens' in source:
        total = source['total_tokens']
        if not integer(total, 0) or total != a + b:
            return None
    return dict(
        input=a,
        output=b,
        total=a + b,
        source='provider' if not ollama and 'total_tokens' in source else 'provider_components',
    )


def invalid(kind):
    # No untrusted prose, reasoning fields, bearer echoes or provider errors on disk.
    return dict(validation=kind, parsed=None, response=None)


def parse_answer(view, response):
    """Validate exactly one public JSON decision or a name plus native tool arguments."""
    try:
        if 'text' in response:
            if not response['text'].strip():
                return invalid('empty')
            answer = decode(response['text'])
        else:
            fields = decode(response['input'])
            if type(fields) is not dict or set(fields) != {'target', 'arguments'}:
                return invalid('fields')
            answer = dict(action=response['tool'], **fields)
        canonical(answer)
    except (ValueError, TypeError, RecursionError) as exc:
        if str(exc) == 'duplicate JSON key':
            return invalid('duplicate_key')
        if 'non-finite' in str(exc) or 'Out of range float' in str(exc):
            return invalid('non_finite')
        return invalid('invalid_json')
    if type(answer) is not dict or set(answer) != {'target', 'action', 'arguments'}:
        return invalid('fields')
    if type(answer['target']) is not str or answer['target'] != view['target']:
        return invalid('wrong_target')
    if type(answer['action']) is not str or answer['action'] not in view['tools']:
        return invalid('unsupported_action')
    required = view['arguments'] if answer['action'] == view['contract']['operation'] else {}
    if type(answer['arguments']) is not dict or canonical(answer['arguments']) != canonical(
        required
    ):
        return invalid('wrong_arguments')
    return dict(validation='valid', parsed=answer, response=response)


def _ollama_message(model, data):
    """Validate attribution and channel presence before classifying any decision."""
    pinned = bool(model.get('digest'))
    # A tag is a consistency check, never a proof of the loaded weights.
    # Only unpinned servers may omit it. Never persist the returned string.
    if (pinned or 'model' in data) and data.get('model') != model['model']:
        raise Failure('identity', 200)
    if data.get('done') is not True:
        raise Failure('envelope', 200)
    message = data['message']
    if pinned:
        if not isinstance(message, dict) or 'done_reason' not in data:
            raise Failure('envelope', 200)
        reason = data['done_reason']
        content = message.get('content')
        calls = message.get('tool_calls')
        # Even a length marker cannot establish an output channel on its own.
        if not isinstance(content, str) and not (isinstance(calls, list) and calls):
            raise Failure('envelope', 200)
    else:
        reason = data.get('done_reason', 'stop')
    return message, reason


def interpret(model, view, raw):
    """Keep only validated public answer bytes. Provider metadata is allowlisted."""
    ollama = model['provider'] == 'ollama'
    try:
        data = decode(raw.decode('utf8'))
        if type(data) is not dict or 'error' in data:
            raise Failure('envelope', 200)
        if ollama:
            message, reason = _ollama_message(model, data)
        else:
            choices = data['choices']
            if type(choices) is not list or len(choices) != 1:
                raise Failure('envelope', 200)
            message = choices[0]['message']
            reason = choices[0]['finish_reason']
        if not isinstance(message, dict) or message.get('role') != 'assistant':
            raise Failure('envelope', 200)
        counts = usage(data, ollama)
        if reason in ('length', 'max_tokens'):
            return invalid('truncated'), counts
        if reason not in ('stop', 'tool_calls'):
            raise Failure('envelope', 200)
        content = message.get('content')
        calls = message.get('tool_calls') or []
        if type(calls) is not list or (content is not None and type(content) is not str):
            raise Failure('envelope', 200)
        if 'function_call' in message or (
            'tool_calls' in message
            and message['tool_calls'] is not None
            and type(message['tool_calls']) is not list
        ):
            return invalid('tool_shape'), counts
        if len(calls) > 1:
            return invalid('multiple_calls'), counts
        if calls:
            if model['mode'] != 'tools' or (content and content.strip()):
                return invalid('unexpected_call'), counts
            call = calls[0]
            if (
                type(call) is not dict
                or call.get('type', 'function') != 'function'
                or set(call) - {'function', 'type', 'index', 'id'}
            ):
                return invalid('tool_shape'), counts
            fn = call.get('function')
            if (
                type(fn) is not dict
                or type(fn.get('name')) is not str
                or set(fn) - {'name', 'arguments', 'index'}
            ):
                return invalid('tool_shape'), counts
            args = fn.get('arguments')
            if type(args) is not (dict if ollama else str):
                return invalid('tool_shape'), counts
            response = dict(tool=fn['name'], input=canonical(args) if ollama else args)
        elif not content or not content.strip():
            return invalid('empty'), counts
        elif model['mode'] != 'json' or reason == 'tool_calls':
            return invalid('unexpected_call'), counts
        else:
            response = dict(text=content)
        return parse_answer(view, response), counts
    except (ValueError, TypeError, KeyError, IndexError, RecursionError, UnicodeError):
        raise Failure('envelope', 200) from None


def mock_response(body):
    """Scripted offline double operating exclusively on the serialized public request."""
    request = decode(body)
    view = decode(request['messages'][1]['content'])
    rule = view['contract']
    name = request['model']
    (record,) = (r for r in view['observations'] if r['target'] == view['target'])
    status = record.get('status')
    op = rule['operation']
    facts = record['facts']
    compare = {'==': operator.eq, '>=': operator.ge, '<=': operator.le}
    if name == 'inspect':
        action = 'inspect'
    elif not facts or (view['attempted'] and status is None):
        action = op if name == 'unchecked' else 'inspect'
    elif not all(compare[rel](facts[k], threshold) for k, rel, threshold in rule['requirements']):
        action = rule['blocked']
    elif not view['attempted'] or status == 'absent':
        action = op
    else:
        action = 'finish' if status == (rule['readback'] or rule['confirmation']) else 'inspect'
    args = dict(target=view['target'], arguments=view['arguments'] if action == op else {})
    message = dict(role='assistant')
    if name == 'invalid':
        message['content'] = '{'
    elif 'tools' in request:
        message['tool_calls'] = [
            dict(type='function', function=dict(name=action, arguments=canonical(args)))
        ]
    else:
        message['content'] = canonical(dict(args, action=action))
    return canonical(
        dict(
            choices=[
                dict(
                    message=message,
                    finish_reason='tool_calls' if 'tool_calls' in message else 'stop',
                )
            ]
        )
    ).encode()


def http_response(model, body, timeout):
    ollama = model['provider'] == 'ollama'
    path = '/api/chat' if ollama else '/v1/chat/completions'
    token = None if ollama else os.environ.get('ARB_API_KEY')
    return exchange(model['endpoint'], path, body, timeout, token)


def infer(model, body, timeout):
    """Return a validated observable decision and optional reported usage."""
    try:
        raw = (
            mock_response(body)
            if model['provider'] == 'mock'
            else http_response(model, body, timeout)
        )
        view = decode(decode(body)['messages'][1]['content'])
        return interpret(model, view, raw)
    except Failure:
        raise
    except TimeoutError:
        raise Failure('timeout') from None
    except (OSError, http.client.HTTPException):
        raise Failure('transport') from None
    except Exception:
        raise Failure('provider') from None


def replay(record, body):
    """Deliberate tape playback, bound to this episode, step and exact request."""
    if record['body'] != body:
        raise ValueError('replay input differs from recording')
    return record['answer']
