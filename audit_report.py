"""Independent end-to-end reconciliation of the generated report against its input."""
import argparse
import csv
import hashlib
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path


def require(condition, message):
    if not condition:
        raise SystemExit('AUDIT FAILED: ' + message)
    print('AUDIT OK: ' + message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--budget', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    with args.input.open(encoding='utf-8-sig', newline='') as stream:
        source = list(csv.DictReader(stream))
    limits = {k: int(Decimal(str(v)) * 100) for k, v in json.loads(args.budget.read_text(encoding='utf-8')).items()}
    expected = Counter()
    for row in source:
        expected[row['date'][:7], row['category'].strip()] += int(Decimal(row['amount']) * 100)
    report = json.loads((args.output / 'summary.json').read_text(encoding='utf-8'))
    require(report['transaction_count'] == len(source), 'transaction count matches CSV')
    require(report['total_cents'] == sum(expected.values()), 'grand total matches independent calculation')
    require(report['input_sha256'] == hashlib.sha256(args.input.read_bytes()).hexdigest(), 'CSV SHA-256 matches')
    require(report['budget_sha256'] == hashlib.sha256(args.budget.read_bytes()).hexdigest(), 'budget SHA-256 matches')
    months = {m for m, _ in expected}
    require(len(report['months']) == len(months) and {m['month'] for m in report['months']} == months, 'all months present exactly once')
    for month in report['months']:
        key = month['month']
        categories = {c for m, c in expected if m == key} | limits.keys()
        actual = month['categories']
        require(len(actual) == len(categories) and {x['category'] for x in actual} == categories, f'{key}: categories complete')
        require(month['spent_cents'] == sum(v for (m, _), v in expected.items() if m == key), f'{key}: monthly total matches')
        for item in actual:
            c = item['category']
            spent = expected[key, c]
            limit = limits.get(c)
            require(item['spent_cents'] == spent and item['limit_cents'] == limit and item['over_cents'] == (None if limit is None else max(0, spent - limit)), f'{key}/{c}: spending and budget status match')
    html = (args.output / 'report.html').read_text(encoding='utf-8')
    require(report['input_sha256'] in html and all(m in html for m in months), 'HTML contains source fingerprint and all months')


if __name__ == '__main__':
    main()
