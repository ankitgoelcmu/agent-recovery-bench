"""Render a local SVG badge from the same plan and evidence as arb gate."""
from html import escape
from pathlib import Path
import re
import sys

from . import gate


# Width, background and a distinct mark that remains legible in monochrome.
_STYLES = {
    'pass': (116, '#126641', 'M54 12l4 4 8-9'),
    'fail': (108, '#a3262e', 'M55 7l10 10M65 7L55 17'),
    'inconclusive': (166, '#805300', 'M56 9a4 4 0 1 1 6 3q-2 1-2 2M60 18v.1'),
    'invalid': (128, '#525668', 'M60 6v8M60 18v.1'),
}


def _text(value):
    if re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]', value):
        raise ValueError('badge metadata contains invalid XML characters')
    return escape(value)


def render_badge(verdict: str, *, verified: bool = False, revision: str = '',
                 evidence: str = '') -> str:
    """Render an already checked verdict. Only a trusted reader can attest verification."""
    if verified is not True or type(verdict) is not str or verdict not in _STYLES:
        verdict = 'invalid'
    width, color, mark = _STYLES[verdict]
    label = f'ARB {verdict}'
    description = f'Agent Recovery Bench verdict {verdict}.'
    if revision:
        description += f' Reviewed revision {_text(revision)}.'
    if evidence:
        description += f' Evidence {_text(evidence)}'
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="24" '
        f'viewBox="0 0 {width} 24" role="img" aria-label="{label}">\n'
        f'  <title>{label}</title>\n'
        f'  <desc>{description}</desc>\n'
        f'  <rect width="{width}" height="24" rx="4" fill="{color}"/>\n'
        '  <path fill="#263445" d="M4 0H46V24H4Q0 24 0 20V4Q0 0 4 0Z"/>\n'
        f'  <path d="{mark}" fill="none" stroke="white" stroke-width="2" '
        'stroke-linecap="round" stroke-linejoin="round"/>\n'
        '  <g fill="white" font-family="Verdana,sans-serif" font-size="12" '
        'font-weight="bold" text-anchor="middle">\n'
        '    <text x="23" y="16">ARB</text>\n'
        f'    <text x="{(width + 70) // 2}" y="16">{verdict}</text>\n'
        '  </g>\n'
        '</svg>\n'
    )


def configure(parser):
    gate.configure(parser)
    parser.add_argument('--revision', default='', help='reviewed revision, shown in the SVG description')
    parser.add_argument('--evidence', default='', help='evidence reference as plain text, never fetched')
    parser.add_argument('--out', type=Path, help='new SVG file (default: standard output)')


def execute(args, parser):
    code, result = gate.evaluate(args.plan, args.report)
    verdict = result.get('verdict') if isinstance(result, dict) else None
    # Gate contract v1 has no inconclusive exit status. Reject mismatched pairs.
    verified = type(code) is int and (code, verdict) in ((0, 'pass'), (1, 'fail'))
    svg = render_badge(verdict, verified=verified, revision=args.revision, evidence=args.evidence)
    data = svg.encode('utf-8')
    if args.out:
        with args.out.open('xb') as output:
            output.write(data)
    else:
        sys.stdout.buffer.write(data)
    return code if verified else 2
