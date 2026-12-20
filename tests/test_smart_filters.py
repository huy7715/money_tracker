# -*- coding: utf-8 -*-
"""Functional checks for the smart filter + spending insights features.

Runs against a throw-away SQLite database, so the real money_tracker.db is
never touched. Usage:
    py tests/test_smart_filters.py
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(os.path.dirname(HERE))  # folder containing the money_tracker package
sys.path.insert(0, BASE)

from money_tracker.backend.manager import FinanceManager

test_dir = tempfile.TemporaryDirectory()
tmp_db = os.path.join(test_dir.name, 'test.db')
os.environ['MONEY_TRACKER_DB_PATH'] = tmp_db
os.environ['APP_PASSWORD'] = ''

manager = FinanceManager(db_path=tmp_db)

samples = [
    ('2026-05-03 10:00:00', 20000000, 'Salary', 'income', 'Lương tháng 5'),
    ('2026-05-05 12:00:00', 1500000, 'Food', 'expense', 'Ăn uống tháng 5'),
    ('2026-05-18 09:00:00', 3000000, 'Rent', 'expense', 'Tiền nhà tháng 5'),
    ('2026-06-02 08:30:00', 21000000, 'Salary', 'income', 'Lương tháng 6'),
    ('2026-06-07 19:00:00', 800000, 'Food', 'expense', 'Ăn ngoài'),
    ('2026-06-20 14:00:00', 12000000, 'Travel', 'expense', 'Du lịch Đà Nẵng'),
    ('2026-06-25 10:00:00', 50000000, 'Transfer', 'expense', 'Transfer Out: Savings Book'),
    ('2026-06-25 10:00:00', 50000000, 'Transfer', 'income', 'Transfer In: Savings Book'),
    ('2026-07-04 11:00:00', 500000, 'Food', 'expense', 'Cà phê & ăn sáng'),
    ('2026-07-09 16:00:00', 2200000, 'Shopping', 'expense', 'Mua quần áo'),
    ('2026-08-01 07:45:00', 900000, 'Transport', 'expense', 'Grab đi làm'),
    ('2026-08-15 20:00:00', 400000, 'Entertainment', 'expense', 'Xem phim'),
]
for date, amount, category, tx_type, description in samples:
    manager.add_transaction(amount, category, tx_type, description, date=date)

# The schema seeds default assets with auto-contributions; switch them off so the
# numbers below stay deterministic (a fresh DB would add a monthly deposit row)
import sqlite3

_conn = sqlite3.connect(tmp_db)
_conn.execute('UPDATE assets SET auto_contribution = 0')
_conn.commit()
_conn.close()

failures = []


def check(label, condition, extra=''):
    print(('PASS  ' if condition else 'FAIL  ') + label + ((' | ' + str(extra)) if extra else ''))
    if not condition:
        failures.append(label)


# ---------------- storage / manager level ----------------
res = manager.filter_transactions(start_date='2026-06-01', end_date='2026-06-30')
check('filter June returns 5 rows', len(res['transactions']) == 5, len(res['transactions']))
check('June expense total (incl. transfer)', res['summary']['expense'] == 62800000, res['summary']['expense'])
check('June income total', res['summary']['income'] == 71000000, res['summary']['income'])
check('June top category = Transfer',
      res['summary']['top_category']['category'] == 'Transfer', res['summary']['top_category'])
check('June biggest expense = 50tr transfer',
      res['summary']['biggest_expense']['amount'] == 50000000, res['summary']['biggest_expense'])
check('June avg expense', res['summary']['avg_expense'] == 62800000 / 3, res['summary']['avg_expense'])

res = manager.filter_transactions(keyword='cà phê', tx_type='expense')
check('keyword search hits 1 row',
      len(res['transactions']) == 1 and 'cà phê' in res['transactions'][0]['description'].lower(),
      res['transactions'])

res = manager.filter_transactions(min_amount=2000000, max_amount=5000000, months=['2026-05', '2026-06'])
check('amount range + month list', len(res['transactions']) == 1,
      [t['description'] for t in res['transactions']])

res = manager.filter_transactions(category='Food')
check('category filter = 3 rows', len(res['transactions']) == 3, len(res['transactions']))

res = manager.filter_transactions(category='Transfer')
check('transfer filter = 2 rows', len(res['transactions']) == 2, len(res['transactions']))

res = manager.filter_transactions(sort='amount_desc', limit=3)
check('sort by amount desc', [t['amount'] for t in res['transactions']] == [50000000, 50000000, 21000000],
      [t['amount'] for t in res['transactions']])

res = manager.filter_transactions(start_date='1999-01-01', end_date='1999-12-31')
check('empty result handled', res['transactions'] == [] and res['summary']['tx_count'] == 0)

ins = manager.get_spending_insights(24)
check('insights considered 4 months', ins['months_considered'] == 4, ins['months_considered'])
check('heaviest month is 2026-06', ins['top_month']['month'] == '2026-06', ins['top_month'])
check('transfers excluded from insights', ins['top_month']['expense'] == 12800000, ins['top_month']['expense'])
check('heaviest month top category', ins['top_month']['top_category'] == 'Travel', ins['top_month'])
check('heaviest month above average', ins['top_month']['percent_of_avg'] > 100, ins['top_month']['percent_of_avg'])
check('by_expense sorted desc', [r['expense'] for r in ins['by_expense']] ==
      sorted([r['expense'] for r in ins['by_expense']], reverse=True), [r['expense'] for r in ins['by_expense']])
check('cheapest month is 2026-08', ins['lowest_month']['month'] == '2026-08', ins['lowest_month'])
check('ranking newest first', [r['month'] for r in ins['ranking']] == ['2026-08', '2026-07', '2026-06', '2026-05'],
      [r['month'] for r in ins['ranking']])

# ---------------- HTTP level ----------------
import money_tracker.web.app as webapp

webapp.manager = manager          # point the app at the temp database
client = webapp.app.test_client()

r = client.get('/api/data?month=2026-06')
payload = r.get_json()
check('/api/data 200', r.status_code == 200, r.status_code)
check('/api/data exposes months',
      sorted(payload['available_months']) == ['2026-05', '2026-06', '2026-07', '2026-08'],
      payload.get('available_months'))
check('/api/data month echo', payload['month'] == '2026-06', payload.get('month'))

r = client.get('/api/transactions/filter?from=2026-06&to=2026-06&type=expense&sort=amount_desc')
data = r.get_json()
check('/api/transactions/filter ok', r.status_code == 200 and data['success'], r.status_code)
check('filter endpoint first row is the biggest expense', data['transactions'][0]['amount'] == 50000000)
check('filter summary count', data['summary']['tx_count'] == 3, data['summary']['tx_count'])

r = client.get('/api/transactions/filter?q=c%C3%A0%20ph%C3%AA&min=100000')
check('filter keyword + min amount', r.get_json()['summary']['tx_count'] == 1)

r = client.get('/api/transactions/filter?month=2026-05&month=2026-06')
check('multi-month filter', r.get_json()['summary']['tx_count'] == 8, r.get_json()['summary']['tx_count'])

r = client.get('/api/transactions/filter')
check('filter with no params = all rows', r.get_json()['summary']['tx_count'] == 12,
      r.get_json()['summary']['tx_count'])

r = client.get('/api/spending-insights?months=12')
d = r.get_json()
check('/api/spending-insights ok',
      r.status_code == 200 and d['success'] and d['top_month']['month'] == '2026-06', d.get('top_month'))

r = client.get('/api/available-months')
check('/api/available-months still works', r.status_code == 200 and len(r.get_json()) == 4, r.get_json())

r = client.get('/')
check('index page renders', r.status_code == 200, r.status_code)
check('index has ranking section', '🏆 Tháng chi nhiều nhất'.encode('utf-8') in r.data)
check('index has filter panel', b'id="filter-chips"' in r.data and b'id="filter-summary"' in r.data)
check('index no longer has AI box', b'ai-input' not in r.data and b'ai-btn' not in r.data)
check('index no longer has bulk modal', b'bulk-modal' not in r.data)

r = client.post('/add', json={'amount': 250000, 'category': 'Food', 'type': 'expense',
                              'description': 'Trà sữa', 'date': '2026-08-20 15:00:00'})
check('POST /add works', r.status_code in (200, 201), r.status_code)
r = client.get('/api/transactions/filter?q=tr%C3%A0%20s%E1%BB%AFa')
check('new row is filterable', r.get_json()['summary']['tx_count'] == 1)

r = client.get('/export')
check('/export (no filters) = full history',
      r.status_code == 200 and 'transactions_all.csv' in r.headers.get('Content-Disposition', ''),
      r.headers.get('Content-Disposition'))
check('/export full history has every row (13 data rows + header)',
      len(r.data.decode('utf-8-sig').splitlines()) == 14,
      len(r.data.decode('utf-8-sig').splitlines()))
check('/export keeps the UTF-8 BOM for Excel', r.data.startswith(b'\xef\xbb\xbf'))

r = client.get('/export?month=2026-06')
check('/export single month name', 'transactions_2026-06.csv' in r.headers.get('Content-Disposition', ''),
      r.headers.get('Content-Disposition'))
check('/export single month rows', b'Travel' in r.data and len(r.data.decode('utf-8-sig').splitlines()) == 6,
      len(r.data.decode('utf-8-sig').splitlines()))

r = client.get('/export?from=2026-05&to=2026-06')
check('/export range name', 'transactions_2026-05_to_2026-06.csv' in r.headers.get('Content-Disposition', ''),
      r.headers.get('Content-Disposition'))
check('/export range rows', len(r.data.decode('utf-8-sig').splitlines()) == 9,
      len(r.data.decode('utf-8-sig').splitlines()))

r = client.get('/export?type=expense&q=c%C3%A0%20ph%C3%AA')
check('/export respects keyword + type filter',
      len(r.data.decode('utf-8-sig').splitlines()) == 2, len(r.data.decode('utf-8-sig').splitlines()))

r = client.get('/export?from=1999-01&to=1999-12')
check('/export empty range still returns a valid CSV',
      r.status_code == 200 and len(r.data.decode('utf-8-sig').splitlines()) == 1,
      r.data[:40])

for path in ['/api/magic-assistant', '/api/ai-parse', '/api/switch-model', '/api/ai/chat']:
    resp = client.post(path)
    check('removed endpoint ' + path, resp.status_code == 404, resp.status_code)
for path in ['/api/ai-info', '/api/ai/status']:
    resp = client.get(path)
    check('removed endpoint ' + path, resp.status_code == 404, resp.status_code)

print()
if failures:
    print('FAILED:', failures)
    sys.exit(1)

test_dir.cleanup()
print('ALL TESTS PASSED')
