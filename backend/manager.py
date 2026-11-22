from .storage import Storage
from .models import Transaction, Budget
from .security import VaultSecurity, VaultSecurityError
from datetime import datetime
import csv
import io
import re

class FinanceManager:
    def __init__(self, db_path='money_tracker.db'):
        self.storage = Storage(db_path)

    def match_rule(self, description, tx_type=None, rules=None):
        """Return the highest-priority enabled rule matching description/type, or None."""
        desc = str(description or '').strip().lower()
        if not desc:
            return None
        active_rules = rules if rules is not None else self.storage.get_rules(enabled_only=True)
        for rule in active_rules:
            if rule.get('tx_type') and tx_type and rule['tx_type'] != tx_type:
                continue
            pat = str(rule.get('pattern') or '').strip().lower()
            if not pat:
                continue
            mtype = rule.get('match_type') or 'contains'
            matched = (
                (mtype == 'exact' and desc == pat)
                or (mtype == 'starts_with' and desc.startswith(pat))
                or (mtype == 'contains' and pat in desc)
            )
            if matched:
                return rule
        return None

    def add_transaction(self, amount, category, type, description, date=None, asset_id=None, tags=None):
        if not date:
            date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        matched_rule = self.match_rule(description, tx_type=type) if category != 'Transfer' else None
        effective_category = category
        if (not effective_category or effective_category == 'Auto') and matched_rule:
            effective_category = matched_rule['set_category']

        transaction = Transaction(
            amount=float(amount),
            category=effective_category,
            type=type,
            description=description,
            date=date,
            asset_id=asset_id
        )
        
        # Save transaction
        new_transaction = self.storage.add_transaction(transaction)

        # Attach explicit tags + any rule tag
        tag_list = list(tags) if tags else []
        if matched_rule and matched_rule.get('add_tag'):
            tag_list.append(matched_rule['add_tag'])
        if tag_list and new_transaction.id:
            self.storage.set_transaction_tags(new_transaction.id, tag_list)
        
        # If asset_id provided, update asset balance
        if asset_id:
            try:
                # Get current asset details directly by ID
                asset = self.storage.get_asset_by_id(int(asset_id))
                if not asset:
                    print(f"Warning: Asset {asset_id} not found, skipping balance update")
                    return new_transaction
                    
                if type == 'expense':
                    new_balance = asset['amount'] - transaction.amount
                else:  # income
                    new_balance = asset['amount'] + transaction.amount
                    
                # Update balance (preserving last_updated_month if exists)
                self.storage.update_asset_balance(asset['id'], new_balance, asset.get('last_updated_month'))
            except (KeyError, ValueError, TypeError) as e:
                print(f"Error updating asset balance for asset {asset_id}: {type(e).__name__}: {e}")
                # Don't fail the transaction, just log the error
            except Exception as e:
                print(f"Unexpected error updating asset balance: {type(e).__name__}: {e}")
                # Re-raise unexpected errors
                raise
                
        return new_transaction

    def transfer(self, amount, from_asset_id, to_asset_id, description, date=None, kind='funds_movement'):
        if not date:
            date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        # 1. Create Expense Transaction for source asset
        outflow = self.add_transaction(
            amount=amount,
            category="Transfer",
            type="expense",
            description=f"Transfer Out: {description}",
            date=date,
            asset_id=from_asset_id
        )
        
        # 2. Create Income Transaction for destination asset
        inflow = self.add_transaction(
            amount=amount,
            category="Transfer",
            type="income",
            description=f"Transfer In: {description}",
            date=date,
            asset_id=to_asset_id
        )

        # 3. Link both legs atomically in transfers table
        if outflow.id and inflow.id:
            self.storage.add_transfer_link(outflow.id, inflow.id, kind=kind)
        
        return True

    def get_recent_transactions(self, month=None):
        if month:
            return self.storage.get_transactions_by_month(month)
        return self.storage.get_transactions()

    def get_balance(self, month=None):
        return self.storage.get_balance(month)

    def get_all_time_stats(self):
        return self.storage.get_all_time_stats()

    # Credentials Vault management
    def _normalize_vault_value(self, value):
        if value is None:
            return ''
        return str(value).strip()

    def _mask_password(self, plain_password):
        if not plain_password:
            return ''
        return '•' * min(max(len(plain_password), 8), 16)

    def get_vault_credentials(self):
        records = self.storage.get_credentials()
        security = VaultSecurity()
        result = []

        for record in records:
            decrypted = security.decrypt_secret(record['encrypted_password'])
            result.append({
                'id': record['id'],
                'service_name': record['service_name'],
                'account_username': record['account_username'],
                'website': record['website'] or '',
                'notes': record['notes'] or '',
                'password_mask': self._mask_password(decrypted),
                'created_at': record['created_at'],
                'updated_at': record['updated_at']
            })

        return result

    def create_vault_credential(self, service_name, account_username, password, notes=None, website=None):
        normalized_service = self._normalize_vault_value(service_name)
        normalized_username = self._normalize_vault_value(account_username)
        normalized_password = self._normalize_vault_value(password)

        if not normalized_service:
            raise ValueError('Thiếu tên dịch vụ')
        if not normalized_username:
            raise ValueError('Thiếu tên tài khoản')
        if not normalized_password:
            raise ValueError('Thiếu mật khẩu')

        encrypted_password = VaultSecurity().encrypt_secret(normalized_password)
        return self.storage.add_credential(
            service_name=normalized_service,
            account_username=normalized_username,
            encrypted_password=encrypted_password,
            notes=self._normalize_vault_value(notes) or None,
            website=self._normalize_vault_value(website) or None
        )

    def update_vault_credential(self, credential_id, service_name, account_username, password=None, notes=None, website=None):
        normalized_service = self._normalize_vault_value(service_name)
        normalized_username = self._normalize_vault_value(account_username)

        if not normalized_service:
            raise ValueError('Thiếu tên dịch vụ')
        if not normalized_username:
            raise ValueError('Thiếu tên tài khoản')

        encrypted_password = None
        if password is not None and str(password).strip() != '':
            encrypted_password = VaultSecurity().encrypt_secret(str(password).strip())

        updated = self.storage.update_credential(
            credential_id=credential_id,
            service_name=normalized_service,
            account_username=normalized_username,
            encrypted_password=encrypted_password,
            notes=self._normalize_vault_value(notes) or None,
            website=self._normalize_vault_value(website) or None
        )

        if not updated:
            raise ValueError('Không tìm thấy bản ghi vault')
        return True

    def delete_vault_credential(self, credential_id):
        deleted = self.storage.delete_credential(credential_id)
        if not deleted:
            raise ValueError('Không tìm thấy bản ghi vault')
        return True

    def reveal_vault_password(self, credential_id):
        record = self.storage.get_credential_by_id(credential_id)
        if not record:
            raise ValueError('Không tìm thấy bản ghi vault')

        password = VaultSecurity().decrypt_secret(record['encrypted_password'])
        return {
            'id': record['id'],
            'password': password
        }

    def _delete_single_transaction(self, transaction_id):
        transaction = self.storage.get_transaction(transaction_id)
        if transaction and transaction.asset_id:
            try:
                asset = self.storage.get_asset_by_id(int(transaction.asset_id))
                if asset:
                    if transaction.type == 'expense':
                        new_balance = asset['amount'] + transaction.amount
                    else:
                        new_balance = asset['amount'] - transaction.amount
                    self.storage.update_asset_balance(asset['id'], new_balance, asset.get('last_updated_month'))
            except (KeyError, ValueError, TypeError) as e:
                print(f"Error reversing asset balance for asset {transaction.asset_id}: {type(e).__name__}: {e}")
            except Exception as e:
                print(f"Unexpected error reversing asset balance: {type(e).__name__}: {e}")
                raise
        return self.storage.delete_transaction(transaction_id)

    def delete_transaction(self, transaction_id):
        # If this transaction is part of a linked transfer, atomically delete both legs
        link = self.storage.get_transfer_by_tx_id(transaction_id)
        if link:
            self.storage.delete_transfer_link(link['id'])
            other_id = link['inflow_tx_id'] if link['outflow_tx_id'] == transaction_id else link['outflow_tx_id']
            self._delete_single_transaction(transaction_id)
            if other_id and other_id != transaction_id:
                self._delete_single_transaction(other_id)
            return True
        return self._delete_single_transaction(transaction_id)

    def update_transaction(self, transaction_id, amount, category, type, description, date, tags=None):
        """Update transaction and properly handle asset balance changes (and linked transfers)"""
        if not date:
            date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        # 1. Get old transaction details BEFORE update
        old_transaction = self.storage.get_transaction(transaction_id)
        if not old_transaction:
            raise ValueError(f"Transaction {transaction_id} not found")
        
        # 2. Update the transaction in database
        new_amount = float(amount)
        self.storage.update_transaction(transaction_id, new_amount, category, type, description, date)

        if tags is not None:
            self.storage.set_transaction_tags(transaction_id, tags)
        
        # 3. Apply net asset balance delta in a single read + write
        if old_transaction.asset_id:
            try:
                asset = self.storage.get_asset_by_id(int(old_transaction.asset_id))
                if asset:
                    old_delta = -old_transaction.amount if old_transaction.type == 'expense' else old_transaction.amount
                    new_delta = -new_amount if type == 'expense' else new_amount
                    net_change = new_delta - old_delta
                    if net_change != 0:
                        new_balance = asset['amount'] + net_change
                        self.storage.update_asset_balance(asset['id'], new_balance, asset.get('last_updated_month'))
            except Exception as e:
                print(f"Error: Failed to apply new asset balance: {e}")
                raise

        # 4. If linked transfer, keep the paired leg's amount & date synchronized
        link = self.storage.get_transfer_by_tx_id(transaction_id)
        if link:
            other_id = link['inflow_tx_id'] if link['outflow_tx_id'] == transaction_id else link['outflow_tx_id']
            other_tx = self.storage.get_transaction(other_id) if other_id else None
            if other_tx and (other_tx.amount != new_amount or other_tx.date != date):
                self.storage.update_transaction(other_id, new_amount, other_tx.category, other_tx.type, other_tx.description, date)
                if other_tx.asset_id:
                    other_asset = self.storage.get_asset_by_id(int(other_tx.asset_id))
                    if other_asset:
                        old_d = -other_tx.amount if other_tx.type == 'expense' else other_tx.amount
                        new_d = -new_amount if other_tx.type == 'expense' else new_amount
                        if new_d != old_d:
                            self.storage.update_asset_balance(other_asset['id'], other_asset['amount'] + (new_d - old_d), other_asset.get('last_updated_month'))
        
        return True

    # Budget management
    def set_budget(self, category, monthly_limit, month=None):
        """Set or update budget for a category in a specific month"""
        if month is None:
            month = datetime.now().strftime("%Y-%m")
        budget = Budget(
            category=category,
            monthly_limit=float(monthly_limit),
            month=month
        )
        return self.storage.add_budget(budget)

    def get_budgets(self, month=None):
        """Get all budgets for a specific month (defaults to current month)"""
        if month is None:
            month = datetime.now().strftime("%Y-%m")
        return self.storage.get_budgets(month)

    def delete_budget(self, category, month=None):
        """Delete budget for a category in a specific month"""
        if month is None:
            month = datetime.now().strftime("%Y-%m")
        return self.storage.delete_budget(category, month)

    def adjust_budget(self, category, amount, month=None):
        """Adjust (increase/decrease) budget for a category"""
        if month is None:
            month = datetime.now().strftime("%Y-%m")
        
        budgets = self.storage.get_budgets(month)
        current_budget = next((b for b in budgets if b.category.lower() == category.lower()), None)
        
        if current_budget:
            new_limit = max(0, current_budget.monthly_limit + amount)
        else:
            # If no budget exists, treat adjustment as setting a new one (starting from 0)
            new_limit = max(0, amount)
            
        return self.set_budget(category, new_limit, month)

    def get_budget_status(self, month=None):
        """Get budget status with spending vs limits and warning levels"""
        if month is None:
            month = datetime.now().strftime("%Y-%m")
        
        budgets = self.storage.get_budgets(month)
        spending = self.storage.get_spending_by_category(month)
        
        status = []
        for budget in budgets:
            spent = spending.get(budget.category, 0.0)
            percentage = (spent / budget.monthly_limit * 100) if budget.monthly_limit > 0 else 0
            
            # Determine warning level
            if percentage >= 100:
                level = 'danger'
            elif percentage >= 80:
                level = 'warning'
            else:
                level = 'safe'
            
            status.append({
                'category': budget.category,
                'limit': budget.monthly_limit,
                'spent': spent,
                'remaining': budget.monthly_limit - spent,
                'percentage': percentage,
                'level': level
            })
        
        return status

    # Reporting
    def get_monthly_report(self, month=None):
        """Get comprehensive monthly report with Savings Rate, MoM deltas, and 6-month Cash Flow"""
        if month is None:
            month = datetime.now().strftime("%Y-%m")
        
        summary = self.storage.get_monthly_summary(month)
        spending_by_category = self.storage.get_spending_by_category(month)
        transactions = self.storage.get_transactions_by_month(month)

        income = float(summary.get('income') or 0.0)
        expense = float(summary.get('expense') or 0.0)
        savings_rate = ((income - expense) / income * 100.0) if income > 0 else 0.0
        summary['savings_rate'] = round(savings_rate, 1)

        # Previous month MoM comparison
        year, mon = map(int, month.split('-'))
        prev_year, prev_mon = (year - 1, 12) if mon == 1 else (year, mon - 1)
        prev_month = f"{prev_year:04d}-{prev_mon:02d}"
        prev_summary = self.storage.get_monthly_summary(prev_month)
        prev_inc = float(prev_summary.get('income') or 0.0)
        prev_exp = float(prev_summary.get('expense') or 0.0)
        comparison = {
            'previous_month': prev_month,
            'previous_income': prev_inc,
            'previous_expense': prev_exp,
            'previous_net': float(prev_summary.get('net') or 0.0),
            'income_change_pct': round(((income - prev_inc) / prev_inc * 100.0), 1) if prev_inc > 0 else None,
            'expense_change_pct': round(((expense - prev_exp) / prev_exp * 100.0), 1) if prev_exp > 0 else None,
            'net_change': (income - expense) - float(prev_summary.get('net') or 0.0)
        }

        # 6-month cash flow series ending at `month`
        cf_months = []
        cy, cm = year, mon
        for _ in range(6):
            cf_months.append(f"{cy:04d}-{cm:02d}")
            cm -= 1
            if cm == 0:
                cm = 12
                cy -= 1
        cf_months.reverse()
        totals_map = {r['month']: r for r in self.storage.get_monthly_totals(limit=36)}
        cash_flow = []
        for m in cf_months:
            row = totals_map.get(m) or {}
            inc_m = float(row.get('income') or 0.0)
            exp_m = float(row.get('expense') or 0.0)
            cash_flow.append({
                'month': m,
                'income': inc_m,
                'expense': exp_m,
                'net': inc_m - exp_m,
                'savings_rate': round(((inc_m - exp_m) / inc_m * 100.0), 1) if inc_m > 0 else 0.0
            })
        
        return {
            'month': month,
            'summary': summary,
            'comparison': comparison,
            'cash_flow': cash_flow,
            'spending_by_category': spending_by_category,
            'transactions': [t.__dict__ for t in transactions]
        }

    def save_diary(self, date, content, title=None):
        return self.storage.save_diary(date, content, title)

    def get_diary(self, date):
        return self.storage.get_diary(date)

    def get_diary_history(self):
        return self.storage.get_diary_history()

    def get_assets(self, month=None):
        assets = self.storage.get_assets()
        
        if month and assets:
            # Batch-fetch adjustments after `month` in a single query instead of N+1
            adjustments = self.storage.get_asset_balance_adjustments_after(month)
            for asset in assets:
                adjustment = adjustments.get(asset['id'], 0.0)
                # Balance(Month) = CurrentBalance - ChangesMadeAfterMonth
                asset['amount'] = asset['amount'] - adjustment
                
        return assets

    def withdraw_asset(self, asset_id, target_asset_id, amount=None, description=None, date=None):
        """Withdraw/Maturity: Move money from one asset back to another (e.g. Bank)"""
        if not date:
            date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        # 1. Get source asset directly by ID
        source_asset = self.storage.get_asset_by_id(int(asset_id))
        if not source_asset:
            raise ValueError(f"Source asset {asset_id} not found")
        
        if amount is None:
            amount = source_asset['amount']
            
        if not description:
            description = f"Withdrawal from {source_asset['name']}"
            
        # 2. Perform Transfer
        # This will create two transactions and update both balances
        self.transfer(amount, asset_id, target_asset_id, description, date)
        
        return True

    def get_goals(self, year):
        """Get all goals for a year with real-time calculated progress for auto-types."""
        goals = self.storage.get_goals(year)
        if not goals:
            return goals

        auto_types = {g['goal_type'] for g in goals if g['goal_type'] in ('savings', 'income', 'expense_limit')}
        if auto_types:
            calculations = self.storage.get_goal_calculations_for_year(year, needed_types=auto_types)
            for goal in goals:
                calc_val = calculations.get(goal['goal_type'])
                if calc_val is not None:
                    goal['current_amount'] = calc_val
                
        return goals

    def check_recurring_contributions(self, real_current_month):
        """
        Check and process auto-contributions for the given month (YYYY-MM).
        Only triggers if last_updated_month < real_current_month.
        """
        assets = self.storage.get_assets()
        any_processed = False
        for asset in assets:
            if asset.get('auto_contribution', 0) > 0:
                last_month = asset['last_updated_month']
                
                # If never updated or older than real current month
                if not last_month or last_month < real_current_month:
                    # Perform Contribution
                    print(f"Processing recurring contribution for {asset['name']} in {real_current_month}")
                    
                    # 1. Add Transaction (Linked to asset)
                    # NOTE: add_transaction() already updates asset balance when asset_id is provided
                    self.add_transaction(
                        amount=asset['auto_contribution'],
                        category="Savings",
                        type="expense",
                        description=f"Auto-deposit to {asset['name']}",
                        date=f"{real_current_month}-01 00:00:01",
                        asset_id=asset['id']
                    )
                    
                    # 2. Update last_updated_month only (balance already updated by add_transaction)
                    updated_asset = self.storage.get_asset_by_id(asset['id'])
                    if updated_asset:
                        self.storage.update_asset_balance(asset['id'], updated_asset['amount'], real_current_month)
                    any_processed = True
        return any_processed

    def get_available_months(self):
        return self.storage.get_available_months()

    # ---------- Smart filtering & spending insights ----------
    def suggest_category(self, description, tx_type=None, user_feedback=None):
        """Suggest the most likely category for a description using past transactions."""
        return self.storage.suggest_category(
            description, tx_type=tx_type, user_feedback=user_feedback
        )

    def filter_transactions(self, limit=500, sort='date_desc', **filters):
        """Filtered transactions + aggregate summary for the smart filter panel"""
        transactions, summary = self.storage.filter_transactions_with_summary(
            limit=limit, sort=sort, **filters
        )
        tx_ids = [t.id for t in transactions if t.id is not None]
        tags_map = self.storage.get_tags_for_transactions(tx_ids) if tx_ids else {}
        serialized = []
        for t in transactions:
            d = vars(t).copy()
            d['tags'] = tags_map.get(t.id, [])
            serialized.append(d)
        return {
            'transactions': serialized,
            'summary': summary,
            'sort': sort,
            'limit': limit
        }

    # ---------- Net Worth, Rules, Bulk Actions & CSV Import ----------
    def get_net_worth_history(self, months=12):
        return self.storage.get_net_worth_history(months=months)

    def apply_rules_to_history(self):
        """Retroactively apply enabled rules to existing non-transfer transactions."""
        rules = self.storage.get_rules(enabled_only=True)
        if not rules:
            return {'updated': 0, 'tagged': 0}

        txs = self.storage.get_transactions()
        updated = 0
        tagged = 0
        for tx in txs:
            if tx.category == self.storage.TRANSFER_CATEGORY:
                continue
            rule = self.match_rule(tx.description, tx_type=tx.type, rules=rules)
            if not rule:
                continue
            if rule['set_category'] and tx.category != rule['set_category']:
                self.storage.update_transaction(tx.id, tx.amount, rule['set_category'], tx.type, tx.description, tx.date)
                updated += 1
            if rule.get('add_tag'):
                self.storage.add_tag_to_transactions([tx.id], rule['add_tag'])
                tagged += 1
        return {'updated': updated, 'tagged': tagged}

    def bulk_update_transactions(self, tx_ids, category=None, add_tag=None):
        clean_ids = [int(i) for i in (tx_ids or []) if str(i).isdigit()]
        if not clean_ids:
            return {'updated': 0, 'tagged': 0}
        updated = self.storage.bulk_update_category(clean_ids, category) if category else 0
        tagged = self.storage.add_tag_to_transactions(clean_ids, add_tag) if add_tag else 0
        return {'updated': updated, 'tagged': tagged}

    def bulk_delete_transactions(self, tx_ids):
        clean_ids = [int(i) for i in (tx_ids or []) if str(i).isdigit()]
        deleted = 0
        for tid in clean_ids:
            if self.storage.get_transaction(tid):
                self.delete_transaction(tid)
                deleted += 1
        return {'deleted': deleted}

    @staticmethod
    def _parse_csv_amount(raw):
        s = str(raw or '').strip()
        if not s:
            return None
        s = re.sub(r'[₫đVNDvnd\s]', '', s)
        # Handle negative signs or accounting parentheses "(50,000)"
        neg = False
        if s.startswith('(') and s.endswith(')'):
            neg = True
            s = s[1:-1]
        elif s.startswith('-'):
            neg = True
            s = s[1:]
        elif s.startswith('+'):
            s = s[1:]
        # Decide thousands vs decimal separator
        if ',' in s and '.' in s:
            if s.rfind(',') > s.rfind('.'):
                s = s.replace('.', '').replace(',', '.')
            else:
                s = s.replace(',', '')
        elif s.count('.') > 1:
            s = s.replace('.', '')
        elif s.count(',') > 1:
            s = s.replace(',', '')
        elif '.' in s and len(s.split('.')[-1]) == 3:
            s = s.replace('.', '')
        elif ',' in s and len(s.split(',')[-1]) == 3:
            s = s.replace(',', '')
        else:
            s = s.replace(',', '.')
        try:
            val = float(s)
            return -val if neg else val
        except ValueError:
            return None

    @staticmethod
    def _parse_csv_date(raw):
        s = str(raw or '').strip()
        if not s:
            return datetime.now().strftime('%Y-%m-%d 12:00:00')
        for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%Y-%m-%d', '%d/%m/%Y %H:%M:%S', '%d/%m/%Y %H:%M', '%d/%m/%Y', '%d-%m-%Y', '%m/%d/%Y'):
            try:
                dt = datetime.strptime(s[:19], fmt)
                return dt.strftime('%Y-%m-%d %H:%M:%S')
            except ValueError:
                continue
        if re.match(r'^\d{4}-\d{2}-\d{2}', s):
            return s[:10] + ' 12:00:00'
        return datetime.now().strftime('%Y-%m-%d 12:00:00')

    def preview_csv_import(self, csv_text, mapping=None):
        """Parse a bank/export CSV, auto-detect columns, apply rules, and flag duplicates."""
        text = str(csv_text or '').lstrip('\ufeff')
        if not text.strip():
            raise ValueError('File CSV trống')

        sample = text[:2048]
        delimiter = ';' if sample.count(';') > sample.count(',') else ','
        reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
        headers = [h.strip() for h in (reader.fieldnames or []) if h]
        if not headers:
            raise ValueError('Không đọc được tiêu đề cột của file CSV')

        mapping = mapping or {}
        def pick_col(explicit, candidates):
            if explicit and explicit in headers:
                return explicit
            for h in headers:
                hl = h.lower()
                if any(c in hl for c in candidates):
                    return h
            return None

        col_date = pick_col(mapping.get('date'), ['date', 'ngày', 'ngay', 'time', 'thời gian'])
        col_amount = pick_col(mapping.get('amount'), ['amount', 'số tiền', 'so tien', 'tiền', 'debit', 'value'])
        col_desc = pick_col(mapping.get('description'), ['description', 'mô tả', 'mo ta', 'nội dung', 'noi dung', 'memo', 'note', 'diễn giải'])
        col_cat = pick_col(mapping.get('category'), ['category', 'danh mục', 'danh muc'])
        col_type = pick_col(mapping.get('type'), ['type', 'loại', 'loai'])

        existing_sigs = self.storage.get_existing_tx_signatures()
        rules = self.storage.get_rules(enabled_only=True)
        valid_cats = self.storage.get_valid_category_names()

        rows = []
        for idx, raw_row in enumerate(reader):
            if idx >= 1000:
                break
            row = {k.strip(): v for k, v in raw_row.items() if k}
            raw_amt = self._parse_csv_amount(row.get(col_amount)) if col_amount else None
            if raw_amt is None or raw_amt == 0:
                continue

            date_str = self._parse_csv_date(row.get(col_date)) if col_date else datetime.now().strftime('%Y-%m-%d 12:00:00')
            desc = str(row.get(col_desc) or '').strip() if col_desc else ''

            raw_type = str(row.get(col_type) or '').strip().lower() if col_type else ''
            if raw_type in ('income', 'thu', 'credit', '+'):
                tx_type = 'income'
            elif raw_type in ('expense', 'chi', 'debit', '-'):
                tx_type = 'expense'
            else:
                tx_type = 'income' if raw_amt > 0 and str(row.get(col_amount) or '').strip().startswith('+') else ('expense' if raw_amt < 0 else 'expense')
            amount = abs(raw_amt)

            # Determine category: CSV column -> Rule -> Default 'Other'
            csv_cat = str(row.get(col_cat) or '').strip() if col_cat else ''
            rule = self.match_rule(desc, tx_type=tx_type, rules=rules)
            if rule:
                category = rule['set_category']
                tag = rule.get('add_tag')
            elif csv_cat and csv_cat in valid_cats:
                category = csv_cat
                tag = None
            else:
                category = 'Other Income' if tx_type == 'income' else 'Other'
                tag = None

            sig = (date_str[:10], round(amount), desc.lower())
            is_duplicate = sig in existing_sigs

            rows.append({
                'date': date_str,
                'amount': amount,
                'type': tx_type,
                'category': category,
                'description': desc,
                'tag': tag,
                'is_duplicate': is_duplicate
            })

        return {
            'headers': headers,
            'detected_mapping': {
                'date': col_date,
                'amount': col_amount,
                'description': col_desc,
                'category': col_cat,
                'type': col_type
            },
            'rows': rows,
            'total_rows': len(rows),
            'duplicate_count': sum(1 for r in rows if r['is_duplicate'])
        }

    def commit_csv_import(self, rows, asset_id=None):
        imported = 0
        for r in (rows or []):
            amt = float(r.get('amount') or 0)
            if amt <= 0:
                continue
            tx_type = r.get('type') if r.get('type') in ('income', 'expense') else 'expense'
            cat = str(r.get('category') or ('Other Income' if tx_type == 'income' else 'Other')).strip()
            desc = str(r.get('description') or '').strip()
            date_str = r.get('date') or datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            tags = [r['tag']] if r.get('tag') else None
            self.add_transaction(
                amount=amt,
                category=cat,
                type=tx_type,
                description=desc,
                date=date_str,
                asset_id=asset_id,
                tags=tags
            )
            imported += 1
        return {'imported': imported}

    def get_transactions_for_export(self, sort='date_desc', **filters):
        """Every transaction matching the filters, as model objects (for CSV export)"""
        return self.storage.filter_transactions(limit=None, sort=sort, **filters)

    def get_spending_insights(self, months=24):
        """Rank the most recent months by spending so the heaviest month is obvious"""
        try:
            months = max(1, min(int(months), 120))
        except (TypeError, ValueError):
            months = 24

        totals = self.storage.get_monthly_totals(limit=months)
        top_categories = self.storage.get_top_expense_category_by_month()

        ranking = []
        for row in totals:
            month = row['month']
            income = float(row['income'] or 0.0)
            expense = float(row['expense'] or 0.0)
            top = top_categories.get(month) or {}
            ranking.append({
                'month': month,
                'income': income,
                'expense': expense,
                'net': income - expense,
                'tx_count': int(row['tx_count'] or 0),
                'top_category': top.get('category'),
                'top_category_amount': float(top.get('total') or 0.0)
            })

        spent_months = [r for r in ranking if r['expense'] > 0]
        total_expense = sum(r['expense'] for r in spent_months)
        average = (total_expense / len(spent_months)) if spent_months else 0.0

        # Heaviest spending month first -> answers "which month did I spend the most?"
        by_expense = sorted(spent_months, key=lambda r: r['expense'], reverse=True)
        for item in by_expense:
            item['diff_from_avg'] = item['expense'] - average
            item['percent_of_avg'] = (item['expense'] / average * 100) if average else 0.0

        return {
            'months_considered': len(ranking),
            'months_with_spending': len(spent_months),
            'total_expense': total_expense,
            'average_expense': average,
            'ranking': ranking,        # newest month first
            'by_expense': by_expense,  # heaviest month first
            'top_month': by_expense[0] if by_expense else None,
            'lowest_month': by_expense[-1] if by_expense else None
        }



