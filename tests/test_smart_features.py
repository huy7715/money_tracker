# -*- coding: utf-8 -*-
"""Functional checks for the category-suggestion engine (learned from history).

Runs against a throw-away SQLite database, so the real money_tracker.db is never
touched. Usage:
    py tests/test_smart_features.py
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

# A small history the suggester can learn from
samples = [
    ('2026-06-01 08:00:00', 35000, 'Food', 'expense', 'ăn sáng'),
    ('2026-06-02 08:00:00', 40000, 'Food', 'expense', 'ăn sáng'),
    ('2026-06-03 12:30:00', 55000, 'Food', 'expense', 'ăn trưa'),
    ('2026-06-05 19:00:00', 90000, 'Food', 'expense', 'ăn tối'),
    ('2026-06-06 07:45:00', 30000, 'Transport', 'expense', 'grab đi làm'),
    ('2026-06-07 07:50:00', 32000, 'Transport', 'expense', 'grab đi làm'),
    ('2026-06-09 20:00:00', 120000, 'Entertainment', 'expense', 'xem phim'),
    ('2026-06-10 09:00:00', 80000, 'Health', 'expense', 'mua thuốc'),
    ('2026-06-11 10:00:00', 20000000, 'Salary', 'income', 'lương tháng 6'),
    ('2026-06-25 10:00:00', 5000000, 'Transfer', 'expense', 'Transfer Out: Savings'),
]
for date, amount, category, tx_type, description in samples:
    manager.add_transaction(amount, category, tx_type, description, date=date)

failures = []


def check(label, condition, extra=''):
    print(('PASS  ' if condition else 'FAIL  ') + label + ((' | ' + str(extra)) if extra else ''))
    if not condition:
        failures.append(label)


# ---------------- storage / manager level ----------------
r = manager.suggest_category('ăn sáng')
check('exact description -> Food', r['category'] == 'Food' and r['confident'], r)

r = manager.suggest_category('grab đi làm')
check('frequently used note -> Transport', r['category'] == 'Transport', r)

r = manager.suggest_category('grab đi làm sớm')
check('fuzzy match keeps Transport', r['category'] == 'Transport', r)

r = manager.suggest_category('ăn trưa')
check('"ăn trưa" maps to Food', r['category'] == 'Food', r)

r = manager.suggest_category('mua thuốc')
check('medicine -> Health', r['category'] == 'Health', r)

r = manager.suggest_category('lương tháng 6', tx_type='income')
check('income note -> Salary', r['category'] == 'Salary', r)

r = manager.suggest_category('')
check('empty description -> no suggestion', r['category'] is None and not r['confident'], r)

r = manager.suggest_category('zzz khong ton tai qqq')
check('unknown description -> not confident', r['category'] is None or not r['confident'], r)

r = manager.suggest_category('Transfer Out: Savings')
check('Transfer category is never suggested', r['category'] != 'Transfer', r)

# ---------------- HTTP level ----------------
import money_tracker.web.app as webapp

webapp.manager = manager          # point the app at the temp database
client = webapp.app.test_client()

r = client.get('/api/suggest-category?q=%C4%83n%20s%C3%A1ng')
data = r.get_json()
check('/api/suggest-category ok',
      r.status_code == 200 and data['success'] and data['category'] == 'Food', data)

r = client.get('/api/suggest-category?q=')
check('/api/suggest-category empty query',
      r.status_code == 200 and r.get_json()['category'] is None, r.get_json())

r = client.get('/')
check('index page renders', r.status_code == 200, r.status_code)
check('index has amount preview element', b'id="amount-preview"' in r.data)
check('index has category suggestion element', b'id="category-suggestion"' in r.data)

# ---------------- multi-suggestion + feedback learning ----------------
r = manager.suggest_category('grab đi làm')
check('returns a top-3 suggestion list',
      isinstance(r.get('categories'), list) and 1 <= len(r['categories']) <= 3,
      r.get('categories'))
check('best_category matches the legacy category field',
      r['best_category'] == r['category'] == 'Transport', r)
check('each suggestion carries rank/score/similarity',
      all({'category', 'rank', 'score', 'similarity'} <= set(item) for item in r['categories']),
      r.get('categories'))

rejected = manager.suggest_category('xem phim', user_feedback={'Entertainment': -1})
accepted = manager.suggest_category('xem phim', user_feedback={'Entertainment': 1})
check('rejected category is dampened but still returned',
      rejected['category'] == 'Entertainment', rejected)
check('accepted suggestion scores higher than rejected',
      accepted['score'] > rejected['score'], (accepted['score'], rejected['score']))

manager.storage.record_category_feedback('ăn sáng', 'Food', accepted=True)
manager.storage.record_category_feedback('xem phim', 'Entertainment', accepted=False)
mapping = {(row['description'], row['category']): row['acceptance']
           for row in manager.storage.get_category_feedback()}
check('accepted feedback stored as +1', mapping.get(('ăn sáng', 'Food')) == 1, mapping)
check('rejected feedback stored as -1', mapping.get(('xem phim', 'Entertainment')) == -1, mapping)

r = client.post('/api/category-feedback',
                json={'description': 'grab đi làm', 'category': 'Transport', 'accepted': True})
check('/api/category-feedback ok', r.status_code == 200 and r.get_json()['success'], r.get_json())
mapping = {(row['description'], row['category']): row['acceptance']
           for row in manager.storage.get_category_feedback()}
check('/api/category-feedback persists feedback',
      mapping.get(('grab đi làm', 'Transport')) == 1, mapping)

r = client.post('/api/category-feedback', json={'description': '', 'category': ''})
check('/api/category-feedback rejects empty payload', r.status_code == 400, r.status_code)

r = client.get('/api/suggest-category?q=grab%20%C4%91i%20l%C3%A0m')
data = r.get_json()
check('/api/suggest-category exposes categories list',
      r.status_code == 200 and data['success'] and len(data['categories']) >= 1, data)
check('/api/suggest-category keeps legacy category field',
      data.get('category') == data.get('best_category'), data)

# ---------------- user correction learning (override old history) ----------------
for i in range(5):
    manager.add_transaction(45000, 'Food', 'expense', 'mua trà sữa', date=f'2026-07-0{i+1} 14:00:00')

before_fix = client.get('/api/suggest-category?q=mua+tr%C3%A0+s%E1%BB%AFa&type=expense').get_json()
check('before correction suggests old Food history', before_fix['category'] == 'Food', before_fix)

# User manually overrides Food -> Coffee & Drinks
r = client.post('/api/category-feedback', json={
    'description': 'mua trà sữa',
    'category': 'Coffee & Drinks',
    'accepted': True,
    'rejected_categories': ['Food']
})
check('correction feedback accepted', r.status_code == 200 and r.get_json()['success'])

after_fix = client.get('/api/suggest-category?q=mua+tr%C3%A0+s%E1%BB%AFa&type=expense').get_json()
check('after 1 correction suggests Coffee & Drinks confidently',
      after_fix['category'] == 'Coffee & Drinks' and after_fix['confident'], after_fix)

fuzzy_fix = client.get('/api/suggest-category?q=mua+tr%C3%A0+s%E1%BB%AFa+tr%C6%B0a&type=expense').get_json()
check('fuzzy note after correction also suggests Coffee & Drinks',
      fuzzy_fix['category'] == 'Coffee & Drinks', fuzzy_fix)

# Editing an existing transaction's category also teaches the suggester
tx_other = manager.add_transaction(60000, 'Other', 'expense', 'đổ xăng xe máy', date='2026-07-10 08:00:00')
r_upd = client.put(f'/update/{tx_other.id}', json={
    'amount': 60000,
    'category': 'Fuel',
    'type': 'expense',
    'description': 'đổ xăng xe máy',
    'date': '2026-07-10 08:00:00'
})
check('PUT /update teaches category correction', r_upd.status_code == 200)
fuel_sug = client.get('/api/suggest-category?q=%C4%91%E1%BB%95+x%C4%83ng+xe+m%C3%A1y&type=expense').get_json()
check('after editing tx to Fuel -> suggests Fuel confidently',
      fuel_sug['category'] == 'Fuel' and fuel_sug['confident'], fuel_sug)

print()
if failures:
    print('FAILED:', failures)
    sys.exit(1)

test_dir.cleanup()
print('ALL TESTS PASSED')
