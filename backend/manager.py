from .storage import Storage
from .models import Transaction, Budget
from .security import VaultSecurity, VaultSecurityError
from datetime import datetime

class FinanceManager:
    def __init__(self, db_path='money_tracker.db'):
        self.storage = Storage(db_path)

    def add_transaction(self, amount, category, type, description, date=None, asset_id=None):
        if not date:
            date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        transaction = Transaction(
            amount=float(amount),
            category=category,
            type=type,
            description=description,
            date=date,
            asset_id=asset_id
        )
        
        # Save transaction
        new_transaction = self.storage.add_transaction(transaction)
        
        # If asset_id provided, update asset balance
        if asset_id:
            try:
                # Get current asset details
                asset = next((a for a in self.storage.get_assets() if str(a['id']) == str(asset_id)), None)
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

    def transfer(self, amount, from_asset_id, to_asset_id, description, date=None):
        if not date:
            date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        # 1. Create Expense Transaction for source asset
        self.add_transaction(
            amount=amount,
            category="Transfer",
            type="expense",
            description=f"Transfer Out: {description}",
            date=date,
            asset_id=from_asset_id
        )
        
        # 2. Create Income Transaction for destination asset
        self.add_transaction(
            amount=amount,
            category="Transfer",
            type="income",
            description=f"Transfer In: {description}",
            date=date,
            asset_id=to_asset_id
        )
        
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

    def delete_transaction(self, transaction_id):
        # 1. Fetch transaction details before deletion
        transaction = self.storage.get_transaction(transaction_id)
        
        if transaction and transaction.asset_id:
            try:
                # 2. Get current asset details
                asset = next((a for a in self.storage.get_assets() if str(a['id']) == str(transaction.asset_id)), None)
                if not asset:
                    print(f"Warning: Asset {transaction.asset_id} not found during deletion, skipping balance reversal")
                else:
                    # 3. Reverse the amount
                    if transaction.type == 'expense':
                        # If it was an expense, refund it
                        new_balance = asset['amount'] + transaction.amount
                    else:
                        # If it was income, remove it
                        new_balance = asset['amount'] - transaction.amount
                    
                    self.storage.update_asset_balance(asset['id'], new_balance, asset.get('last_updated_month'))
            except (KeyError, ValueError, TypeError) as e:
                print(f"Error reversing asset balance for asset {transaction.asset_id}: {type(e).__name__}: {e}")
            except Exception as e:
                print(f"Unexpected error reversing asset balance: {type(e).__name__}: {e}")
                raise

        # 4. Perform deletion
        return self.storage.delete_transaction(transaction_id)

    def update_transaction(self, transaction_id, amount, category, type, description, date):
        """Update transaction and properly handle asset balance changes"""
        if not date:
            date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        # 1. Get old transaction details BEFORE update
        old_transaction = self.storage.get_transaction(transaction_id)
        if not old_transaction:
            raise ValueError(f"Transaction {transaction_id} not found")
        
        # 2. Reverse old asset impact if it had an asset
        if old_transaction.asset_id:
            try:
                asset = next((a for a in self.storage.get_assets() if str(a['id']) == str(old_transaction.asset_id)), None)
                if asset:
                    # Reverse the old transaction's effect
                    if old_transaction.type == 'expense':
                        # Refund the expense
                        reversed_balance = asset['amount'] + old_transaction.amount
                    else:  # income
                        # Remove the income
                        reversed_balance = asset['amount'] - old_transaction.amount
                    
                    self.storage.update_asset_balance(asset['id'], reversed_balance, asset.get('last_updated_month'))
            except Exception as e:
                # Log but don't fail - we'll still update the transaction
                print(f"Warning: Failed to reverse old asset balance: {e}")
        
        # 3. Update the transaction in database
        self.storage.update_transaction(transaction_id, amount, category, type, description, date)
        
        # 4. Apply new asset impact (using the SAME asset_id as before)
        # Note: Currently we don't support changing asset_id during edit
        if old_transaction.asset_id:
            try:
                asset = next((a for a in self.storage.get_assets() if str(a['id']) == str(old_transaction.asset_id)), None)
                if asset:
                    # Apply the new transaction's effect
                    if type == 'expense':
                        new_balance = asset['amount'] - float(amount)
                    else:  # income
                        new_balance = asset['amount'] + float(amount)
                    
                    self.storage.update_asset_balance(asset['id'], new_balance, asset.get('last_updated_month'))
            except Exception as e:
                # This is more critical - we should log and potentially rollback
                print(f"Error: Failed to apply new asset balance: {e}")
                # Consider rolling back the transaction update here
                raise
        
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
        """Get comprehensive monthly report"""
        if month is None:
            month = datetime.now().strftime("%Y-%m")
        
        summary = self.storage.get_monthly_summary(month)
        spending_by_category = self.storage.get_spending_by_category(month)
        transactions = self.storage.get_transactions_by_month(month)
        
        return {
            'month': month,
            'summary': summary,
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
        
        if month:
            # If a month is provided, calculate the balance as of the end of that month
            for asset in assets:
                adjustment = self.storage.get_asset_balance_adjustment_after(asset['id'], month)
                # Balance(Month) = CurrentBalance - ChangesMadeAfterMonth
                asset['amount'] = asset['amount'] - adjustment
                
        return assets

    def withdraw_asset(self, asset_id, target_asset_id, amount=None, description=None, date=None):
        """Withdraw/Maturity: Move money from one asset back to another (e.g. Bank)"""
        if not date:
            date = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        # 1. Get source asset
        source_asset = next((a for a in self.storage.get_assets() if str(a['id']) == str(asset_id)), None)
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
        
        # Overlay calculated progress for specific goal types
        for goal in goals:
            calc_val = self.storage.get_goal_calculation(goal['goal_type'], year)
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
                    updated_asset = next((a for a in self.storage.get_assets() if a['id'] == asset['id']), None)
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
        transactions = self.storage.filter_transactions(limit=limit, sort=sort, **filters)
        summary = self.storage.get_filter_summary(**filters)
        return {
            'transactions': [vars(t) for t in transactions],
            'summary': summary,
            'sort': sort,
            'limit': limit
        }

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



