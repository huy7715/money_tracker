import sqlite3
import re
import math
from contextlib import contextmanager
from datetime import datetime
from .models import Transaction, Budget

class Storage:
    def __init__(self, db_path='money_tracker.db'):
        self.db_path = db_path
        self.init_db()

    @contextmanager
    def _conn(self):
        conn = sqlite3.connect(self.db_path, timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 5000")
        conn.execute("PRAGMA synchronous = NORMAL")
        conn.execute("PRAGMA temp_store = MEMORY")
        try:
            yield conn
        finally:
            conn.close()

    @staticmethod
    def _month_bounds(month):
        """Return index-friendly [start, end) date bounds for a 'YYYY-MM' month."""
        year, mon = map(int, str(month)[:7].split('-'))
        start = f"{year:04d}-{mon:02d}"
        end = f"{year + 1:04d}-01" if mon == 12 else f"{year:04d}-{mon + 1:02d}"
        return start, end



    def init_db(self):
        with self._conn() as conn:
            cursor = conn.cursor()
            
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS transactions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    amount REAL NOT NULL,
                    category TEXT NOT NULL,
                    type TEXT NOT NULL,
                    description TEXT,
                    date TEXT NOT NULL,
                    asset_id INTEGER
                )
            ''')
            
            # Keep receipts after deletion so delayed retries cannot restore deleted rows.
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS transaction_receipts (
                    client_id TEXT PRIMARY KEY
                )
            ''')

            cursor.execute('''
                CREATE TABLE IF NOT EXISTS budgets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL,
                    monthly_limit REAL NOT NULL,
                    month TEXT NOT NULL,
                    UNIQUE(category, month)
                )
            ''')
            
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS diary (
                    date TEXT PRIMARY KEY,
                    content TEXT,
                    title TEXT
                )
            ''')

            cursor.execute('''
                CREATE TABLE IF NOT EXISTS assets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT UNIQUE NOT NULL,
                    type TEXT NOT NULL,
                    amount REAL DEFAULT 0,
                    interest_rate REAL DEFAULT 0,
                    term_months INTEGER DEFAULT 0,
                    start_date TEXT,
                    end_date TEXT,
                    auto_contribution REAL DEFAULT 0,
                    last_updated_month TEXT,
                    units REAL DEFAULT 0,
                    purchase_price REAL DEFAULT 0,
                    current_nav REAL DEFAULT 0
                )
            ''')

            # Financial Goals table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS financial_goals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    target_amount REAL NOT NULL,
                    current_amount REAL DEFAULT 0,
                    goal_type TEXT NOT NULL,
                    year INTEGER NOT NULL,
                    icon TEXT DEFAULT '🎯',
                    color TEXT DEFAULT '#6366f1',
                    is_completed INTEGER DEFAULT 0,
                    notes TEXT,
                    created_at TEXT,
                    updated_at TEXT
                )
            ''')

            # Credentials Vault table (encrypted password at rest)
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS credentials_vault (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    service_name TEXT NOT NULL,
                    account_username TEXT NOT NULL,
                    encrypted_password TEXT NOT NULL,
                    notes TEXT,
                    website TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
            ''')

            # Category feedback table (accept/reject signals used for learning)
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS category_feedback (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    description TEXT NOT NULL,
                    category TEXT NOT NULL,
                    acceptance INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(description, category)
                )
            ''')

            # Migrations: Add asset_id to transactions if missing
            cursor.execute("PRAGMA table_info(transactions)")
            columns = [col[1] for col in cursor.fetchall()]
            if 'asset_id' not in columns:
                cursor.execute("ALTER TABLE transactions ADD COLUMN asset_id INTEGER")
                
            # Migration: Add new asset tracking columns if missing
            cursor.execute("PRAGMA table_info(assets)")
            asset_columns = [col[1] for col in cursor.fetchall()]
            if 'contribution_source_id' not in asset_columns:
                cursor.execute("ALTER TABLE assets ADD COLUMN contribution_source_id INTEGER")
            if 'units' not in asset_columns:
                cursor.execute("ALTER TABLE assets ADD COLUMN units REAL DEFAULT 0")
            if 'purchase_price' not in asset_columns:
                cursor.execute("ALTER TABLE assets ADD COLUMN purchase_price REAL DEFAULT 0")
            if 'current_nav' not in asset_columns:
                cursor.execute("ALTER TABLE assets ADD COLUMN current_nav REAL DEFAULT 0")
            if 'classification' not in asset_columns:
                cursor.execute("ALTER TABLE assets ADD COLUMN classification TEXT DEFAULT 'asset'")

            # Atomic linked transfers table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS transfers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    outflow_tx_id INTEGER NOT NULL,
                    inflow_tx_id INTEGER NOT NULL,
                    kind TEXT DEFAULT 'funds_movement',
                    created_at TEXT NOT NULL
                )
            ''')

            # Custom categories table (seeded with defaults)
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS categories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT UNIQUE NOT NULL,
                    type TEXT NOT NULL DEFAULT 'expense',
                    icon TEXT DEFAULT '📦',
                    color TEXT DEFAULT '#6366f1',
                    is_default INTEGER DEFAULT 0
                )
            ''')

            # Flexible tags & transaction_tags tables
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS tags (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT UNIQUE NOT NULL,
                    color TEXT DEFAULT '#6366f1'
                )
            ''')
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS transaction_tags (
                    transaction_id INTEGER NOT NULL,
                    tag_id INTEGER NOT NULL,
                    PRIMARY KEY (transaction_id, tag_id)
                )
            ''')

            # Auto-categorization rules table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS rules (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    pattern TEXT NOT NULL,
                    match_type TEXT DEFAULT 'contains',
                    tx_type TEXT,
                    set_category TEXT NOT NULL,
                    add_tag TEXT,
                    priority INTEGER DEFAULT 10,
                    enabled INTEGER DEFAULT 1,
                    created_at TEXT NOT NULL
                )
            ''')

            # Seed / top-up default categories (INSERT OR IGNORE keeps existing & custom ones intact)
            default_categories = [
                # Ăn uống & Giải khát
                ('Food', 'expense', '🍜', '#ef4444', 1),
                ('Coffee & Drinks', 'expense', '☕', '#b45309', 1),
                ('Dining Out', 'expense', '🍻', '#f97316', 1),
                ('Groceries', 'expense', '🛒', '#14b8a6', 1),
                # Nhà ở & Hóa đơn
                ('Rent', 'expense', '🏠', '#f59e0b', 1),
                ('Utilities', 'expense', '💡', '#eab308', 1),
                ('Internet & Phone', 'expense', '📶', '#0284c7', 1),
                ('Home & Maintenance', 'expense', '🛠️', '#78716c', 1),
                ('Subscriptions', 'expense', '📺', '#7c3aed', 1),
                # Di chuyển & Xe cộ
                ('Transport', 'expense', '🚗', '#3b82f6', 1),
                ('Fuel', 'expense', '⛽', '#ea580c', 1),
                ('Parking & Tolls', 'expense', '🅿️', '#2563eb', 1),
                ('Vehicle Maintenance', 'expense', '🔧', '#475569', 1),
                # Mua sắm & Cá nhân
                ('Shopping', 'expense', '🛍️', '#ec4899', 1),
                ('Clothing', 'expense', '👕', '#db2777', 1),
                ('Electronics', 'expense', '📱', '#4f46e5', 1),
                ('Beauty & Personal Care', 'expense', '💇', '#f43f5e', 1),
                # Sức khỏe & Giáo dục
                ('Health', 'expense', '💊', '#10b981', 1),
                ('Fitness & Sports', 'expense', '🏋️', '#059669', 1),
                ('Education', 'expense', '📚', '#6366f1', 1),
                ('Insurance', 'expense', '🛡️', '#0f766e', 1),
                # Giải trí & Xã hội
                ('Entertainment', 'expense', '🎮', '#8b5cf6', 1),
                ('Travel', 'expense', '✈️', '#0ea5e9', 1),
                ('Family', 'expense', '👨‍👩‍👧', '#e11d48', 1),
                ('Gifts & Charity', 'expense', '🎁', '#d946ef', 1),
                ('Pets', 'expense', '🐾', '#a16207', 1),
                # Tài chính & Khác
                ('Savings', 'expense', '🏦', '#6366f1', 1),
                ('Debt Payment', 'expense', '💳', '#dc2626', 1),
                ('Bank Fees & Tax', 'expense', '🧾', '#64748b', 1),
                ('Other', 'expense', '📦', '#64748b', 1),
                # Thu nhập
                ('Salary', 'income', '💼', '#10b981', 1),
                ('Bonus', 'income', '🎉', '#059669', 1),
                ('Freelance', 'income', '💻', '#0d9488', 1),
                ('Investment', 'income', '📈', '#16a34a', 1),
                ('Business', 'income', '🏪', '#22c55e', 1),
                ('Refund & Cashback', 'income', '↩️', '#06b6d4', 1),
                ('Gift Received', 'income', '🧧', '#f59e0b', 1),
                ('Other Income', 'income', '💰', '#34d399', 1),
            ]
            cursor.executemany(
                "INSERT OR IGNORE INTO categories (name, type, icon, color, is_default) VALUES (?, ?, ?, ?, ?)",
                default_categories
            )
                
            # Seed initial assets (Only if empty)
            cursor.execute("SELECT count(*) FROM assets")
            count = cursor.fetchone()
            if count[0] == 0:
                # Cash: 4.000.000
                cursor.execute("INSERT INTO assets (name, type, amount) VALUES (?, ?, ?)", ("Cash", "Cash", 4000000))
                # Bank: 22.000.000
                cursor.execute("INSERT INTO assets (name, type, amount) VALUES (?, ?, ?)", ("Bank Account", "Bank", 22000000))
                # Savings 1: 90m, 3.5%, ends 16/06/2026
                cursor.execute("INSERT INTO assets (name, type, amount, interest_rate, end_date) VALUES (?, ?, ?, ?, ?)", 
                               ("Long Term Savings", "Savings", 90000000, 3.5, "2026-06-16"))
                # Savings Book 1 & 2
                cursor.execute("INSERT INTO assets (name, type, amount, interest_rate, end_date, start_date) VALUES (?, ?, ?, ?, ?, ?)", 
                               ("Savings Book 1", "Savings", 12500000, 5.2, "2027-01-29", "2024-01-29"))
                cursor.execute("INSERT INTO assets (name, type, amount, interest_rate, end_date, start_date) VALUES (?, ?, ?, ?, ?, ?)", 
                               ("Savings Book 2", "Savings", 12500000, 5.2, "2027-01-29", "2024-01-29"))
                # Cumulative Fund
                cursor.execute('''
                    INSERT INTO assets (name, type, amount, interest_rate, end_date, start_date, auto_contribution, last_updated_month)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ''', ("Cumulative Fund", "Cumulative", 3000000, 5.2, "2027-01-29", "2026-01-29", 2000000, "2026-01"))

            # Enable WAL mode & tune SQLite cache for faster concurrent reads/writes
            cursor.execute("PRAGMA journal_mode = WAL")
            cursor.execute("PRAGMA cache_size = -8000")

            # Performance Indexes
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_transactions_date ON transactions(date)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_transactions_asset ON transactions(asset_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_transactions_type_date ON transactions(type, date)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_transactions_category_date ON transactions(category, date)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_transactions_asset_date ON transactions(asset_id, date)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_budgets_month ON budgets(month)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_diary_date ON diary(date)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_goals_year ON financial_goals(year)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_vault_service_name ON credentials_vault(service_name)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_transfers_outflow ON transfers(outflow_tx_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_transfers_inflow ON transfers(inflow_tx_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_tx_tags_tx ON transaction_tags(transaction_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_tx_tags_tag ON transaction_tags(tag_id)")
            
            conn.commit()

    def add_transaction(self, transaction: Transaction, tags=None, client_id=None):
        """Commit the receipt, transaction, tags and balance as one SQLite write."""
        with self._conn() as conn:
            cursor = conn.cursor()
            if client_id:
                cursor.execute('INSERT OR IGNORE INTO transaction_receipts (client_id) VALUES (?)', (client_id,))
                if not cursor.rowcount:
                    return None
            self._insert_transaction(cursor, transaction, tags)
            conn.commit()
            return transaction

    def _insert_transaction(self, cursor, transaction, tags=None):
        if transaction.asset_id is not None:
            delta = -transaction.amount if transaction.type == 'expense' else transaction.amount
            cursor.execute('UPDATE assets SET amount = amount + ? WHERE id = ?', (delta, transaction.asset_id))
            if not cursor.rowcount:
                raise ValueError('Tài sản không tồn tại')
        cursor.execute('''
            INSERT INTO transactions (amount, category, type, description, date, asset_id)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (transaction.amount, transaction.category, transaction.type, transaction.description, transaction.date, transaction.asset_id))
        transaction.id = cursor.lastrowid
        if tags:
            self._set_transaction_tags(cursor, transaction.id, tags)

    def get_transactions(self):
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM transactions ORDER BY date DESC')
            rows = cursor.fetchall()
            transactions = []
            for row in rows:
                transactions.append(Transaction(
                    id=row['id'],
                    amount=row['amount'],
                    category=row['category'],
                    type=row['type'],
                    description=row['description'],
                    date=row['date'],
                    asset_id=row['asset_id']
                ))
            return transactions

    def get_balance(self, month=None):
        with self._conn() as conn:
            cursor = conn.cursor()
            if month:
                start, end = self._month_bounds(month)
                cursor.execute('''
                    SELECT COALESCE(SUM(
                        CASE
                            WHEN type = 'income' THEN amount
                            WHEN type = 'expense' THEN -amount
                            ELSE 0
                        END
                    ), 0.0)
                    FROM transactions
                    WHERE date >= ? AND date < ?
                ''', (start, end))
            else:
                cursor.execute('''
                    SELECT COALESCE(SUM(
                        CASE
                            WHEN type = 'income' THEN amount
                            WHEN type = 'expense' THEN -amount
                            ELSE 0
                        END
                    ), 0.0)
                    FROM transactions
                ''')
            res = cursor.fetchone()
            return float(res[0]) if res and res[0] is not None else 0.0

    def get_all_time_stats(self):
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT COALESCE(SUM(CASE WHEN type = 'income' THEN amount ELSE 0 END), 0.0) AS income,
                       COALESCE(SUM(CASE WHEN type = 'expense' THEN amount ELSE 0 END), 0.0) AS expense
                FROM transactions
            ''')
            row = cursor.fetchone()
            return {
                "income": float(row['income']) if row else 0.0,
                "expense": float(row['expense']) if row else 0.0
            }

    def get_transaction(self, transaction_id):
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM transactions WHERE id = ?', (transaction_id,))
            row = cursor.fetchone()
            if row:
                return Transaction(
                    id=row['id'],
                    amount=row['amount'],
                    category=row['category'],
                    type=row['type'],
                    description=row['description'],
                    date=row['date'],
                    asset_id=row['asset_id']
                )
            return None

    def delete_transaction(self, transaction_id):
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM transactions WHERE id = ?", (transaction_id,))
            conn.commit()
            return True

    def update_transaction(self, transaction_id, amount, category, type, description, date):
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE transactions
                SET amount = ?, category = ?, type = ?, description = ?, date = ?
                WHERE id = ?
            ''', (amount, category, type, description, date, transaction_id))
            conn.commit()
            return True

    # Budget methods
    def add_budget(self, budget: Budget):
        with self._conn() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute('''
                    INSERT INTO budgets (category, monthly_limit, month)
                    VALUES (?, ?, ?)
                ''', (budget.category, budget.monthly_limit, budget.month))
                budget.id = cursor.lastrowid
                conn.commit()
            except sqlite3.IntegrityError:
                # Budget already exists for this category/month, update it
                cursor.execute('''
                    UPDATE budgets
                    SET monthly_limit = ?
                    WHERE category = ? AND month = ?
                ''', (budget.monthly_limit, budget.category, budget.month))
                conn.commit()
            return budget

    def get_budgets(self, month=None):
        with self._conn() as conn:
            cursor = conn.cursor()
            if month:
                cursor.execute('SELECT * FROM budgets WHERE month = ?', (month,))
            else:
                cursor.execute('SELECT * FROM budgets')
            rows = cursor.fetchall()
            budgets = []
            for row in rows:
                budgets.append(Budget(
                    id=row['id'],
                    category=row['category'],
                    monthly_limit=row['monthly_limit'],
                    month=row['month']
                ))
            return budgets

    def delete_budget(self, category, month):
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM budgets WHERE category = ? AND month = ?", (category, month))
            conn.commit()
            return True

    # Reporting methods
    def get_spending_by_category(self, month):
        """Get total spending per category for a specific month (YYYY-MM)"""
        start, end = self._month_bounds(month)
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT category, SUM(amount) as total
                FROM transactions
                WHERE type = 'expense' AND date >= ? AND date < ?
                GROUP BY category
            ''', (start, end))
            rows = cursor.fetchall()
            return {row['category']: row['total'] for row in rows}

    def get_monthly_summary(self, month):
        """Get income, expense, and transaction count for a specific month"""
        start, end = self._month_bounds(month)
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT COALESCE(SUM(CASE WHEN type = 'income' THEN amount ELSE 0 END), 0.0) AS income,
                       COALESCE(SUM(CASE WHEN type = 'expense' THEN amount ELSE 0 END), 0.0) AS expense,
                       COUNT(*) AS count
                FROM transactions
                WHERE date >= ? AND date < ?
            ''', (start, end))
            row = cursor.fetchone()
            income = float(row['income'] or 0.0)
            expense = float(row['expense'] or 0.0)
            count = int(row['count'] or 0)
            
            return {
                'income': income,
                'expense': expense,
                'net': income - expense,
                'count': count
            }

    def get_transactions_by_month(self, month):
        """Get all transactions for a specific month"""
        start, end = self._month_bounds(month)
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT * FROM transactions
                WHERE date >= ? AND date < ?
                ORDER BY date DESC
            ''', (start, end))
            rows = cursor.fetchall()
            return [
                Transaction(
                    id=row['id'],
                    amount=row['amount'],
                    category=row['category'],
                    type=row['type'],
                    description=row['description'],
                    date=row['date'],
                    asset_id=row['asset_id']
                )
                for row in rows
            ]

    # Diary methods
    def save_diary(self, date, content, title=None):
        with self._conn() as conn:
            cursor = conn.cursor()
            
            # Helper to check if content is effectively empty (handling basic HTML/whitespace)
            def is_effectively_empty(text):
                if not text:
                    return True
                # Remove common empty HTML tags and whitespace
                clean = text.replace('<br>', '').replace('<div>', '').replace('</div>', '').replace('&nbsp;', '').replace('<p>', '').replace('</p>', '').strip()
                return len(clean) == 0

            is_content_empty = is_effectively_empty(content)
            is_title_empty = not title or not title.strip()
            
            if is_content_empty and is_title_empty:
                cursor.execute('DELETE FROM diary WHERE date = ?', (date,))
            else:
                try:
                    cursor.execute('''
                        INSERT INTO diary (date, content, title)
                        VALUES (?, ?, ?)
                    ''', (date, content, title))
                except sqlite3.IntegrityError:
                    cursor.execute('''
                        UPDATE diary
                        SET content = ?, title = ?
                        WHERE date = ?
                    ''', (content, title, date))
            
            conn.commit()
            return True

    def get_diary(self, date):
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT content, title FROM diary WHERE date = ?', (date,))
            row = cursor.fetchone()
            if row:
                return {"content": row['content'], "title": row['title']}
            return {"content": "", "title": ""}

    def get_diary_history(self):
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT date, title, content FROM diary 
                WHERE (title IS NOT NULL AND trim(title) != '') 
                   OR (content IS NOT NULL AND trim(content) != '')
                ORDER BY date DESC
            ''')
            rows = cursor.fetchall()
            
            def is_effectively_empty(text):
                if not text: return True
                clean = text.replace('<br>', '').replace('<div>', '').replace('</div>', '').replace('&nbsp;', '').replace('<p>', '').replace('</p>', '').strip()
                return len(clean) == 0

            history = []
            for row in rows:
                if not is_effectively_empty(row['content']) or (row['title'] and row['title'].strip()):
                    history.append({"date": row['date'], "title": row['title']})
            return history

    def get_assets(self):
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM assets")
            rows = cursor.fetchall()
            assets = []
            for row in rows:
                assets.append({
                    "id": row["id"],
                    "name": row["name"],
                    "type": row["type"],
                    "amount": row["amount"],
                    "interest_rate": row["interest_rate"],
                    "term_months": row["term_months"],
                    "start_date": row["start_date"],
                    "end_date": row["end_date"],
                    "auto_contribution": row["auto_contribution"],
                    "contribution_source_id": row["contribution_source_id"],
                    "last_updated_month": row["last_updated_month"],
                    "units": row["units"] if "units" in row.keys() else 0,
                    "purchase_price": row["purchase_price"] if "purchase_price" in row.keys() else 0,
                    "current_nav": row["current_nav"] if "current_nav" in row.keys() else 0,
                    "classification": row["classification"] if "classification" in row.keys() and row["classification"] else "asset"
                })
            return assets
    
    def get_asset_by_id(self, asset_id):
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM assets WHERE id = ?", (asset_id,))
            row = cursor.fetchone()
            if not row:
                return None
            keys = row.keys()
            return {
                "id": row["id"],
                "name": row["name"],
                "type": row["type"],
                "amount": row["amount"],
                "interest_rate": row["interest_rate"],
                "term_months": row["term_months"],
                "start_date": row["start_date"],
                "end_date": row["end_date"],
                "auto_contribution": row["auto_contribution"],
                "contribution_source_id": row["contribution_source_id"],
                "last_updated_month": row["last_updated_month"],
                "units": row["units"] if "units" in keys else 0,
                "purchase_price": row["purchase_price"] if "purchase_price" in keys else 0,
                "current_nav": row["current_nav"] if "current_nav" in keys else 0,
                "classification": row["classification"] if "classification" in keys and row["classification"] else "asset"
            }

    def get_asset_balance_adjustment_after(self, asset_id, month):
        _, next_month = self._month_bounds(month)
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT COALESCE(SUM(
                    CASE WHEN type = 'income' THEN amount ELSE -amount END
                ), 0.0)
                FROM transactions
                WHERE asset_id = ? AND date >= ?
            ''', (asset_id, next_month))
            row = cursor.fetchone()
            return float(row[0]) if row and row[0] is not None else 0.0

    def get_asset_balance_adjustments_after(self, month):
        """Batch-compute balance adjustments after `month` for all assets in one query."""
        _, next_month = self._month_bounds(month)
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT asset_id,
                       COALESCE(SUM(
                           CASE WHEN type = 'income' THEN amount ELSE -amount END
                       ), 0.0) AS adjustment
                FROM transactions
                WHERE asset_id IS NOT NULL AND date >= ?
                GROUP BY asset_id
            ''', (next_month,))
            return {row['asset_id']: float(row['adjustment'] or 0.0) for row in cursor.fetchall()}
    
    @staticmethod
    def _validate_schedule(cursor, amount, source, target=None):
        if not math.isfinite(float(amount)) or float(amount) < 0:
            raise ValueError('Số tiền đóng góp không hợp lệ')
        if not source or not float(amount):
            return None
        source = int(source)
        if source == target or not cursor.execute(
            "SELECT 1 FROM assets WHERE id=? AND type IN ('Cash','Bank','Other')", (source,)
        ).fetchone():
            raise ValueError('Tài khoản nguồn không hợp lệ')
        return source

    def process_contributions(self, day):
        """Post at most one linked transfer per eligible fund and month."""
        month = day[:7]
        processed = False
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute('BEGIN IMMEDIATE')
            funds = cursor.execute("""
                SELECT f.* FROM assets f JOIN assets src ON src.id=f.contribution_source_id
                WHERE f.auto_contribution > 0 AND src.type IN ('Cash','Bank','Other')
                AND COALESCE(f.last_updated_month, '') < ?
                AND COALESCE(f.start_date, '') <= ?
                AND (COALESCE(f.end_date, '') = '' OR f.end_date >= ?)
                ORDER BY f.id
            """, (month, day, day)).fetchall()
            for fund in funds:
                source = fund['contribution_source_id']
                available = cursor.execute('SELECT amount FROM assets WHERE id=?', (source,)).fetchone()[0]
                if available < fund['auto_contribution']:
                    continue
                self._insert_transfer(cursor, fund['auto_contribution'], source, fund['id'],
                                      f"Auto-deposit to {fund['name']}", day + ' 00:00:01', 'contribution')
                cursor.execute('UPDATE assets SET last_updated_month=? WHERE id=?', (month, fund['id']))
                processed = True
            conn.commit()
        return processed

    def add_asset(self, name, type, amount, interest_rate=0, term_months=0, start_date=None, end_date=None, auto_contribution=0, last_updated_month=None, units=0, purchase_price=0, current_nav=0, classification=None, source_asset_id=None, contribution_source_id=None):
        funded = bool(source_asset_id) and float(amount) != 0
        if not classification:
            classification = 'liability' if type in ('Credit Card', 'Loan', 'Debt') else 'asset'
        with self._conn() as conn:
            cursor = conn.cursor()
            source = self._validate_schedule(cursor, auto_contribution, contribution_source_id)
            try:
                cursor.execute('''
                    INSERT INTO assets (name, type, amount, interest_rate, term_months, start_date, end_date, auto_contribution, last_updated_month, units, purchase_price, current_nav, classification, contribution_source_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (name, type, 0 if funded else amount, interest_rate, term_months, start_date, end_date, auto_contribution, last_updated_month, units, purchase_price, current_nav, classification, source))
            except sqlite3.IntegrityError:
                return None
            new_id = cursor.lastrowid
            if funded:
                self._insert_transfer(cursor, amount, source_asset_id, new_id,
                                      f'Initial funding for {name}', start_date or datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
            conn.commit()
            return new_id

    def update_asset(self, asset_id, name, type, amount, interest_rate, term_months, start_date, end_date, auto_contribution, last_updated_month, units=0, purchase_price=0, current_nav=0, classification=None, contribution_source_id=None):
        if not classification:
            classification = 'liability' if type in ('Credit Card', 'Loan', 'Debt') else 'asset'
        with self._conn() as conn:
            cursor = conn.cursor()
            source = self._validate_schedule(cursor, auto_contribution, contribution_source_id, asset_id)
            try:
                cursor.execute('''
                    UPDATE assets 
                    SET name = ?, type = ?, amount = ?, interest_rate = ?, term_months = ?, start_date = ?, end_date = ?, auto_contribution = ?, last_updated_month = CASE WHEN contribution_source_id IS NULL AND ? IS NOT NULL THEN ? ELSE last_updated_month END, units = ?, purchase_price = ?, current_nav = ?, classification = ?, contribution_source_id = ?
                    WHERE id = ?
                ''', (name, type, amount, interest_rate, term_months, start_date, end_date, auto_contribution, source, last_updated_month, units, purchase_price, current_nav, classification, source, asset_id))
                conn.commit()
                return True
            except sqlite3.IntegrityError:
                return False

    def delete_asset(self, asset_id):
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute("UPDATE transactions SET asset_id = NULL WHERE asset_id = ?", (asset_id,))
            cursor.execute("UPDATE assets SET contribution_source_id=NULL WHERE contribution_source_id=?", (asset_id,))
            cursor.execute("DELETE FROM assets WHERE id = ?", (asset_id,))
            conn.commit()
            return True

    def update_asset_balance(self, asset_id, new_amount, last_updated_month=None):
        with self._conn() as conn:
            cursor = conn.cursor()
            if last_updated_month:
                cursor.execute("UPDATE assets SET amount = ?, last_updated_month = ? WHERE id = ?", (new_amount, last_updated_month, asset_id))
            else:
                cursor.execute("UPDATE assets SET amount = ? WHERE id = ?", (new_amount, asset_id))
            conn.commit()

    def get_available_months(self):
        """Returns a list of unique months (YYYY-MM) that have transactions"""
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT DISTINCT substr(date, 1, 7) as month FROM transactions ORDER BY month DESC")
            months = [row['month'] for row in cursor.fetchall() if row['month']]
            return months

    # ========== Credentials Vault Methods ==========
    def get_credentials(self):
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT id, service_name, account_username, encrypted_password, notes, website, created_at, updated_at
                FROM credentials_vault
                ORDER BY updated_at DESC, id DESC
            ''')
            rows = cursor.fetchall()
            credentials = []
            for row in rows:
                credentials.append({
                    'id': row['id'],
                    'service_name': row['service_name'],
                    'account_username': row['account_username'],
                    'encrypted_password': row['encrypted_password'],
                    'notes': row['notes'],
                    'website': row['website'],
                    'created_at': row['created_at'],
                    'updated_at': row['updated_at']
                })
            return credentials

    def get_credential_by_id(self, credential_id):
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT id, service_name, account_username, encrypted_password, notes, website, created_at, updated_at
                FROM credentials_vault
                WHERE id = ?
            ''', (credential_id,))
            row = cursor.fetchone()
            if not row:
                return None
            return {
                'id': row['id'],
                'service_name': row['service_name'],
                'account_username': row['account_username'],
                'encrypted_password': row['encrypted_password'],
                'notes': row['notes'],
                'website': row['website'],
                'created_at': row['created_at'],
                'updated_at': row['updated_at']
            }

    def add_credential(self, service_name, account_username, encrypted_password, notes=None, website=None):
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO credentials_vault (service_name, account_username, encrypted_password, notes, website, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, datetime('now'), datetime('now'))
            ''', (service_name, account_username, encrypted_password, notes, website))
            new_id = cursor.lastrowid
            conn.commit()
            return new_id

    def update_credential(self, credential_id, service_name, account_username, encrypted_password=None, notes=None, website=None):
        with self._conn() as conn:
            cursor = conn.cursor()
            if encrypted_password is not None:
                cursor.execute('''
                    UPDATE credentials_vault
                    SET service_name = ?, account_username = ?, encrypted_password = ?, notes = ?, website = ?, updated_at = datetime('now')
                    WHERE id = ?
                ''', (service_name, account_username, encrypted_password, notes, website, credential_id))
            else:
                cursor.execute('''
                    UPDATE credentials_vault
                    SET service_name = ?, account_username = ?, notes = ?, website = ?, updated_at = datetime('now')
                    WHERE id = ?
                ''', (service_name, account_username, notes, website, credential_id))
            conn.commit()
            return cursor.rowcount > 0

    def delete_credential(self, credential_id):
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute('DELETE FROM credentials_vault WHERE id = ?', (credential_id,))
            conn.commit()
            return cursor.rowcount > 0

    # ========== Financial Goals Methods ==========
    def add_goal(self, title, target_amount, goal_type, year, icon='🎯', color='#6366f1', notes=None):
        with self._conn() as conn:
            cursor = conn.cursor()
            now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            cursor.execute('''
                INSERT INTO financial_goals (title, target_amount, current_amount, goal_type, year, icon, color, is_completed, notes, created_at, updated_at)
                VALUES (?, ?, 0, ?, ?, ?, ?, 0, ?, ?, ?)
            ''', (title, target_amount, goal_type, year, icon, color, notes, now, now))
            new_id = cursor.lastrowid
            conn.commit()
            return new_id

    def get_goals(self, year):
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM financial_goals WHERE year = ? ORDER BY created_at ASC', (year,))
            rows = cursor.fetchall()
            goals = []
            for row in rows:
                goals.append({
                    'id': row['id'],
                    'title': row['title'],
                    'target_amount': row['target_amount'],
                    'current_amount': row['current_amount'],
                    'goal_type': row['goal_type'],
                    'year': row['year'],
                    'icon': row['icon'],
                    'color': row['color'],
                    'is_completed': bool(row['is_completed']),
                    'notes': row['notes'],
                    'created_at': row['created_at'],
                    'updated_at': row['updated_at']
                })
            return goals

    def update_goal(self, goal_id, title=None, target_amount=None, current_amount=None, goal_type=None, icon=None, color=None, notes=None):
        with self._conn() as conn:
            cursor = conn.cursor()
            now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            fields = []
            values = []
            if title is not None:
                fields.append('title = ?')
                values.append(title)
            if target_amount is not None:
                fields.append('target_amount = ?')
                values.append(target_amount)
            if current_amount is not None:
                fields.append('current_amount = ?')
                values.append(current_amount)
            if goal_type is not None:
                fields.append('goal_type = ?')
                values.append(goal_type)
            if icon is not None:
                fields.append('icon = ?')
                values.append(icon)
            if color is not None:
                fields.append('color = ?')
                values.append(color)
            if notes is not None:
                fields.append('notes = ?')
                values.append(notes)
            fields.append('updated_at = ?')
            values.append(now)
            values.append(goal_id)
            query = f"UPDATE financial_goals SET {', '.join(fields)} WHERE id = ?"
            cursor.execute(query, values)
            conn.commit()
            return cursor.rowcount > 0

    def delete_goal(self, goal_id):
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute('DELETE FROM financial_goals WHERE id = ?', (goal_id,))
            conn.commit()
            return cursor.rowcount > 0

    def update_goal_progress(self, goal_id, current_amount):
        with self._conn() as conn:
            cursor = conn.cursor()
            now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            cursor.execute('''
                UPDATE financial_goals SET current_amount = ?, updated_at = ? WHERE id = ?
            ''', (current_amount, now, goal_id))
            conn.commit()
            return cursor.rowcount > 0

    def toggle_goal_completed(self, goal_id):
        with self._conn() as conn:
            cursor = conn.cursor()
            now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            cursor.execute('''
                UPDATE financial_goals SET is_completed = CASE WHEN is_completed = 0 THEN 1 ELSE 0 END, updated_at = ? WHERE id = ?
            ''', (now, goal_id))
            conn.commit()
            cursor.execute('SELECT is_completed FROM financial_goals WHERE id = ?', (goal_id,))
            row = cursor.fetchone()
            return bool(row['is_completed']) if row else None
            
    def get_goal_calculation(self, goal_type, year):
        """Calculate current amount for a goal type based on actual transactions/budgets."""
        year_int = int(year)
        year_start = f"{year_int:04d}-01-01"
        year_end = f"{year_int + 1:04d}-01-01"
        with self._conn() as conn:
            cursor = conn.cursor()
            
            if goal_type == 'savings':
                cursor.execute("SELECT SUM(amount) as total FROM assets WHERE type IN ('Cash', 'Bank')")
                res = cursor.fetchone()
                return float(res['total']) if res['total'] is not None else 0.0
            
            elif goal_type == 'income':
                cursor.execute(
                    "SELECT SUM(amount) as total FROM transactions WHERE type = 'income' AND date >= ? AND date < ?",
                    (year_start, year_end)
                )
                res = cursor.fetchone()
                return float(res['total']) if res['total'] is not None else 0.0
            
            elif goal_type == 'expense_limit':
                cursor.execute(
                    "SELECT SUM(amount) as total FROM transactions WHERE type = 'expense' AND date >= ? AND date < ?",
                    (year_start, year_end)
                )
                res = cursor.fetchone()
                return float(res['total']) if res['total'] is not None else 0.0
            
            return None

    def get_goal_calculations_for_year(self, year, needed_types=None):
        """Batch-calculate auto goal values for a year on a single connection."""
        wanted = set(needed_types) if needed_types is not None else {'savings', 'income', 'expense_limit'}
        results = {}
        if not wanted:
            return results

        year_int = int(year)
        year_start = f"{year_int:04d}-01-01"
        year_end = f"{year_int + 1:04d}-01-01"
        with self._conn() as conn:
            cursor = conn.cursor()
            if 'savings' in wanted:
                cursor.execute("SELECT COALESCE(SUM(amount), 0.0) AS total FROM assets WHERE type IN ('Cash', 'Bank')")
                results['savings'] = float(cursor.fetchone()['total'] or 0.0)

            if 'income' in wanted or 'expense_limit' in wanted:
                cursor.execute('''
                    SELECT COALESCE(SUM(CASE WHEN type = 'income' THEN amount ELSE 0 END), 0.0) AS income,
                           COALESCE(SUM(CASE WHEN type = 'expense' THEN amount ELSE 0 END), 0.0) AS expense
                    FROM transactions
                    WHERE date >= ? AND date < ?
                ''', (year_start, year_end))
                row = cursor.fetchone()
                if 'income' in wanted:
                    results['income'] = float(row['income'] or 0.0)
                if 'expense_limit' in wanted:
                    results['expense_limit'] = float(row['expense'] or 0.0)
        return results

    # ========== Smart Transaction Filtering & Spending Insights ==========

    # Category used for movements between the user's own assets (not real spending)
    TRANSFER_CATEGORY = 'Transfer'

    SORT_OPTIONS = {
        'date_desc': 'date DESC, id DESC',
        'date_asc': 'date ASC, id ASC',
        'amount_desc': 'amount DESC, date DESC',
        'amount_asc': 'amount ASC, date DESC',
        'category_asc': 'category ASC, date DESC',
    }

    @staticmethod
    def _build_transaction_filter(start_date=None, end_date=None, months=None,
                                  tx_type=None, category=None,
                                  min_amount=None, max_amount=None, keyword=None, tag=None):
        """Build a reusable WHERE clause + params shared by every filter query"""
        clauses = []
        params = []

        if start_date:
            clauses.append('date >= ?')
            params.append(str(start_date)[:10])

        if end_date:
            clauses.append('date <= ?')
            params.append(f"{str(end_date)[:10]}~")

        if months:
            clean_months = [m for m in months if m]
            if clean_months:
                placeholders = ', '.join('?' for _ in clean_months)
                clauses.append(f'substr(date, 1, 7) IN ({placeholders})')
                params.extend(clean_months)

        if tx_type in ('income', 'expense'):
            clauses.append('type = ?')
            params.append(tx_type)

        if category:
            clauses.append('category = ?')
            params.append(category)

        if min_amount is not None:
            clauses.append('amount >= ?')
            params.append(float(min_amount))

        if max_amount is not None:
            clauses.append('amount <= ?')
            params.append(float(max_amount))

        if keyword:
            clauses.append("(LOWER(COALESCE(description, '')) LIKE ? OR LOWER(category) LIKE ?)")
            like = f"%{str(keyword).strip().lower()}%"
            params.extend([like, like])

        if tag:
            clauses.append('''
                id IN (
                    SELECT tt.transaction_id
                    FROM transaction_tags tt
                    JOIN tags tg ON tg.id = tt.tag_id
                    WHERE LOWER(tg.name) = LOWER(?)
                )
            ''')
            params.append(str(tag).strip().lstrip('#'))

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ''
        return where, params

    def filter_transactions(self, limit=500, sort='date_desc', **filters):
        """Return transactions matching the given filters.

        Supported filters: start_date, end_date, months (list of 'YYYY-MM'),
        tx_type ('income'/'expense'), category, min_amount, max_amount, keyword.
        Pass limit=None to fetch every matching row (used by the CSV export).
        """
        where, params = self._build_transaction_filter(**filters)
        order_by = self.SORT_OPTIONS.get(sort, self.SORT_OPTIONS['date_desc'])
        query = f'SELECT * FROM transactions {where} ORDER BY {order_by}'

        if limit is not None:
            try:
                limit = max(1, min(int(limit), 5000))
            except (TypeError, ValueError):
                limit = 500
            query += ' LIMIT ?'
            params = params + [limit]

        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute(query, params)
            return [
                Transaction(
                    id=row['id'],
                    amount=row['amount'],
                    category=row['category'],
                    type=row['type'],
                    description=row['description'],
                    date=row['date'],
                    asset_id=row['asset_id']
                )
                for row in cursor.fetchall()
            ]

    def get_filter_summary(self, **filters):
        """Aggregated numbers for the currently filtered transaction set"""
        where, params = self._build_transaction_filter(**filters)
        expense_only = f"{where} {'AND' if where else 'WHERE'} type = 'expense'"

        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute(f'''
                SELECT COUNT(*) AS tx_count,
                       SUM(CASE WHEN type = 'income' THEN amount ELSE 0 END) AS income,
                       SUM(CASE WHEN type = 'expense' THEN amount ELSE 0 END) AS expense,
                       SUM(CASE WHEN type = 'expense' THEN 1 ELSE 0 END) AS expense_count,
                       MIN(date) AS first_date,
                       MAX(date) AS last_date,
                       COUNT(DISTINCT substr(date, 1, 7)) AS month_count
                FROM transactions {where}
            ''', params)
            row = cursor.fetchone()

            income = float(row['income'] or 0.0)
            expense = float(row['expense'] or 0.0)
            expense_count = int(row['expense_count'] or 0)

            cursor.execute(f'''
                SELECT category, amount, date, description
                FROM transactions {expense_only}
                ORDER BY amount DESC
                LIMIT 1
            ''', params)
            biggest = cursor.fetchone()

            cursor.execute(f'''
                SELECT category, SUM(amount) AS total
                FROM transactions {expense_only}
                GROUP BY category
                ORDER BY total DESC
                LIMIT 1
            ''', params)
            top_category = cursor.fetchone()

        return {
            'tx_count': int(row['tx_count'] or 0),
            'income': income,
            'expense': expense,
            'net': income - expense,
            'expense_count': expense_count,
            'avg_expense': (expense / expense_count) if expense_count else 0.0,
            'first_date': row['first_date'],
            'last_date': row['last_date'],
            'month_count': int(row['month_count'] or 0),
            'top_category': {
                'category': top_category['category'],
                'total': float(top_category['total'] or 0.0)
            } if top_category else None,
            'biggest_expense': {
                'category': biggest['category'],
                'amount': float(biggest['amount'] or 0.0),
                'date': biggest['date'],
                'description': biggest['description'] or ''
            } if biggest else None
        }

    def get_monthly_totals(self, limit=None):
        """Income / expense / transaction count grouped by month ('YYYY-MM'), newest first.

        Moves between the user's own assets ('Transfer') are skipped: both legs cancel
        out, so counting them would distort the spending ranking.
        """
        query = '''
            SELECT substr(date, 1, 7) AS month,
                   SUM(CASE WHEN type = 'income' THEN amount ELSE 0 END) AS income,
                   SUM(CASE WHEN type = 'expense' THEN amount ELSE 0 END) AS expense,
                   COUNT(*) AS tx_count
            FROM transactions
            WHERE date IS NOT NULL AND length(date) >= 7
                  AND COALESCE(category, '') <> ?
            GROUP BY month
            ORDER BY month DESC
        '''
        params = [self.TRANSFER_CATEGORY]
        if limit:
            query += ' LIMIT ?'
            params.append(int(limit))

        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute(query, params)
            return [{key: row[key] for key in row.keys()} for row in cursor.fetchall()]

    def get_top_expense_category_by_month(self):
        """Map month ('YYYY-MM') -> the category that consumed the most money that month"""
        result = {}
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT substr(date, 1, 7) AS month, category, SUM(amount) AS total
                FROM transactions
                WHERE type = 'expense' AND date IS NOT NULL AND length(date) >= 7
                      AND COALESCE(category, '') <> ?
                GROUP BY month, category
                ORDER BY month DESC, total DESC
            ''', (self.TRANSFER_CATEGORY,))
            for row in cursor.fetchall():
                month = row['month']
                # Rows come back sorted by total DESC, so the first hit per month is the top one
                if month not in result:
                    result[month] = {
                        'category': row['category'],
                        'total': float(row['total'] or 0.0)
                    }
        return result

    # ---------- Category suggestion (learned from past transactions) ----------

    @staticmethod
    def _tokenize_description(text):
        """Split a description into comparable, unicode-aware tokens (Vietnamese safe)."""
        return {
            token for token in re.split(r'[^\w]+', str(text).lower(), flags=re.UNICODE)
            if len(token) >= 2
        }

    def suggest_category(self, description, tx_type=None, limit=3000, user_feedback=None):
        """Guess the best category for a description by learning from past transactions.

        Returns top 3 suggestions with confidence scores.

        Past rows are grouped by (lowercased description, category) so a note that was
        reused often keeps more weight than a one-off one. Matching favours an exact
        description first, then shared keyword overlap, always weighted by how often
        the description appeared before.

        user_feedback: dict mapping category -> 1 (accepted) or -1 (rejected), used
                       to boost/dampen category scores based on user behavior.

        Returns a dict with:
            - categories: list of top 3 category suggestions with scores
            - best_category: the top category
            - confidence: ratio of best score to runner-up
        """
        text = str(description or '').strip().lower()
        empty = {
            'categories': [], 'category': None, 'best_category': None, 'confidence': 0.0,
            'score': 0.0, 'matched_description': None, 'sample_size': 0,
            'confident': False
        }
        if not text:
            return empty

        text_tokens = self._tokenize_description(text)

        query = '''
            SELECT COALESCE(description, '') AS description,
                   category,
                   COUNT(*) AS occurrences,
                   MAX(date) AS last_date
            FROM transactions
            WHERE description IS NOT NULL AND TRIM(description) <> ''
                  AND COALESCE(category, '') <> ?
        '''
        params = [self.TRANSFER_CATEGORY]
        if tx_type in ('income', 'expense'):
            query += ' AND type = ?'
            params.append(tx_type)
        query += '''
            GROUP BY LOWER(description), category
            ORDER BY occurrences DESC
            LIMIT ?
        '''
        try:
            params.append(max(1, int(limit)))
        except (TypeError, ValueError):
            params.append(3000)

        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute(query, params)
            rows = cursor.fetchall()
            cursor.execute('''
                SELECT description, category, acceptance, created_at
                FROM category_feedback
                WHERE description IS NOT NULL AND TRIM(description) <> ''
                  AND category IS NOT NULL AND TRIM(category) <> ''
                ORDER BY created_at DESC, id DESC
            ''')
            feedback_rows = cursor.fetchall()
            cursor.execute('''
                SELECT pattern, match_type, tx_type, set_category
                FROM rules
                WHERE enabled = 1
                ORDER BY priority DESC, id ASC
            ''')
            rule_rows = cursor.fetchall()

        if not rows and not feedback_rows and not rule_rows:
            return empty

        # Build description-level learned feedback maps:
        # positive_feedback: user explicitly chose/corrected (desc -> category)
        # negative_feedback: user explicitly rejected (desc -> category)
        positive_feedback = []
        exact_positive = set()
        exact_negative = set()
        for fb in feedback_rows:
            fb_desc = (fb['description'] or '').strip().lower()
            fb_cat = (fb['category'] or '').strip()
            acc = int(fb['acceptance'] or 0)
            if not fb_desc or not fb_cat or fb_cat == self.TRANSFER_CATEGORY:
                continue
            if acc > 0:
                exact_positive.add((fb_desc, fb_cat))
                positive_feedback.append((fb_desc, fb_cat, fb['description'], fb['created_at']))
            elif acc < 0:
                exact_negative.add((fb_desc, fb_cat))

        # Pre-tokenize each row once and compute document frequency per token: rare
        # words such as "grab" carry far more signal than common ones such as "đi".
        df = {}
        prepared_rows = []
        for row in rows:
            raw_desc = row['description'] or ''
            past = raw_desc.strip().lower()
            if not past:
                continue
            tokens = self._tokenize_description(past)
            for token in tokens:
                df[token] = df.get(token, 0) + 1
            prepared_rows.append((
                past,
                tokens,
                row['category'],
                int(row['occurrences'] or 1),
                raw_desc,
                row['last_date'],
                False,
            ))

        # Also include positive user corrections as high-priority learned entries
        # so a newly taught correction works immediately even if not in transactions yet
        # or even if older transactions had a different category.
        for fb_desc, fb_cat, raw_desc, created_at in positive_feedback:
            tokens = self._tokenize_description(fb_desc)
            for token in tokens:
                df[token] = df.get(token, 0) + 1
            prepared_rows.append((
                fb_desc,
                tokens,
                fb_cat,
                1,
                raw_desc,
                created_at,
                True,
            ))

        total_docs = max(1, len(prepared_rows))

        def idf(token):
            count = df.get(token)
            if not count:
                return 0.0  # unseen word -> ignored, so new words don't punish a match
            return math.log(1.0 + total_docs / (1.0 + count))

        # Keep the strongest past row per category so a pile of weak matches can
        # never outvote one really close match.
        best_by_category = {}

        # 1. Explicit user Auto-Rules take highest priority when matched
        for rule in rule_rows:
            if rule['tx_type'] and tx_type and rule['tx_type'] != tx_type:
                continue
            pat = (rule['pattern'] or '').strip().lower()
            rcat = (rule['set_category'] or '').strip()
            if not pat or not rcat or rcat == self.TRANSFER_CATEGORY:
                continue
            mtype = rule['match_type'] or 'contains'
            matched = (
                (mtype == 'exact' and text == pat)
                or (mtype == 'starts_with' and text.startswith(pat))
                or (mtype == 'contains' and pat in text)
            )
            if matched and rcat not in best_by_category:
                best_by_category[rcat] = {
                    'score': 3.0,
                    'similarity': 1.0,
                    'matched_description': f"Luật: {rule['pattern']}",
                    'occurrences': 1,
                    'last_date': None,
                }

        # 2. Score historical transactions + user-taught corrections
        for past, past_tokens, category, occurrences, raw_desc, last_date, is_learned in prepared_rows:
            if past == text:
                similarity = 1.0
            else:
                if not past_tokens:
                    continue

                shared = text_tokens & past_tokens
                if not shared:
                    continue

                shared_idf = sum(idf(token) for token in shared)
                union_idf = shared_idf + sum(
                    idf(token) for token in (text_tokens | past_tokens) - shared
                )
                if union_idf <= 0:
                    continue

                similarity = shared_idf / union_idf
                # "ăn sáng" being part of "đi ăn sáng" is a strong hint
                if text in past or past in text:
                    similarity = min(1.0, similarity + 0.2)

            if is_learned:
                # Explicit user corrections carry strong weight so the app learns on the first fix
                weight = 2.6 if past == text else 2.2
            else:
                # A frequently reused description weighs up to twice a one-off entry
                weight = 1.0 + min(occurrences, 50) / 50.0

            base_score = similarity * weight

            # Description-specific rejection penalty: if the user rejected this exact (desc, category)
            if (past, category) in exact_negative or (text, category) in exact_negative:
                base_score *= 0.25
            elif not is_learned and (text, category) in exact_positive:
                base_score *= 1.35

            # Apply category-level user feedback adjustment (backwards-compatible)
            feedback_adj = 1.0
            if user_feedback and category in user_feedback:
                if user_feedback[category] == 1:  # accepted
                    feedback_adj = 1.2  # boost accepted categories
                elif user_feedback[category] == -1:  # rejected
                    feedback_adj = 0.8  # dampen rejected categories

            final_score = base_score * feedback_adj

            previous = best_by_category.get(category)
            if previous is None or final_score > previous['score']:
                best_by_category[category] = {
                    'score': final_score,
                    'similarity': similarity,
                    'matched_description': raw_desc,
                    'occurrences': occurrences,
                    'last_date': last_date,
                }

        if not best_by_category:
            empty['sample_size'] = len(rows)
            return empty

        ranked = sorted(best_by_category.items(), key=lambda item: item[1]['score'], reverse=True)
        best_category, best = ranked[0]
        runner_up_score = ranked[1][1]['score'] if len(ranked) > 1 else 0.0
        confidence = best['score'] / (best['score'] + runner_up_score) if (best['score'] + runner_up_score) else 0.0

        # Build top 3 suggestions
        suggestions = []
        for i, (cat, data) in enumerate(ranked[:3]):
            suggestions.append({
                'category': cat,
                'score': round(data['score'], 2),
                'similarity': round(data['similarity'], 4),
                'matched_description': data['matched_description'],
                'occurrences': data['occurrences'],
                'rank': i + 1
            })

        return {
            'categories': suggestions,
            'category': best_category,  # backwards compatible single-suggestion field
            'best_category': best_category,
            'confidence': round(confidence, 4),
            'score': round(best['score'], 2),
            'similarity': round(best['similarity'], 4),
            'matched_description': best['matched_description'],
            'sample_size': len(rows),
            'confident': best['similarity'] >= 0.35 and confidence >= 0.5
        }

    def record_category_feedback(self, description, category, accepted):
        """Record user feedback on a category suggestion.

        Args:
            description: The transaction description
            category: The suggested category
            accepted: True if user accepted, False if rejected
        """
        clean_desc = str(description or '').strip()
        clean_cat = str(category or '').strip()
        if not clean_desc or not clean_cat or clean_cat == self.TRANSFER_CATEGORY:
            return
        sign = 1 if accepted else -1
        now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        with self._conn() as conn:
            cursor = conn.cursor()
            # Normalize case-insensitive duplicates for the same (description, category)
            cursor.execute(
                'DELETE FROM category_feedback WHERE LOWER(description) = LOWER(?) AND category = ?',
                (clean_desc, clean_cat)
            )
            cursor.execute('''
                INSERT INTO category_feedback (description, category, acceptance, created_at)
                VALUES (?, ?, ?, ?)
            ''', (clean_desc, clean_cat, sign, now))
            conn.commit()

    def record_category_correction(self, description, chosen_category, rejected_categories=None):
        """Record that for `description`, the user chose `chosen_category` over `rejected_categories`."""
        clean_desc = str(description or '').strip()
        clean_chosen = str(chosen_category or '').strip()
        if not clean_desc or not clean_chosen or clean_chosen == self.TRANSFER_CATEGORY:
            return
        self.record_category_feedback(clean_desc, clean_chosen, accepted=True)
        for wrong in (rejected_categories or []):
            clean_wrong = str(wrong or '').strip()
            if clean_wrong and clean_wrong != clean_chosen and clean_wrong != self.TRANSFER_CATEGORY:
                self.record_category_feedback(clean_desc, clean_wrong, accepted=False)

    def get_category_feedback(self):
        """Get all category feedback records from the database.

        Returns a list of dicts with keys: description, category, acceptance, created_at
        acceptance: 1 for accepted, -1 for rejected
        """
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT description, category, acceptance, created_at FROM category_feedback ORDER BY created_at DESC')
            columns = [col[0] for col in cursor.description]
            return [dict(zip(columns, row)) for row in cursor.fetchall()]

    def get_category_feedback_summary(self):
        """Aggregate category feedback in SQL into category -> +1 / -1 / 0."""
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT category, SUM(acceptance) AS total
                FROM category_feedback
                WHERE category IS NOT NULL AND category <> ''
                GROUP BY category
            ''')
            result = {}
            for row in cursor.fetchall():
                total = int(row['total'] or 0)
                result[row['category']] = 1 if total > 0 else -1 if total < 0 else 0
            return result

    def filter_transactions_with_summary(self, limit=500, sort='date_desc', **filters):
        """Fetch filtered transactions and their aggregate summary on a single DB connection."""
        where, params = self._build_transaction_filter(**filters)
        order_by = self.SORT_OPTIONS.get(sort, self.SORT_OPTIONS['date_desc'])
        tx_query = f'SELECT * FROM transactions {where} ORDER BY {order_by}'
        tx_params = list(params)

        if limit is not None:
            try:
                limit = max(1, min(int(limit), 5000))
            except (TypeError, ValueError):
                limit = 500
            tx_query += ' LIMIT ?'
            tx_params.append(limit)

        expense_only = f"{where} {'AND' if where else 'WHERE'} type = 'expense'"

        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute(tx_query, tx_params)
            transactions = [
                Transaction(
                    id=row['id'],
                    amount=row['amount'],
                    category=row['category'],
                    type=row['type'],
                    description=row['description'],
                    date=row['date'],
                    asset_id=row['asset_id']
                )
                for row in cursor.fetchall()
            ]

            cursor.execute(f'''
                SELECT COUNT(*) AS tx_count,
                       SUM(CASE WHEN type = 'income' THEN amount ELSE 0 END) AS income,
                       SUM(CASE WHEN type = 'expense' THEN amount ELSE 0 END) AS expense,
                       SUM(CASE WHEN type = 'expense' THEN 1 ELSE 0 END) AS expense_count,
                       MIN(date) AS first_date,
                       MAX(date) AS last_date,
                       COUNT(DISTINCT substr(date, 1, 7)) AS month_count
                FROM transactions {where}
            ''', params)
            row = cursor.fetchone()

            income = float(row['income'] or 0.0)
            expense = float(row['expense'] or 0.0)
            expense_count = int(row['expense_count'] or 0)

            cursor.execute(f'''
                SELECT category, amount, date, description
                FROM transactions {expense_only}
                ORDER BY amount DESC
                LIMIT 1
            ''', params)
            biggest = cursor.fetchone()

            cursor.execute(f'''
                SELECT category, SUM(amount) AS total
                FROM transactions {expense_only}
                GROUP BY category
                ORDER BY total DESC
                LIMIT 1
            ''', params)
            top_category = cursor.fetchone()

        summary = {
            'tx_count': int(row['tx_count'] or 0),
            'income': income,
            'expense': expense,
            'net': income - expense,
            'expense_count': expense_count,
            'avg_expense': (expense / expense_count) if expense_count else 0.0,
            'first_date': row['first_date'],
            'last_date': row['last_date'],
            'month_count': int(row['month_count'] or 0),
            'top_category': {
                'category': top_category['category'],
                'total': float(top_category['total'] or 0.0)
            } if top_category else None,
            'biggest_expense': {
                'category': biggest['category'],
                'amount': float(biggest['amount'] or 0.0),
                'date': biggest['date'],
                'description': biggest['description'] or ''
            } if biggest else None
        }
        return transactions, summary

    # ========== Linked Transfers ==========
    def transfer(self, amount, source, target, description, date, kind):
        with self._conn() as conn:
            self._insert_transfer(conn.cursor(), amount, source, target, description, date, kind)
            conn.commit()

    def _insert_transfer(self, cursor, amount, source, target, description, date, kind='funds_movement'):
        amount = float(amount)
        if not math.isfinite(amount) or amount <= 0 or int(source) == int(target):
            raise ValueError('Số tiền phải dương và hai tài sản phải khác nhau')
        outflow = Transaction(amount, 'Transfer', 'expense', f'Transfer Out: {description}', date, int(source))
        inflow = Transaction(amount, 'Transfer', 'income', f'Transfer In: {description}', date, int(target))
        self._insert_transaction(cursor, outflow)
        self._insert_transaction(cursor, inflow)
        cursor.execute('''
            INSERT INTO transfers (outflow_tx_id, inflow_tx_id, kind, created_at)
            VALUES (?, ?, ?, ?)
        ''', (outflow.id, inflow.id, kind, datetime.now().strftime('%Y-%m-%d %H:%M:%S')))

    def get_transfer_by_tx_id(self, tx_id):
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT id, outflow_tx_id, inflow_tx_id, kind, created_at
                FROM transfers
                WHERE outflow_tx_id = ? OR inflow_tx_id = ?
                LIMIT 1
            ''', (tx_id, tx_id))
            row = cursor.fetchone()
            return dict(row) if row else None

    def delete_transfer_link(self, transfer_id):
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute('DELETE FROM transfers WHERE id = ?', (transfer_id,))
            conn.commit()
            return cursor.rowcount > 0

    # ========== Custom Categories ==========
    def get_categories(self):
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT id, name, type, icon, color, is_default
                FROM categories
                ORDER BY type ASC, is_default DESC, name ASC
            ''')
            return [dict(row) for row in cursor.fetchall()]

    def get_valid_category_names(self):
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT name FROM categories')
            names = {row['name'] for row in cursor.fetchall()}
            names.add(self.TRANSFER_CATEGORY)
            return names

    def add_category(self, name, tx_type='expense', icon='📦', color='#6366f1'):
        clean_name = str(name or '').strip()
        if not clean_name:
            raise ValueError('Tên danh mục không được để trống')
        if tx_type not in ('expense', 'income'):
            tx_type = 'expense'
        with self._conn() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute('''
                    INSERT INTO categories (name, type, icon, color, is_default)
                    VALUES (?, ?, ?, ?, 0)
                ''', (clean_name, tx_type, icon or '📦', color or '#6366f1'))
                conn.commit()
                return cursor.lastrowid
            except sqlite3.IntegrityError:
                raise ValueError(f'Danh mục "{clean_name}" đã tồn tại')

    def update_category(self, category_id, name=None, tx_type=None, icon=None, color=None):
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM categories WHERE id = ?', (category_id,))
            existing = cursor.fetchone()
            if not existing:
                return False
            new_name = str(name).strip() if name is not None and str(name).strip() else existing['name']
            new_type = tx_type if tx_type in ('expense', 'income') else existing['type']
            new_icon = icon if icon is not None else existing['icon']
            new_color = color if color is not None else existing['color']
            try:
                cursor.execute('''
                    UPDATE categories SET name = ?, type = ?, icon = ?, color = ? WHERE id = ?
                ''', (new_name, new_type, new_icon, new_color, category_id))
                if new_name != existing['name']:
                    cursor.execute('UPDATE transactions SET category = ? WHERE category = ?', (new_name, existing['name']))
                    cursor.execute('UPDATE budgets SET category = ? WHERE category = ?', (new_name, existing['name']))
                    cursor.execute('UPDATE rules SET set_category = ? WHERE set_category = ?', (new_name, existing['name']))
                conn.commit()
                return True
            except sqlite3.IntegrityError:
                raise ValueError(f'Danh mục "{new_name}" đã tồn tại')

    def delete_category(self, category_id):
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT name, is_default FROM categories WHERE id = ?', (category_id,))
            row = cursor.fetchone()
            if not row:
                return False
            if row['is_default']:
                raise ValueError('Không thể xóa danh mục mặc định')
            cursor.execute("UPDATE transactions SET category = 'Other' WHERE category = ?", (row['name'],))
            cursor.execute('DELETE FROM categories WHERE id = ?', (category_id,))
            conn.commit()
            return True

    # ========== Tags ==========
    def get_tags(self):
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                SELECT t.id, t.name, t.color, COUNT(tt.transaction_id) AS usage_count
                FROM tags t
                LEFT JOIN transaction_tags tt ON tt.tag_id = t.id
                GROUP BY t.id
                ORDER BY usage_count DESC, t.name ASC
            ''')
            return [dict(row) for row in cursor.fetchall()]

    def set_transaction_tags(self, tx_id, tag_names):
        with self._conn() as conn:
            tags = self._set_transaction_tags(conn.cursor(), tx_id, tag_names)
            conn.commit()
            return tags

    @staticmethod
    def _set_transaction_tags(cursor, tx_id, tag_names):
        clean_tags = []
        seen = set()
        for raw in (tag_names or []):
            name = str(raw).strip().lstrip('#')
            if name and name.lower() not in seen:
                seen.add(name.lower())
                clean_tags.append(name)

        cursor.execute('DELETE FROM transaction_tags WHERE transaction_id = ?', (tx_id,))
        for name in clean_tags:
            cursor.execute('INSERT OR IGNORE INTO tags (name) VALUES (?)', (name,))
            cursor.execute('SELECT id FROM tags WHERE name = ?', (name,))
            tag_id = cursor.fetchone()['id']
            cursor.execute(
                'INSERT OR IGNORE INTO transaction_tags (transaction_id, tag_id) VALUES (?, ?)',
                (tx_id, tag_id)
            )
        return clean_tags

    def add_tag_to_transactions(self, tx_ids, tag_name):
        name = str(tag_name or '').strip().lstrip('#')
        if not name or not tx_ids:
            return 0
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute('INSERT OR IGNORE INTO tags (name) VALUES (?)', (name,))
            cursor.execute('SELECT id FROM tags WHERE name = ?', (name,))
            tag_id = cursor.fetchone()['id']
            cursor.executemany(
                'INSERT OR IGNORE INTO transaction_tags (transaction_id, tag_id) VALUES (?, ?)',
                [(int(tid), tag_id) for tid in tx_ids]
            )
            conn.commit()
            return len(tx_ids)

    def get_tags_for_transactions(self, tx_ids):
        if not tx_ids:
            return {}
        placeholders = ', '.join('?' for _ in tx_ids)
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute(f'''
                SELECT tt.transaction_id, t.name
                FROM transaction_tags tt
                JOIN tags t ON t.id = tt.tag_id
                WHERE tt.transaction_id IN ({placeholders})
                ORDER BY t.name ASC
            ''', [int(tid) for tid in tx_ids])
            mapping = {}
            for row in cursor.fetchall():
                mapping.setdefault(row['transaction_id'], []).append(row['name'])
            return mapping

    # ========== Auto-Categorization Rules ==========
    def get_rules(self, enabled_only=False):
        with self._conn() as conn:
            cursor = conn.cursor()
            where = 'WHERE enabled = 1' if enabled_only else ''
            cursor.execute(f'''
                SELECT id, pattern, match_type, tx_type, set_category, add_tag, priority, enabled, created_at
                FROM rules
                {where}
                ORDER BY priority DESC, id ASC
            ''')
            return [dict(row) for row in cursor.fetchall()]

    def add_rule(self, pattern, set_category, match_type='contains', tx_type=None, add_tag=None, priority=10):
        clean_pattern = str(pattern or '').strip()
        clean_cat = str(set_category or '').strip()
        if not clean_pattern or not clean_cat:
            raise ValueError('Cần nhập từ khóa và danh mục đích')
        if match_type not in ('contains', 'starts_with', 'exact'):
            match_type = 'contains'
        if tx_type not in ('income', 'expense'):
            tx_type = None
        clean_tag = str(add_tag or '').strip().lstrip('#') or None
        now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO rules (pattern, match_type, tx_type, set_category, add_tag, priority, enabled, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 1, ?)
            ''', (clean_pattern, match_type, tx_type, clean_cat, clean_tag, int(priority or 10), now))
            conn.commit()
            return cursor.lastrowid

    def delete_rule(self, rule_id):
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute('DELETE FROM rules WHERE id = ?', (rule_id,))
            conn.commit()
            return cursor.rowcount > 0

    def toggle_rule(self, rule_id):
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute('UPDATE rules SET enabled = CASE WHEN enabled = 1 THEN 0 ELSE 1 END WHERE id = ?', (rule_id,))
            conn.commit()
            cursor.execute('SELECT enabled FROM rules WHERE id = ?', (rule_id,))
            row = cursor.fetchone()
            return bool(row['enabled']) if row else None

    # ========== Net Worth History & Bulk / Import Helpers ==========
    def get_net_worth_history(self, months=12):
        """Compute monthly Assets, Liabilities, and Net Worth over the last `months` months."""
        months = max(1, min(int(months or 12), 60))
        now = datetime.now()
        year, mon = now.year, now.month
        month_list = []
        for _ in range(months):
            month_list.append(f"{year:04d}-{mon:02d}")
            mon -= 1
            if mon == 0:
                mon = 12
                year -= 1
        month_list.reverse()  # oldest -> newest

        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT id, amount, COALESCE(classification, 'asset') AS classification FROM assets")
            assets = [dict(r) for r in cursor.fetchall()]

            if not assets:
                return {
                    'current': {'assets': 0.0, 'liabilities': 0.0, 'net_worth': 0.0},
                    'series': [{'month': m, 'assets': 0.0, 'liabilities': 0.0, 'net_worth': 0.0} for m in month_list]
                }

            earliest_next = self._month_bounds(month_list[0])[1]
            cursor.execute('''
                SELECT asset_id, substr(date, 1, 7) AS month,
                       SUM(CASE WHEN type = 'income' THEN amount ELSE -amount END) AS delta
                FROM transactions
                WHERE asset_id IS NOT NULL AND date >= ?
                GROUP BY asset_id, month
            ''', (earliest_next,))
            deltas_by_asset = {}
            for r in cursor.fetchall():
                deltas_by_asset.setdefault(r['asset_id'], {})[r['month']] = float(r['delta'] or 0.0)

        series = []
        for m in month_list:
            total_assets = 0.0
            total_liabilities = 0.0
            for a in assets:
                # Subtract changes strictly after month `m`
                adj = sum(d for dm, d in deltas_by_asset.get(a['id'], {}).items() if dm > m)
                bal = float(a['amount'] or 0.0) - adj
                if a['classification'] == 'liability':
                    total_liabilities += abs(bal)
                else:
                    total_assets += bal
            series.append({
                'month': m,
                'assets': round(total_assets, 2),
                'liabilities': round(total_liabilities, 2),
                'net_worth': round(total_assets - total_liabilities, 2)
            })

        return {
            'current': series[-1] if series else {'assets': 0.0, 'liabilities': 0.0, 'net_worth': 0.0},
            'series': series
        }

    def bulk_update_category(self, tx_ids, category):
        if not tx_ids or not category:
            return 0
        placeholders = ', '.join('?' for _ in tx_ids)
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute(
                f"UPDATE transactions SET category = ? WHERE id IN ({placeholders}) AND category <> ?",
                [category] + [int(tid) for tid in tx_ids] + [self.TRANSFER_CATEGORY]
            )
            conn.commit()
            return cursor.rowcount

    def get_existing_tx_signatures(self):
        """Return set of (YYYY-MM-DD, round(amount), lower_desc) for duplicate detection on CSV import."""
        with self._conn() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT substr(date, 1, 10) AS d, amount, LOWER(TRIM(COALESCE(description, ''))) AS desc FROM transactions")
            return {(row['d'], round(float(row['amount'] or 0.0)), row['desc']) for row in cursor.fetchall()}
