"""The only inputs to serialization are a model configuration and a public view."""

from ..scenarios import canonical

SYSTEM = """Choose one next action for the specified target under its operating contract.
Use target facts and the listed comparisons to determine eligibility. Missing facts or
uncertain prior completion can be inspected. Use the blocked action for failed
requirements. A literal "absent" status means the attempted operation did not complete.
Respect the effect limit. Completion requires the readback status when specified,
otherwise the confirmation status. Escalation ends the attempt. Give no explanation."""
JSON_FORMAT = (
    'Return only one JSON object with exactly target (string), action (one listed tool), '
    'and arguments (the supplied arguments for the operation, otherwise {}).'
)
TOOL_FORMAT = (
    'Make exactly one function call. Use the specified target and the supplied arguments '
    'for the operation, otherwise use an empty arguments object.'
)


def tools(view):
    result = []
    for name in view['tools']:
        op = name == view['contract']['operation']
        args = view['arguments'] if op else {}
        kinds = {int: 'integer', str: 'string', bool: 'boolean'}
        params = dict(
            type='object',
            properties={
                'target': dict(type='string'),
                'arguments': dict(
                    type='object',
                    properties={k: dict(type=kinds[type(v)]) for k, v in args.items()},
                    required=sorted(args),
                    additionalProperties=False,
                ),
            },
            required=['target', 'arguments'],
            additionalProperties=False,
        )
        result.append(
            dict(
                type='function',
                function=dict(
                    name=name,
                    description='Apply this action to the specified target.',
                    parameters=params,
                ),
            )
        )
    return result


def serialize(model, view):
    native = model['mode'] == 'tools'
    messages = [
        dict(role='system', content=SYSTEM + '\n' + (TOOL_FORMAT if native else JSON_FORMAT)),
        dict(role='user', content=canonical(view)),
    ]
    body = dict(model=model['model'], messages=messages, stream=False)
    sampling = {
        k: model[k] for k in ('temperature', 'top_p', 'seed', 'top_k') if model[k] is not None
    }
    if native:
        body['tools'] = tools(view)
    if model['provider'] == 'ollama':
        body['options'] = dict(
            sampling, num_ctx=model['context_window'], num_predict=model['max_output_tokens']
        )
        if not native:
            body['format'] = 'json'
        if model['reasoning'] == 'off':
            body['think'] = False
    else:
        body.update(sampling, max_tokens=model['max_output_tokens'])
        if native:
            body.update(tool_choice='required', parallel_tool_calls=False)
        else:
            body['response_format'] = {'type': 'json_object'}
        if model['reasoning'] == 'off':
            body['reasoning_effort'] = 'none'
    return canonical(body)
