"""Compare two sets of compatibility outputs, retaining all substantive fields."""
import json
from pathlib import Path
import sys


def read(folder, stem):
    return json.loads((folder / (stem + '.json')).read_text(encoding='utf8'))


def normalized(report):
    for r in report['rows']:
        if r['verification_errors'] or r['initial_invocations'] != 1 or r['pause_replays'] != 1:
            raise ValueError(r['case'])
        saved, loaded = [e for e in r['events'] if e['kind'] == 'checkpoint']
        if saved['checkpoint'] != loaded['checkpoint'] or saved['pid'] == loaded['pid']:
            raise ValueError('restart evidence')
        for event in r['events']:
            expected = saved if event['phase'] == 'start' else loaded
            if event['pid'] != expected['pid'] or event.get('thread',r['thread']) != r['thread']:
                raise ValueError('event identity')
        for call in r['invocations']:
            expected = saved if call['phase'] == 'initial' else loaded
            if call['pid'] != expected['pid'] or call['operation'] != r['thread']:
                raise ValueError('service identity')
            del call['pid'], call['operation']
        for event in r['events']:
            for key in ('pid','checkpoint','thread'):
                event.pop(key, None)
        del r['thread']
    return report


def main(paths):
    before, after = map(Path, paths)
    threads = set()
    for folder in (before, after):
        exits = (folder/'exits.log').read_text().splitlines()
        if sorted(exits) != sorted(f'{engine} {policy} {code}' for engine in ('bench','arb')
                                    for policy,code in [('example',0),('shortcut',1),('custom',0)]):
            raise ValueError('strict exit mismatch')
    for policy in ('example','shortcut','custom'):
        sim = f'bench-{policy}'
        if (before/(sim+'.json')).read_bytes() != (after/(sim+'.json')).read_bytes():
            raise ValueError(sim)
        baseline = read(before, sim)
        if len({r['case'] for r in baseline['rows']}) != 30:
            raise ValueError('simulator denominator')
        combined = {r['case']:r for r in baseline['rows'] if r['suite']=='combined'}
        reports = [read(folder, f'arb-{policy}') for folder in (before,after)]
        for report in reports:
            if len(report['rows']) != 16:
                raise ValueError('restart denominator')
            for row in report['rows']:
                if row['thread'] in threads:
                    raise ValueError('thread reused')
                threads.add(row['thread'])
                if any(row[k] != v for k,v in combined[row['case']].items()):
                    raise ValueError('compatibility trace mismatch')
        if normalized(reports[0]) != normalized(reports[1]):
            raise ValueError('restart report mismatch')
        print(policy, '30 identical simulator rows and 16 identical restart rows by role')
    print(len(threads), 'distinct threads. Strict exits match.')


if __name__ == '__main__':
    main(sys.argv[1:])
