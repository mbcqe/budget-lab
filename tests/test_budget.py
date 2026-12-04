import tempfile
import unittest
from pathlib import Path

from budget import cents, load_transactions, money, render, summarize


class BudgetTests(unittest.TestCase):
    def test_exact_money(self):
        self.assertEqual(cents('0.01') + cents('0.29'), 30)
        self.assertEqual(money(105), '1.05 ₽')

    def test_invalid_amounts(self):
        for value in ('0', '-1', 'NaN', 'Infinity', '1.001', 'bad'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                cents(value)

    def test_monthly_limits_and_unknown_category(self):
        rows = [('2026-01-01', 'Food', 700), ('2026-01-02', 'Food', 500),
                ('2026-02-01', 'Food', 200), ('2026-02-02', 'Other', 300)]
        report = summarize(rows, {'Food': 1000, 'Travel': 500})
        self.assertEqual(report['total_cents'], 1700)
        jan, feb = report['months']
        self.assertEqual(jan['spent_cents'], 1200)
        self.assertEqual(jan['categories'][0]['over_cents'], 200)
        self.assertEqual(feb['categories'][0]['over_cents'], 0)
        self.assertIsNone(feb['categories'][1]['limit_cents'])
        self.assertEqual(feb['categories'][2]['spent_cents'], 0)

    def test_invalid_csv(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'data.csv'
            for body in ('', '2026-02-30,Food,2\n', '2026-02-01,,2\n', '2026-02-01,Food,-2\n', '2026-02-01,Food\n'):
                path.write_text('date,category,amount\n' + body, encoding='utf-8')
                with self.subTest(body=body), self.assertRaises(ValueError):
                    load_transactions(path)

    def test_html_escapes_categories(self):
        report = summarize([('2026-01-01', '<script>', 100)], {})
        report.update(input_sha256='a', budget_sha256='b')
        page = render(report)
        self.assertIn('&lt;script&gt;', page)
        self.assertNotIn('<script>', page)


if __name__ == '__main__':
    unittest.main()
