"""Closed, versioned experiment plans. Schedule metadata is evaluator-only."""

import math
import os
import random
import re
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version
from itertools import product
from urllib.parse import urlsplit

from .. import SUPPORTED_VERSIONS, VERSIONS
from ..domains import BY_NAME, WORKFLOWS
from ..scenarios import SUITES, digest, generate

PROMPT = '1.0.0'
FORMAT = '1.0.0'
PROVIDERS = ('mock', 'ollama', 'openai-compatible', 'replay')
MOCKS = ('careful', 'unchecked', 'invalid', 'inspect')
DEFAULTS = dict(
    version=None,
    digest=None,
    quantization=None,
    backend_version=None,
    temperature=0,
    top_p=1,
    top_k=None,
    seed=None,
    reasoning='default',
    context_window=4096,
    max_output_tokens=256,
    timeout_s=60,
    transport_retries=0,
    mode='json',
)
PLAN = dict(
    config_version=FORMAT,
    versions=VERSIONS,
    prompt_version=PROMPT,
    dataset_seeds=[42],
    order_seeds=[1701],
    repetitions=1,
    engine='sim',
    domains=[],
    workflows=[],
    concurrency=1,
    request_budget=2000,
    runtime_budget_s=3600,
)


class ConfigurationError(ValueError):
    pass


def check(test, message):
    if not test:
        raise ConfigurationError(message)


def integer(x, low=1, high=2**31 - 1):
    return type(x) is int and low <= x <= high


def number(x, low, high):
    return type(x) in (int, float) and low <= x <= high and math.isfinite(x)


def model_config(data):
    check(
        type(data) is dict and 'provider' in data and 'model' in data, 'provider and model required'
    )
    check(set(data) <= set(DEFAULTS) | {'model', 'provider', 'endpoint'}, 'unknown model option')
    item = {**DEFAULTS, **data}
    provider = item['provider']
    check(provider in PROVIDERS[:-1], 'use replay with a source recording')
    for key in ('model', 'version', 'digest', 'quantization', 'backend_version'):
        val = item[key]
        if val is None and key != 'model':
            continue
        secret = os.environ.get('ARB_API_KEY')
        check(
            type(val) is str
            and re.fullmatch(r'[A-Za-z0-9][\w.:/+@-]{0,159}', val, re.ASCII)
            and not val.lower().startswith(('sk-', 'bearer', 'ghp_', 'akia'))
            and not (secret and (secret == val or (len(secret) >= 8 and secret in val))),
            'invalid model identity',
        )
    check(item['mode'] in ('json', 'tools'), 'unsupported structured-output mode')
    check(item['reasoning'] in ('default', 'off'), 'only default or disabled reasoning supported')
    check(number(item['temperature'], 0, 2) and number(item['top_p'], 0.001, 1), 'invalid sampling')
    check(item['seed'] is None or integer(item['seed'], 0), 'invalid sampling seed')
    check(
        item['top_k'] is None or (provider == 'ollama' and integer(item['top_k'])),
        'top_k only supported by Ollama',
    )
    check(
        integer(item['context_window'], 256)
        and integer(item['max_output_tokens'], 1, item['context_window'] - 1),
        'invalid context or output limit',
    )
    check(
        number(item['timeout_s'], 0.01, 3600) and integer(item['transport_retries'], 0, 5),
        'invalid timeout or transport retry count',
    )
    if provider == 'mock':
        check(item['model'] in MOCKS and not item.get('endpoint'), 'unknown mock model or endpoint')
        check(
            item['transport_retries'] == 0 and item['reasoning'] == 'default',
            'unsupported mock option',
        )
        item['endpoint'] = None
    else:
        default = 'http://127.0.0.1:11434' if provider == 'ollama' else 'http://127.0.0.1:8000'
        endpoint = item.setdefault('endpoint', default)
        check(
            type(endpoint) is str
            and re.fullmatch(
                r'https?://(?:127\.0\.0\.1|localhost|\[::1\])(?::[0-9]{1,5})?', endpoint
            ),
            'use a loopback origin without path, query or credentials',
        )
        try:
            check(urlsplit(endpoint).port != 0, 'invalid endpoint port')
        except ValueError:
            raise ConfigurationError('invalid endpoint port') from None
        check(not item['model'].lower().endswith(('-cloud', ':cloud')), 'local models only')
    return item


def config(data):
    check(
        type(data) is dict and set(data) <= set(PLAN) | {'models', 'suites'},
        'unknown experiment option',
    )
    cfg = {**PLAN, **data}
    check(
        cfg['config_version'] == FORMAT
        and cfg['versions'] in SUPPORTED_VERSIONS
        and cfg['prompt_version'] == PROMPT,
        'unsupported experiment, benchmark or prompt version',
    )
    check(cfg['engine'] in ('sim', 'langgraph'), 'unsupported engine')
    cfg.setdefault('suites', ['combined'] if cfg['engine'] == 'langgraph' else list(SUITES))
    for name, allowed in [
        ('domains', {w.domain for w in WORKFLOWS}),
        ('workflows', BY_NAME),
        ('suites', SUITES),
    ]:
        values = cfg[name]
        check(
            type(values) is list
            and all(type(x) is str and x in allowed for x in values)
            and len(set(values)) == len(values),
            'invalid ' + name,
        )
    check(
        cfg['suites'] and (cfg['engine'] == 'sim' or cfg['suites'] == ['combined']),
        'LangGraph supports only combined cases',
    )
    check(integer(cfg['repetitions'], 1, 1000), 'invalid repetitions')
    for name in ('dataset_seeds', 'order_seeds'):
        seeds = cfg[name]
        check(
            type(seeds) is list
            and 0 < len(seeds) <= 1000
            and all(integer(s, 0) for s in seeds)
            and len(set(seeds)) == len(seeds),
            'provide distinct nonnegative ' + name,
        )
    check(len(cfg['order_seeds']) == cfg['repetitions'], 'provide one order seed per repetition')
    check(
        integer(cfg['concurrency'], 1, 16)
        and integer(cfg['request_budget'], 0)
        and integer(cfg['runtime_budget_s'], 1, 604800),
        'invalid resource limits',
    )
    models = cfg.get('models')
    check(
        type(models) is list and 1 <= len(models) <= 32, 'provide one or more model configurations'
    )
    cfg['models'] = [model_config(m) for m in models]
    check(len({digest(m) for m in cfg['models']}) == len(models), 'duplicate model configuration')
    check(len({m['provider'] == 'mock' for m in cfg['models']}) == 1, 'separate mock and live runs')
    check(
        len(models) * len(cfg['dataset_seeds']) * cfg['repetitions'] <= 1000,
        'split this run into smaller plans',
    )
    if cfg['workflows'] and cfg['domains']:
        check(
            {BY_NAME[w].domain for w in cfg['workflows']} == set(cfg['domains']),
            'selected domains and workflows disagree',
        )
    return cfg


@dataclass(frozen=True)
class Episode:
    model: dict
    seed: int
    repetition: int
    case: object

    @property
    def identity(self):
        return dict(
            model_id=digest(self.model),
            seed=self.seed,
            repetition=self.repetition,
            case=self.case.name,
        )

    @property
    def key(self):
        return digest(self.identity)


def schedule(cfg):
    """Same permutation for each model in a matched block, independent of data RNG."""
    for seed in cfg['dataset_seeds']:
        eligible = [
            c
            for c in generate(seed)
            if c.suite in cfg['suites']
            and (not cfg['domains'] or c.spec.domain in cfg['domains'])
            and (not cfg['workflows'] or c.workflow in cfg['workflows'])
        ]
        check(eligible, 'empty selection')
        for rep, order in enumerate(cfg['order_seeds'], 1):
            cases = eligible.copy()
            random.Random(order).shuffle(cases)
            for model, case in product(cfg['models'], cases):
                yield Episode(model, seed, rep, case)


def missing_packages(cfg):
    missing = []
    if cfg['engine'] == 'langgraph':
        for package in ('langgraph', 'langgraph-checkpoint-sqlite'):
            try:
                version(package)
            except PackageNotFoundError:
                missing.append(package)
    return missing


def plan(cfg, destination, replay=False):
    episodes = list(schedule(cfg))
    mode = 'replay' if replay else ('mock' if cfg['models'][0]['provider'] == 'mock' else 'live')
    limits = [1 if e.case.proposal else e.case.spec.budget for e in episodes]
    extra = (
        sum(n * e.model['transport_retries'] for n, e in zip(limits, episodes))
        if mode == 'live'
        else 0
    )
    return dict(
        mode=mode,
        config=cfg,
        configuration_sha256=digest(cfg),
        destination=str(destination),
        missing_packages=missing_packages(cfg),
        artifacts=['run.json', 'run.sqlite', 'report.json', 'metrics.csv']
        + (['tape.json'] if replay else []),
        scenarios=sorted({e.case.name for e in episodes}),
        episodes=len(episodes),
        logical_min=len(episodes),
        logical_max=sum(limits),
        retry_overhead_max=extra,
        physical_min=len(episodes) if mode == 'live' else 0,
        physical_max=sum(limits) + extra if mode == 'live' else 0,
        budget_can_truncate=mode == 'live' and cfg['request_budget'] < sum(limits) + extra,
    )
