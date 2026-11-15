from flask import Flask, render_template, request, jsonify, Response
from flask_socketio import SocketIO, emit
import csv
import io
from money_tracker.backend.manager import FinanceManager
from money_tracker.backend.security import VaultSecurityError
import os
import subprocess
import json
from datetime import datetime
import sys
import threading

app = Flask(__name__)
socketio = SocketIO(app, cors_allowed_origins="*")

# Pick up template edits without a restart (keeps HTML/JS in sync while developing)
app.config['TEMPLATES_AUTO_RELOAD'] = True
app.jinja_env.auto_reload = True

_STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static')


def _asset_version():
    """Cache-busting token for CSS/JS, derived from the newest file modification time"""
    latest = 0.0
    for relative in ('css/style.css', 'js/script.js'):
        try:
            latest = max(latest, os.path.getmtime(os.path.join(_STATIC_DIR, relative)))
        except OSError:
            continue
    return str(int(latest))


@app.context_processor
def inject_asset_version():
    """Let templates append ?v=<mtime> so updated assets are never served from a stale cache"""
    return {'asset_version': _asset_version()}


@app.after_request
def cache_static_assets(response):
    """Let the browser cache CSS/JS so reloads are instant (skipped while debugging)"""
    if not app.debug and request.path.startswith('/static/'):
        response.headers['Cache-Control'] = 'public, max-age=86400'
    return response

# Determine database path: works for both dev (.py) and frozen (.exe)
if getattr(sys, 'frozen', False):
    # Running as PyInstaller .exe — DB sits next to the .exe
    root_dir = os.path.dirname(sys.executable)
else:
    # Running as .py script — DB sits at project root
    root_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

manager = FinanceManager(db_path=os.path.join(root_dir, 'money_tracker.db'))

# Cache for recurring contribution check with thread-safety
_last_contribution_check = None
_contribution_lock = threading.Lock()

def check_and_process_contributions():
    """Check and process recurring contributions only once per day (thread-safe)"""
    global _last_contribution_check
    current_date = datetime.now().strftime("%Y-%m-%d")
    
    if _last_contribution_check != current_date:
        with _contribution_lock:
            # Double-check after acquiring lock
            if _last_contribution_check != current_date:
                current_month = datetime.now().strftime("%Y-%m")
                manager.check_recurring_contributions(current_month)
                _last_contribution_check = current_date

@app.route('/')
def index():
    # User request: "Total Balance" should show only specific month usage (Net Income)
    current_month = datetime.now().strftime("%Y-%m")
    
    # Auto-process recurring savings (cached to run only once per day)
    check_and_process_contributions()

    # Calculate monthly net income
    balance = manager.get_balance(current_month)
    
    # User request: Chart and List should also show only specific month usage
    transactions = manager.get_recent_transactions(current_month)
    
    return render_template('index.html', balance=balance, transactions=transactions)

@app.route('/reports')
def reports():
    return render_template('reports.html')


@app.route('/add', methods=['POST'])
def add_transaction():
    data = request.json
    
    # Input validation
    try:
        # Validate required fields
        if not data.get('amount') or not data.get('category') or not data.get('type'):
            return jsonify({'success': False, 'error': 'Thiếu thông tin bắt buộc'}), 400
        
        # Validate amount
        amount = float(data['amount'])
        if amount <= 0:
            return jsonify({'success': False, 'error': 'Số tiền phải lớn hơn 0'}), 400
        
        # Validate type
        tx_type = data['type']
        if tx_type not in ['income', 'expense']:
            return jsonify({'success': False, 'error': 'Loại phải là "income" hoặc "expense"'}), 400
        
        # Validate category
        valid_categories = ['Food', 'Rent', 'Utilities', 'Transport', 'Groceries', 'Shopping', 
                          'Entertainment', 'Travel', 'Health', 'Salary', 'Bonus', 'Investment', 
                          'Other Income', 'Other', 'Savings']
        category = data['category']
        if category not in valid_categories:
            return jsonify({'success': False, 'error': f'Danh mục không hợp lệ: {category}'}), 400
        
        # Validate asset_id if provided
        asset_id = data.get('asset_id')
        if asset_id is not None and asset_id != '':
            try:
                asset_id = int(asset_id)
            except (ValueError, TypeError):
                return jsonify({'success': False, 'error': 'Mã tài sản không hợp lệ'}), 400
        else:
            asset_id = None
        
        manager.add_transaction(
            amount=amount,
            category=category,
            type=tx_type,
            description=data.get('description', ''),
            date=data.get('date'),
            asset_id=asset_id
        )
        socketio.emit('data_updated', {'type': 'transaction', 'action': 'add'})
        return jsonify({'success': True}), 201
        
    except ValueError as e:
        return jsonify({'success': False, 'error': f'Dữ liệu không hợp lệ: {str(e)}'}), 400
    except KeyError as e:
        return jsonify({'success': False, 'error': f'Thiếu trường dữ liệu: {str(e)}'}), 400
    except Exception as e:
        print(f"Unexpected error in add_transaction: {type(e).__name__}: {e}")
        return jsonify({'success': False, 'error': 'Lỗi máy chủ nội bộ'}), 500

@app.route('/delete/<int:transaction_id>', methods=['DELETE'])
def delete_transaction(transaction_id):
    try:
        manager.delete_transaction(transaction_id)
        socketio.emit('data_updated', {'type': 'transaction', 'action': 'delete'})
        return jsonify({'success': True})
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 404
    except Exception as e:
        print(f"Unexpected error in delete_transaction: {type(e).__name__}: {e}")
        return jsonify({'success': False, 'error': 'Lỗi máy chủ nội bộ'}), 500

@app.route('/update/<int:transaction_id>', methods=['PUT'])
def update_transaction(transaction_id):
    data = request.json
    
    # Input validation
    try:
        # Validate required fields
        if not data.get('amount') or not data.get('category') or not data.get('type') or not data.get('date'):
            return jsonify({'success': False, 'error': 'Thiếu thông tin bắt buộc'}), 400
        
        # Validate amount
        amount = float(data['amount'])
        if amount <= 0:
            return jsonify({'success': False, 'error': 'Số tiền phải lớn hơn 0'}), 400
        
        # Validate type
        tx_type = data['type']
        if tx_type not in ['income', 'expense']:
            return jsonify({'success': False, 'error': 'Loại phải là "income" hoặc "expense"'}), 400
        
        # Validate category
        valid_categories = ['Food', 'Rent', 'Utilities', 'Transport', 'Groceries', 'Shopping', 
                          'Entertainment', 'Travel', 'Health', 'Salary', 'Bonus', 'Investment', 
                          'Other Income', 'Other', 'Savings']
        category = data['category']
        if category not in valid_categories:
            return jsonify({'success': False, 'error': f'Danh mục không hợp lệ: {category}'}), 400
        
        manager.update_transaction(
            transaction_id=transaction_id,
            amount=amount,
            category=category,
            type=tx_type,
            description=data.get('description', ''),
            date=data['date']
        )
        socketio.emit('data_updated', {'type': 'transaction', 'action': 'update'})
        return jsonify({'success': True})
        
    except ValueError as e:
        return jsonify({'success': False, 'error': f'Dữ liệu không hợp lệ: {str(e)}'}), 400
    except KeyError as e:
        return jsonify({'success': False, 'error': f'Thiếu trường dữ liệu: {str(e)}'}), 400
    except Exception as e:
        print(f"Unexpected error in update_transaction: {type(e).__name__}: {e}")
        return jsonify({'success': False, 'error': 'Lỗi máy chủ nội bộ'}), 500

@app.route('/api/data')
def get_data():
    # Use standard month if not provided
    month = request.args.get('month') # Format: YYYY-MM
    current_month = datetime.now().strftime("%Y-%m")
    effective_month = month if month else current_month
    
    # Auto-process recurring savings (cached to run only once per day)
    check_and_process_contributions()
    
    # Return data for selected month (plus the month list, so the page needs one less request)
    balance = manager.get_balance(effective_month)
    transactions = manager.get_recent_transactions(effective_month)
    all_time = manager.get_all_time_stats()
    return jsonify({
        'month': effective_month,
        'balance': balance,
        'transactions': [vars(t) for t in transactions],
        'all_time': all_time,
        'available_months': manager.get_available_months()
    })

@app.route('/api/available-months')
def get_available_months():
    months = manager.get_available_months()
    return jsonify(months)

@app.route('/export')
def export_data():
    """Download transactions as an Excel-friendly CSV.

    Accepts the same filters as /api/transactions/filter, so the file matches what
    the user sees on screen. With no filter params it exports the whole history.
    """
    try:
        filters = _parse_transaction_filters()
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400

    transactions = manager.get_transactions_for_export(**filters)

    # Generate CSV
    def generate():
        # Excel needs BOM to recognize UTF-8
        yield '\ufeff'
        
        data = io.StringIO()
        w = csv.writer(data)
        
        # Header
        w.writerow(('ID', 'Date', 'Category', 'Type', 'Amount', 'Description'))
        yield data.getvalue()
        data.seek(0)
        data.truncate(0)
        
        # Rows
        for t in transactions:
            w.writerow((
                t.id,
                f"\t{t.date}", # Prepend tab to force text display in Excel (prevents #######)
                t.category,
                t.type,
                t.amount,
                t.description or '' 
            ))
            yield data.getvalue()
            data.seek(0)
            data.truncate(0)

    # Return as stream
    response = Response(generate(), mimetype='text/csv')
    filename = _export_filename(filters)
    response.headers.set("Content-Disposition", "attachment", filename=filename)
    return response


# Vault endpoints
@app.route('/api/vault', methods=['GET'])
def get_vault_entries():
    try:
        return jsonify({'success': True, 'data': manager.get_vault_credentials()})
    except VaultSecurityError as e:
        return jsonify({'success': False, 'error': str(e)}), 500
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/vault', methods=['POST'])
def create_vault_entry():
    data = request.json or {}
    try:
        credential_id = manager.create_vault_credential(
            service_name=data.get('service_name'),
            account_username=data.get('account_username'),
            password=data.get('password'),
            notes=data.get('notes'),
            website=data.get('website')
        )
        socketio.emit('data_updated', {'type': 'vault', 'action': 'create'})
        return jsonify({'success': True, 'id': credential_id}), 201
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    except VaultSecurityError as e:
        return jsonify({'success': False, 'error': str(e)}), 500
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/vault/<int:credential_id>', methods=['PUT'])
def update_vault_entry(credential_id):
    data = request.json or {}
    try:
        manager.update_vault_credential(
            credential_id=credential_id,
            service_name=data.get('service_name'),
            account_username=data.get('account_username'),
            password=data.get('password'),
            notes=data.get('notes'),
            website=data.get('website')
        )
        socketio.emit('data_updated', {'type': 'vault', 'action': 'update'})
        return jsonify({'success': True})
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    except VaultSecurityError as e:
        return jsonify({'success': False, 'error': str(e)}), 500
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/vault/<int:credential_id>', methods=['DELETE'])
def delete_vault_entry(credential_id):
    try:
        manager.delete_vault_credential(credential_id)
        socketio.emit('data_updated', {'type': 'vault', 'action': 'delete'})
        return jsonify({'success': True})
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 404
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/vault/<int:credential_id>/reveal', methods=['POST'])
def reveal_vault_entry_password(credential_id):
    try:
        result = manager.reveal_vault_password(credential_id)
        return jsonify({'success': True, 'data': result})
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 404
    except VaultSecurityError as e:
        return jsonify({'success': False, 'error': str(e)}), 500
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

def _parse_amount(value):
    """Safely parse an optional numeric query parameter (VND amounts)"""
    if value in (None, ''):
        return None
    try:
        return float(str(value).replace(',', '').replace(' ', ''))
    except (TypeError, ValueError):
        return None


def _parse_transaction_filters():
    """Read the smart-filter query params shared by the filter API and the CSV export"""
    start_date = request.args.get('from')
    end_date = request.args.get('to')

    # Accept both full dates (YYYY-MM-DD) and months (YYYY-MM)
    if start_date and len(start_date) == 7:
        start_date = f"{start_date}-01"
    if end_date and len(end_date) == 7:
        end_date = f"{end_date}-31"

    return {
        'start_date': start_date,
        'end_date': end_date,
        'months': [m for m in request.args.getlist('month') if m],
        'tx_type': request.args.get('type'),
        'category': request.args.get('category'),
        'min_amount': _parse_amount(request.args.get('min')),
        'max_amount': _parse_amount(request.args.get('max')),
        'keyword': request.args.get('q') or None
    }


def _export_filename(filters):
    """File name that reflects the exported range/filters (single month keeps the old name)"""
    months = sorted(filters.get('months') or [])
    if len(months) == 1:
        parts = [months[0]]
    elif months:
        parts = [f"{months[0]}_to_{months[-1]}"]
    else:
        start = (filters.get('start_date') or '')[:7]
        end = (filters.get('end_date') or '')[:7]
        if start and end and start == end:
            parts = [start]
        elif start or end:
            parts = [f"{start or 'begin'}_to_{end or 'now'}"]
        else:
            parts = ['all']

    if filters.get('tx_type'):
        parts.append(filters['tx_type'])
    if filters.get('category'):
        parts.append(str(filters['category']).replace(' ', '_'))
    if filters.get('keyword'):
        parts.append('search')
    if filters.get('min_amount') is not None or filters.get('max_amount') is not None:
        parts.append('amount')

    return 'transactions_' + '_'.join(parts) + '.csv'


@app.route('/api/transactions/filter')
def filter_transactions():
    """Smart transaction filter: month range, type, category, amount, keyword, sorting"""
    try:
        result = manager.filter_transactions(
            limit=request.args.get('limit', 500, type=int) or 500,
            sort=request.args.get('sort', 'date_desc'),
            **_parse_transaction_filters()
        )
        return jsonify({'success': True, **result})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/suggest-category')
def suggest_category():
    """Suggest categories for a description, learned from past transactions"""
    try:
        q = request.args.get('q', '')
        tx_type = request.args.get('type')
        
        # Load user feedback from database for learning
        user_feedback = {}
        try:
            totals = {}
            for row in manager.storage.get_category_feedback():
                category = row.get('category')
                if not category:
                    continue
                totals[category] = totals.get(category, 0) + int(row.get('acceptance') or 0)
            # Collapse history into a single accepted (+1) / rejected (-1) signal per category
            user_feedback = {
                category: (1 if total > 0 else -1 if total < 0 else 0)
                for category, total in totals.items()
            }
        except Exception:
            user_feedback = {}
        
        result = manager.suggest_category(
            q,
            tx_type=tx_type,
            user_feedback=user_feedback if user_feedback else None
        )
        return jsonify({'success': True, **result})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/category-feedback', methods=['POST'])
def category_feedback():
    """Record user accept/reject feedback on a category suggestion.
    
    Expected JSON: {description: '...', category: '...', accepted: true|false}
    """
    try:
        data = request.get_json()
        if not data:
            return jsonify({'success': False, 'error': 'No data provided'}), 400
        
        description = (data.get('description') or '').strip()
        category = (data.get('category') or '').strip()
        accepted = bool(data.get('accepted', False))

        if not description or not category:
            return jsonify({
                'success': False,
                'error': 'description and category are required'
            }), 400

        manager.storage.record_category_feedback(description, category, accepted)
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/spending-insights')
def spending_insights():
    """Monthly spending ranking - shows which month was spent the most"""
    try:
        months = request.args.get('months', 24, type=int)
        return jsonify({'success': True, **manager.get_spending_insights(months)})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

# Budget endpoints
@app.route('/api/budget', methods=['POST'])
def set_budget():
    data = request.json
    try:
        adjustment = data.get('adjustment')
        amount = data['monthly_limit']
        category = data['category']
        month = data.get('month')
        
        if adjustment == 'increase':
            manager.adjust_budget(category, amount, month)
        elif adjustment == 'decrease':
            manager.adjust_budget(category, -amount, month)
        else:
            manager.set_budget(
                category=category,
                monthly_limit=amount,
                month=month
            )
        socketio.emit('data_updated', {'type': 'budget', 'action': 'set'})
        return jsonify({'success': True}), 201
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 400

@app.route('/api/budget')
def get_budgets():
    try:
        month = request.args.get('month')
        budgets = manager.get_budgets(month)
        return jsonify([vars(b) for b in budgets])
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/budget/<category>', methods=['DELETE'])
def delete_budget(category):
    try:
        month = request.args.get('month')
        manager.delete_budget(category, month)
        socketio.emit('data_updated', {'type': 'budget', 'action': 'delete'})
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 400

@app.route('/api/budget-status')
def get_budget_status():
    try:
        month = request.args.get('month')
        status = manager.get_budget_status(month)
        return jsonify(status)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# Report endpoints
@app.route('/api/monthly-report')
def get_monthly_report():
    try:
        month = request.args.get('month')
        report = manager.get_monthly_report(month)
        return jsonify(report)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# Diary endpoints
@app.route('/api/diary', methods=['GET'])
def get_diary():
    try:
        date = request.args.get('date')
        if not date:
            return jsonify({'error': 'Chưa chọn ngày'}), 400
        result = manager.get_diary(date)
        return jsonify(result) # result is {'content': ..., 'title': ...}
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/diary', methods=['POST'])
def save_diary():
    try:
        data = request.json
        date = data.get('date')
        content = data.get('content')
        title = data.get('title')
        if not date:
            return jsonify({'error': 'Chưa chọn ngày'}), 400
        manager.save_diary(date, content, title)
        socketio.emit('data_updated', {'type': 'diary', 'date': date})
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/diary/history', methods=['GET'])
def get_diary_history():
    try:
        history = manager.get_diary_history()
        return jsonify({'history': history})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/assets', methods=['GET', 'POST'])
def handle_assets():
    if request.method == 'GET':
        try:
            month = request.args.get('month')
            assets = manager.get_assets(month)
            return jsonify(assets)
        except Exception as e:
            return jsonify({'error': str(e)}), 500
    
    # POST - Create new asset
    data = request.json
    try:
        # 1. Create the asset
        new_id = manager.storage.add_asset(
            name=data['name'],
            type=data['type'],
            amount=data.get('amount', 0),
            interest_rate=data.get('interest_rate', 0),
            term_months=data.get('term_months', 0),
            start_date=data.get('start_date'),
            end_date=data.get('end_date'),
            auto_contribution=data.get('auto_contribution', 0),
            last_updated_month=data.get('last_updated_month'),
            units=data.get('units', 0),
            purchase_price=data.get('purchase_price', 0),
            current_nav=data.get('current_nav', 0)
        )
        
        if not new_id:
            return jsonify({'success': False, 'error': 'Tên tài sản đã tồn tại'}), 400

        # 2. Deduct from source asset if provided
        source_id = data.get('source_asset_id')
        if source_id and data.get('amount'):
            try:
                manager.transfer(
                    amount=float(data['amount']),
                    from_asset_id=source_id,
                    to_asset_id=new_id,
                    description=f"Initial funding for {data['name']}",
                    date=data.get('start_date') or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                )
            except Exception as e:
                print(f"Warning: Failed to process initial funding transaction: {e}")
        
        socketio.emit('data_updated', {'type': 'asset', 'action': 'add'})
        return jsonify({'success': True, 'id': new_id})
        
    except Exception as e:
        print(f"Error creating asset: {e}")
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/assets/withdraw', methods=['POST'])
def withdraw_asset():
    data = request.json
    try:
        asset_id = data.get('asset_id')
        target_id = data.get('target_asset_id')
        amount = data.get('amount')
        
        if not asset_id or not target_id:
            return jsonify({'success': False, 'error': 'Thiếu mã tài sản nguồn hoặc đích'}), 400
            
        success = manager.withdraw_asset(
            asset_id=asset_id,
            target_asset_id=target_id,
            amount=float(amount) if amount else None
        )
        
        if success:
            socketio.emit('data_updated', {'type': 'asset', 'action': 'withdraw'})
            socketio.emit('data_updated', {'type': 'transaction', 'action': 'add'})
            return jsonify({'success': True})
        return jsonify({'success': False, 'error': 'Withdrawal failed'}), 400
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/assets/<int:asset_id>', methods=['PUT', 'DELETE'])
def handle_asset_item(asset_id):
    if request.method == 'DELETE':
        success = manager.storage.delete_asset(asset_id)
        if success:
            socketio.emit('data_updated', {'type': 'asset', 'action': 'delete'})
        return jsonify({'success': success})
    
    # PUT - Update asset
    data = request.json
    try:
        success = manager.storage.update_asset(
            asset_id=asset_id,
            name=data['name'],
            type=data['type'],
            amount=data.get('amount', 0),
            interest_rate=data.get('interest_rate', 0),
            term_months=data.get('term_months', 0),
            start_date=data.get('start_date'),
            end_date=data.get('end_date'),
            auto_contribution=data.get('auto_contribution', 0),
            last_updated_month=data.get('last_updated_month'),
            units=data.get('units', 0),
            purchase_price=data.get('purchase_price', 0),
            current_nav=data.get('current_nav', 0)
        )
        if success:
            socketio.emit('data_updated', {'type': 'asset', 'action': 'update'})
            return jsonify({'success': True})
        else:
            return jsonify({'success': False, 'error': 'Cập nhật thất bại'}), 400
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500
        
@app.route('/api/backup')
def backup_database():
    try:
        db_path = os.path.join(root_dir, 'money_tracker.db')
        with open(db_path, 'rb') as f:
            data = f.read()
        return Response(
            data,
            mimetype="application/x-sqlite3",
            headers={"Content-disposition": "attachment; filename=money_tracker_backup.db"}
        )
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/ag-quota')
def ag_quota_dashboard():
    return render_template('ag_quota.html')

@app.route('/api/ag-quota')
def get_ag_quota_data():
    try:
        # Path to the ag-quota binary
        base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        exe_path = os.path.join(base_dir, 'anti-gravity-quota', 'ag-quota.exe')
        
        # Run the command with --all and --json flags
        # Use shell=True on Windows to avoid some path issues, but direct list is safer if exe_path is correct.
        # Ensure we capture stderr to debug.
        result = subprocess.run(
            [exe_path, 'quota', '--all', '--json'], 
            capture_output=True, 
            text=True, 
            cwd=os.path.dirname(exe_path),
            encoding='utf-8', # Force utf-8
            errors='replace'
        )
        
        if result.returncode != 0:
            return jsonify({'error': f"Command failed: {result.stderr}"}), 500
            
        # Parse the NDJSON output (multiple JSON objects, one per line or concatenated)
        output = result.stdout.strip()
        data = []
        if output:
            # Attempt to split by closing brace + newline or just sequential parsing if possible
            # Simple approach: split by lines, try parse each.
            # If formatted with newlines (pretty printed?), this might be harder.
            # The CLI output shown in tool use seems to be pretty-printed.
            # Use a regex or simple decoder to handle concatenated JSONs.
            
            # Since the CLI output shown was pretty-printed, we can't just split by line.
            # We will use raw string manipulation to find separate json objects.
            # Or better, we can assume the CLI outputs valid separate JSONs.
            decoder = json.JSONDecoder()
            pos = 0
            while pos < len(output):
                try:
                    obj, idx = decoder.raw_decode(output[pos:])
                    data.append(obj)
                    pos += idx
                    # Skip whitespace
                    while pos < len(output) and output[pos].isspace():
                        pos += 1
                except json.JSONDecodeError:
                    break
                    
        return jsonify(data)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/add-account', methods=['POST'])
def add_account():
    try:
        base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        exe_path = os.path.join(base_dir, 'anti-gravity-quota', 'ag-quota.exe')
        
        # Start the login process. Since it interacts with the browser, we start it detached?
        # No, 'login' command blocks until success. We want to wait for it so the UI knows when it's done.
        # But requests have timeout. 
        # For now, we'll run it synchronously. The user has to click "Login" in browser quickly.
        
        result = subprocess.run(
            [exe_path, 'login'],
            capture_output=True,
            text=True,
            cwd=os.path.dirname(exe_path)
        )
        
        if result.returncode != 0:
             return jsonify({'success': False, 'error': result.stderr}), 500
             
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

# ========== Financial Goals endpoints ==========
@app.route('/api/goals', methods=['GET'])
def get_goals():
    try:
        year = request.args.get('year', datetime.now().year, type=int)
        goals = manager.get_goals(year)
        return jsonify(goals)
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/goals', methods=['POST'])
def create_goal():
    data = request.json
    try:
        title = data.get('title')
        target_amount = data.get('target_amount')
        goal_type = data.get('goal_type', 'custom')
        year = data.get('year', datetime.now().year)
        icon = data.get('icon', '🎯')
        color = data.get('color', '#6366f1')
        notes = data.get('notes')

        if not title:
            return jsonify({'success': False, 'error': 'Thiếu tiêu đề mục tiêu'}), 400

        goal_id = manager.storage.add_goal(title, target_amount, goal_type, year, icon, color, notes)
        socketio.emit('data_updated', {'type': 'goal', 'action': 'add'})
        return jsonify({'success': True, 'id': goal_id}), 201
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/goals/<int:goal_id>', methods=['PUT'])
def update_goal(goal_id):
    data = request.json
    try:
        success = manager.storage.update_goal(
            goal_id,
            title=data.get('title'),
            target_amount=data.get('target_amount'),
            current_amount=data.get('current_amount'),
            goal_type=data.get('goal_type'),
            icon=data.get('icon'),
            color=data.get('color'),
            notes=data.get('notes')
        )
        if success:
            socketio.emit('data_updated', {'type': 'goal', 'action': 'update'})
            return jsonify({'success': True})
        return jsonify({'success': False, 'error': 'Không tìm thấy mục tiêu'}), 404
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/goals/<int:goal_id>', methods=['DELETE'])
def delete_goal(goal_id):
    try:
        success = manager.storage.delete_goal(goal_id)
        if success:
            socketio.emit('data_updated', {'type': 'goal', 'action': 'delete'})
            return jsonify({'success': True})
        return jsonify({'success': False, 'error': 'Không tìm thấy mục tiêu'}), 404
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/goals/<int:goal_id>/progress', methods=['PATCH'])
def update_goal_progress(goal_id):
    data = request.json
    try:
        current_amount = data.get('current_amount')
        if current_amount is None:
            return jsonify({'success': False, 'error': 'Thiếu số tiền hiện tại'}), 400
        success = manager.storage.update_goal_progress(goal_id, current_amount)
        if success:
            socketio.emit('data_updated', {'type': 'goal', 'action': 'progress'})
            return jsonify({'success': True})
        return jsonify({'success': False, 'error': 'Không tìm thấy mục tiêu'}), 404
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/goals/<int:goal_id>/toggle', methods=['PATCH'])
def toggle_goal_completed(goal_id):
    try:
        new_state = manager.storage.toggle_goal_completed(goal_id)
        if new_state is not None:
            socketio.emit('data_updated', {'type': 'goal', 'action': 'toggle'})
            return jsonify({'success': True, 'is_completed': new_state})
        return jsonify({'success': False, 'error': 'Không tìm thấy mục tiêu'}), 404
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)
