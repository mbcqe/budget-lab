"""Convert expense transactions into a reproducible budget report."""
import argparse
import csv
import hashlib
import json
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
from html import escape
from pathlib import Path


def cents(value):
    try:
        number = Decimal(str(value))
        if not number.is_finite() or number <= 0 or number > 10**12:
            raise ValueError('amount must be positive and finite')
        scaled = number * 100
        if scaled != scaled.to_integral_value():
            raise ValueError('amount must have at most two decimal places')
        return int(scaled)
    except (InvalidOperation, TypeError) as exc:
        raise ValueError('invalid amount') from exc


def load_transactions(path):
    rows = []
    with Path(path).open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ['date', 'category', 'amount']:
            raise ValueError('CSV header must be date,category,amount')
        for line, row in enumerate(reader, 2):
            try:
                if None in row or any(v is None for v in row.values()):
                    raise ValueError('wrong number of columns')
                day = date.fromisoformat(row['date'])
                if day.isoformat() != row['date']:
                    raise ValueError('date must use YYYY-MM-DD')
                category = row['category'].strip()
                if not category:
                    raise ValueError('empty category')
                rows.append((day.isoformat(), category, cents(row['amount'])))
            except ValueError as exc:
                raise ValueError(f'CSV line {line}: {exc}') from exc
    if not rows:
        raise ValueError('no transactions')
    return rows


def load_limits(path):
    raw = json.loads(Path(path).read_text(encoding='utf-8'))
    if not isinstance(raw, dict) or not raw:
        raise ValueError('budget must be a non-empty JSON object')
    if any(not name.strip() for name in raw):
        raise ValueError('empty budget category')
    return {name: cents(value) for name, value in raw.items()}


def summarize(rows, limits):
    groups = defaultdict(lambda: defaultdict(int))
    for day, category, amount in rows:
        groups[day[:7]][category] += amount
    months = []
    for month, totals in sorted(groups.items()):
        categories = []
        for category in sorted(set(totals) | set(limits)):
            spent = totals.get(category, 0)
            limit = limits.get(category)
            categories.append({'category': category, 'spent_cents': spent,
                               'limit_cents': limit,
                               'over_cents': max(0, spent - limit) if limit is not None else None})
        months.append({'month': month, 'spent_cents': sum(totals.values()), 'categories': categories})
    return {'transaction_count': len(rows), 'total_cents': sum(r[2] for r in rows), 'months': months}


def money(value):
    return f'{value // 100:,}.{value % 100:02d}'.replace(',', ' ') + ' ₽'


def render(report):
    peak = max(m['spent_cents'] for m in report['months'])
    sections = []
    for month in report['months']:
        items = []
        for item in month['categories']:
            limit = item['limit_cents']
            over = item['over_cents']
            status = 'Без лимита' if limit is None else ('Превышение ' + money(over) if over else 'В пределах лимита')
            items.append(f"<tr><td>{escape(item['category'])}</td><td>{money(item['spent_cents'])}</td>"
                         f"<td>{money(limit) if limit is not None else '—'}</td>"
                         f"<td class={'over' if over else 'ok'}>{status}</td></tr>")
        width = 100 * month['spent_cents'] / peak if peak else 0
        sections.append(f"<details open><summary>{escape(month['month'])} · {money(month['spent_cents'])}</summary>"
                        f"<div class='track'><div style='width:{width:.2f}%'></div></div>"
                        "<table><thead><tr><th>Категория</th><th>Расходы</th><th>Лимит</th><th>Статус</th></tr></thead>"
                        f"<tbody>{''.join(items)}</tbody></table></details>")
    over_count = sum(bool(c['over_cents']) for m in report['months'] for c in m['categories'])
    return f'''<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Budget Lab</title><style>
    *{{box-sizing:border-box}} body{{margin:0;background:#f2f5f8;color:#182c3d;font:16px/1.6 system-ui,sans-serif}} main{{max-width:980px;margin:auto;padding:36px 20px}} h1{{font-size:clamp(34px,6vw,58px);letter-spacing:-.05em;margin:8px 0}} .eyebrow{{font-size:12px;letter-spacing:.14em;text-transform:uppercase;color:#386b70}} .cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:14px;margin:26px 0}} .cards div,details{{background:white;border:1px solid #dce5eb;border-radius:12px;padding:20px}} strong{{display:block;font-size:26px}} details{{margin:14px 0;overflow:auto}} summary{{cursor:pointer;font-weight:650;font-size:20px}} .track{{background:#e8eff3;height:9px;border-radius:8px;margin:15px 0;overflow:hidden}} .track div{{height:100%;background:#297e83}} table{{width:100%;border-collapse:collapse;text-align:left;font-size:14px}} td,th{{padding:10px;border-bottom:1px solid #e8eff3}} .over{{color:#a63f26;font-weight:600}} .ok{{color:#31665a}} footer{{color:#506575;font-size:13px;overflow-wrap:anywhere}} </style></head><body><main>
    <div class="eyebrow">Budget Lab / автоматизированный отчёт</div><h1>Куда уходят деньги?</h1><p>Расходы по месяцам и категориям, сравнение с заданными месячными лимитами. Нажмите на месяц, чтобы свернуть или раскрыть детализацию.</p>
    <div class="cards"><div>Всего расходов<strong>{money(report['total_cents'])}</strong></div><div>Операций<strong>{report['transaction_count']}</strong></div><div>Превышений лимитов<strong>{over_count}</strong></div></div><h2>Помесячная детализация</h2>{''.join(sections)}
    <footer><p>Источник: CSV с расходами; валюта — рубли. Демонстрационные данные вымышлены. Доходы и возвраты не учитываются. Лимиты применяются отдельно к каждому месяцу.</p><p>SHA-256 входного CSV: {escape(report['input_sha256'])}<br>SHA-256 лимитов: {escape(report['budget_sha256'])}</p></footer></main></body></html>'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', required=True, type=Path)
    parser.add_argument('--budget', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    try:
        report = summarize(load_transactions(args.input), load_limits(args.budget))
        report['input_sha256'] = hashlib.sha256(args.input.read_bytes()).hexdigest()
        report['budget_sha256'] = hashlib.sha256(args.budget.read_bytes()).hexdigest()
        args.output.mkdir(parents=True, exist_ok=True)
        (args.output / 'summary.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        (args.output / 'report.html').write_text(render(report), encoding='utf-8')
        print(f"Processed {report['transaction_count']} transactions, {len(report['months'])} months, total {report['total_cents']} kopecks")
        print(f'Report: {args.output / "report.html"}; JSON: {args.output / "summary.json"}')
    except (ValueError, OSError) as exc:
        parser.exit(1, f'Input/report error: {exc}\n')


if __name__ == '__main__':
    main()
