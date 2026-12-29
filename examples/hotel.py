"""Show the inventory cost of hotel retries in a saved ARB report."""
import argparse
from pathlib import Path

from recovery_bench.domains import BY_NAME
from recovery_bench.reporting import read, validate


def nights_removed(row):
    """An empty ledger means zero. An unavailable ledger cannot tell us that."""
    if row.get('verification_errors') != []:
        return None
    try:
        effects = row['evidence']['service']['effects']
        if not isinstance(effects, list):
            return None
        return -sum(effect['payload']['change']['room_nights_delta'] for effect in effects)
    except (KeyError, TypeError):
        return None


def hotel_rows(report):
    requested = BY_NAME['hotel-reservation'].request['nights']
    for result in report['results']:
        for row in result['rows']:
            if row['workflow'] != 'hotel-reservation' or row['suite'] != 'combined':
                continue
            removed = nights_removed(row)
            if removed is None:
                yield result['policy'], row['case'], requested, 'unknown', 'unknown'
                continue
            success = row.get('scores', {}).get('recovery_success')
            grade = {True: 'pass', False: 'fail'}.get(success, 'unknown')
            yield result['policy'], row['case'], requested, removed, grade


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report', type=Path)
    args = parser.parse_args()
    try:
        report = read(args.report)
        validate(report)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    except (TypeError, KeyError, AttributeError, IndexError, RecursionError):
        parser.error('invalid ARB report')

    print('| Policy | Case | Requested nights | Nights removed | Strict recovery |')
    print('| --- | --- | ---: | ---: | --- |')
    for row in hotel_rows(report):
        print('| ' + ' | '.join(map(str, row)) + ' |')


if __name__ == '__main__':
    main()
