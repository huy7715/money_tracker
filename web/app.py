from flask import Flask, render_template, request, jsonify, Response, send_file, session, redirect, url_for
from flask_socketio import SocketIO
from itsdangerous import BadData, URLSafeTimedSerializer
from werkzeug.middleware.proxy_fix import ProxyFix
import csv
import gzip
import hashlib
import hmac
import io
import os
import secrets
import socket
import json
import time
from datetime import datetime, timedelta
import sys
import threading

# Support running both as `money_tracker.web.app` and as standalone cloned repo (e.g. Render/PythonAnywhere)
_PKG_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_PARENT_ROOT = os.path.dirname(_PKG_ROOT)
for _p in (_PARENT_ROOT, _PKG_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

try:
    from money_tracker.backend.manager import FinanceManager
    from money_tracker.backend.security import VaultSecurityError
    from money_tracker.backend import food_places
except ImportError:
    from backend.manager import FinanceManager
    from backend.security import VaultSecurityError
    from backend import food_places

try:
    from dotenv import load_dotenv
except ImportError:  # optional: real environment variables still work without it
    load_dotenv = None

app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
socketio = SocketIO(app, cors_allowed_origins="*")

# Pick up template edits without a restart (keeps HTML/JS in sync while developing)
app.config['TEMPLATES_AUTO_RELOAD'] = True
app.jinja_env.auto_reload = True

_STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static')


def _asset_version():
    """Cache-busting token for CSS/JS, derived from the newest file modification time"""
    latest = 0.0
    for relative in ('css/style.css', 'js/script.js', 'js/features.js'):
        try:
            latest = max(latest, os.path.getmtime(os.path.join(_STATIC_DIR, relative)))
        except OSError:
            continue
    return str(int(latest))


@app.context_processor
def inject_asset_version():
    """Let templates append ?v=<mtime> so updated assets are never served from a stale cache"""
    return {'asset_version': _asset_version()}


_COMPRESSIBLE_MIMETYPES = (
    'application/json',
    'application/javascript',
    'text/javascript',
    'text/html',
    'text/css',
    'text/plain',
    'image/svg+xml',
)


@app.after_request
def optimize_response(response):
    """Add static cache headers and gzip-compress compressible responses."""
    if not app.debug and request.path.startswith('/static/'):
        response.headers['Cache-Control'] = 'public, max-age=86400'

    if (
        response.status_code == 200
        and not response.direct_passthrough
        and 'Content-Encoding' not in response.headers
        and 'gzip' in (request.headers.get('Accept-Encoding') or '').lower()
        and response.mimetype in _COMPRESSIBLE_MIMETYPES
    ):
        body = response.get_data()
        if len(body) >= 1024:
            compressed = gzip.compress(body, compresslevel=6)
            if len(compressed) < len(body):
                response.set_data(compressed)
                response.headers['Content-Encoding'] = 'gzip'
                response.headers['Content-Length'] = str(len(compressed))
                response.vary.add('Accept-Encoding')
    return response

# Determine database path: works for both dev (.py) and frozen (.exe)
if getattr(sys, 'frozen', False):
    # Running as PyInstaller .exe — DB sits next to the .exe
    root_dir = os.path.dirname(sys.executable)
else:
    # Running as .py script — DB sits at project root
    root_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Load API keys / secrets (APP_PASSWORD, APP_SECRET_KEY, VAULT_ENCRYPTION_KEY, ...) from .env
if load_dotenv is not None:
    for _env_dir in (root_dir, os.path.dirname(os.path.dirname(os.path.abspath(__file__)))):
        load_dotenv(os.path.join(_env_dir, '.env'))

# Session & Cloud Auth Configuration (active automatically whenever APP_PASSWORD is set)
_env_secret = (os.getenv('APP_SECRET_KEY') or '').strip()
if _env_secret:
    app.secret_key = _env_secret
elif (os.getenv('APP_PASSWORD') or '').strip():
    # Stable secret derived from APP_PASSWORD + root_dir so 30-day sessions survive restarts
    app.secret_key = hashlib.sha256(f"mt:{os.getenv('APP_PASSWORD')}:{root_dir}".encode('utf-8')).hexdigest()
else:
    app.secret_key = secrets.token_hex(32)

app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=30)
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'

_LOGIN_FAILURES = {}  # ip -> (count, blocked_until_ts)
_LOGIN_LOCK = threading.Lock()
_PUBLIC_PATHS = ('/login', '/logout', '/manifest.json', '/sw.js', '/health')


def _get_app_password():
    return (os.getenv('APP_PASSWORD') or '').strip()


def _is_auth_enabled():
    return bool(_get_app_password())


@app.context_processor
def inject_auth_state():
    # DISABLE_REALTIME=1 skips the Socket.IO client: on single-worker WSGI hosts
    # (e.g. PythonAnywhere free) long-polling would block the only worker.
    realtime = (os.getenv('DISABLE_REALTIME') or '').strip().lower() not in ('1', 'true', 'yes')
    return {'auth_enabled': _is_auth_enabled(), 'realtime_enabled': realtime}


@app.before_request
def require_login_when_configured():
    if not _is_auth_enabled():
        return None
    path = request.path or '/'
    if path.startswith('/static/') or path in _PUBLIC_PATHS:
        return None
    if session.get('mt_authenticated') is True:
        return None
    if path.startswith('/api/') or request.method != 'GET':
        return jsonify({'success': False, 'error': 'Vui lòng đăng nhập'}), 401
    return redirect(url_for('login_page', next=request.full_path.rstrip('?')))


@socketio.on('connect')
def _socketio_auth_check():
    if _is_auth_enabled() and session.get('mt_authenticated') is not True:
        return False


@app.route('/health')
def health_check():
    return jsonify({'ok': True})


@app.route('/login', methods=['GET', 'POST'])
def login_page():
    if not _is_auth_enabled():
        return redirect('/')

    next_url = request.values.get('next') or '/'
    if not next_url.startswith('/') or next_url.startswith('//'):
        next_url = '/'

    if request.method == 'GET':
        if session.get('mt_authenticated') is True:
            return redirect(next_url)
        return render_template('login.html', error=None, next_url=next_url)

    client_ip = request.remote_addr or 'unknown'
    now = time.time()
    with _LOGIN_LOCK:
        count, blocked_until = _LOGIN_FAILURES.get(client_ip, (0, 0.0))
        if now < blocked_until:
            wait_s = int(blocked_until - now) + 1
            return render_template('login.html', error=f'Thử sai quá nhiều lần. Vui lòng đợi {wait_s} giây.', next_url=next_url), 429

    submitted = (request.form.get('password') or '').strip()
    expected = _get_app_password()
    if hmac.compare_digest(submitted, expected):
        with _LOGIN_LOCK:
            _LOGIN_FAILURES.pop(client_ip, None)
        session['mt_authenticated'] = True
        session.permanent = bool(request.form.get('remember'))
        return redirect(next_url)

    with _LOGIN_LOCK:
        count, _ = _LOGIN_FAILURES.get(client_ip, (0, 0.0))
        count += 1
        blocked_until = (now + 60.0) if count >= 5 else 0.0
        if count >= 5:
            count = 0
        _LOGIN_FAILURES[client_ip] = (count, blocked_until)

    return render_template('login.html', error='Mật khẩu / mã PIN không đúng.', next_url=next_url), 401


@app.route('/logout')
def logout_page():
    session.clear()
    return redirect(url_for('login_page') if _is_auth_enabled() else '/')


_custom_db_path = (os.getenv('MONEY_TRACKER_DB_PATH') or '').strip()
if _custom_db_path:
    os.makedirs(os.path.dirname(os.path.abspath(_custom_db_path)), exist_ok=True)
    _db_path = _custom_db_path
else:
    _db_path = os.path.join(root_dir, 'money_tracker.db')

manager = FinanceManager(db_path=_db_path)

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

    # Fetch transactions once and derive monthly net balance in memory
    transactions = manager.get_recent_transactions(current_month)
    balance = sum(t.amount if t.type == 'income' else -t.amount for t in transactions)
    
    food_default = (os.getenv('FOOD_SEARCH_DEFAULT_ADDRESS') or '').strip()
    return render_template('index.html', balance=balance, transactions=transactions,
                           food_default_area=food_default.partition(',')[2].strip())


@app.post('/api/nearby-food')
def nearby_food():
    api_key = (os.getenv('GOOGLE_PLACES_API_KEY') or '').strip()
    if not api_key:
        return jsonify(error='Chưa cấu hình Google Places API key. Bạn vẫn có thể mở Google Maps.'), 503

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error='Dữ liệu tìm kiếm không hợp lệ.'), 400

    dish = data.get('dish', 'Quán ăn')
    address = data.get('address', '')
    radius = data.get('radius_km', 4)
    max_price = data.get('max_price')
    coordinates = data.get('coordinates')
    if (not isinstance(dish, str) or not 1 <= len(dish.strip()) <= 80
            or not isinstance(address, str) or len(address) > 160
            or type(radius) not in (int, float) or not 1 <= radius <= 10
            or (max_price is not None and (type(max_price) is not int or not 1 <= max_price <= 10000000))):
        return jsonify(error='Kiểm tra lại món ăn, bán kính hoặc giá tối đa.'), 400
    if coordinates is not None:
        if not isinstance(coordinates, dict):
            return jsonify(error='Tọa độ không hợp lệ.'), 400
        lat, lon = coordinates.get('latitude'), coordinates.get('longitude')
        if (type(lat) not in (int, float) or not -90 <= lat <= 90
                or type(lon) not in (int, float) or not -180 <= lon <= 180):
            return jsonify(error='Tọa độ không hợp lệ.'), 400
        coordinates = {'latitude': lat, 'longitude': lon}

    address = address.strip() or (os.getenv('FOOD_SEARCH_DEFAULT_ADDRESS') or '').strip()
    if not address and coordinates is None:
        return jsonify(error='Hãy nhập địa chỉ hoặc dùng vị trí hiện tại.'), 400
    try:
        matched_address, places = food_places.search(api_key, dish.strip(), address, coordinates, radius, max_price)
    except food_places.PlacesError as error:
        return jsonify(error=str(error)), 502

    signer = URLSafeTimedSerializer(app.secret_key, salt='nearby-food-photo')
    for place in places:
        photo = place.pop('photo')
        if photo:
            place['photo_url'] = url_for('nearby_food_photo', token=signer.dumps(photo['name']))
            place['photo_authors'] = photo.get('authorAttributions', [])
    response = jsonify(places=places, matched_address=matched_address)
    response.headers['Cache-Control'] = 'no-store'
    return response


@app.get('/api/nearby-food/photo/<token>')
def nearby_food_photo(token):
    api_key = (os.getenv('GOOGLE_PLACES_API_KEY') or '').strip()
    if not api_key:
        return '', 404
    signer = URLSafeTimedSerializer(app.secret_key, salt='nearby-food-photo')
    try:
        name = signer.loads(token, max_age=900)
        photo_url = food_places.photo_url(api_key, name)
    except (BadData, food_places.PlacesError):
        return '', 404
    response = redirect(photo_url)
    response.headers['Cache-Control'] = 'no-store'
    response.headers['Referrer-Policy'] = 'no-referrer'
    return response

@app.route('/manifest.json')
def pwa_manifest():
    return send_file(
        os.path.join(_STATIC_DIR, 'manifest.json'),
        mimetype='application/manifest+json'
    )


@app.route('/sw.js')
def pwa_service_worker():
    version = _asset_version()
    precache = [
        '/',
        '/manifest.json',
        f'/static/css/style.css?v={version}',
        f'/static/js/script.js?v={version}',
        f'/static/js/features.js?v={version}',
        '/static/icons/icon-192.png',
        '/static/icons/icon-512.png',
    ]
    sw_path = os.path.join(_STATIC_DIR, 'sw.js')
    with open(sw_path, 'r', encoding='utf-8') as f:
        sw_source = f.read().replace('__PRECACHE_URLS__', json.dumps(precache))
    resp = Response(sw_source, mimetype='application/javascript')
    resp.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    resp.headers['Service-Worker-Allowed'] = '/'
    return resp


@app.route('/api/network-info')
def get_network_info():
    """Return LAN & Tailscale URLs so the user can open the PWA on Android."""
    port = request.host.split(':')[1] if ':' in request.host else '5000'
    lan_ip = None
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(('8.8.8.8', 80))
            lan_ip = s.getsockname()[0]
        finally:
            s.close()
    except Exception:
        lan_ip = None

    all_ips = []
    tailscale_ip = None
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip.startswith('127.') or ip in all_ips:
                continue
            all_ips.append(ip)
            # Tailscale CGNAT range 100.64.0.0/10
            parts = ip.split('.')
            if len(parts) == 4 and parts[0] == '100' and 64 <= int(parts[1]) <= 127:
                tailscale_ip = ip
    except Exception:
        pass

    return jsonify({
        'success': True,
        'port': port,
        'lan_ip': lan_ip,
        'lan_url': f'http://{lan_ip}:{port}' if lan_ip else None,
        'tailscale_ip': tailscale_ip,
        'tailscale_url': f'http://{tailscale_ip}:{port}' if tailscale_ip else None,
        'ips': all_ips
    })


@app.route('/reports')
def reports():
    return render_template('reports.html')


_RECENT_ADD_LOCK = threading.Lock()
_RECENT_ADD_CACHE = {}  # key -> timestamp


def _is_duplicate_add_submission(client_id, sig, window_seconds=2.5):
    """Prevent accidental double/spam taps on mobile from inserting duplicate rows."""
    now = time.time()
    with _RECENT_ADD_LOCK:
        # Prune stale entries
        stale = [k for k, ts in _RECENT_ADD_CACHE.items() if now - ts > 60.0]
        for k in stale:
            _RECENT_ADD_CACHE.pop(k, None)

        if client_id:
            cid_key = ('cid', str(client_id))
            if cid_key in _RECENT_ADD_CACHE:
                return True
            _RECENT_ADD_CACHE[cid_key] = now

        sig_key = ('sig', sig)
        prev_ts = _RECENT_ADD_CACHE.get(sig_key)
        if prev_ts is not None and (now - prev_ts) <= window_seconds:
            return True
        _RECENT_ADD_CACHE[sig_key] = now
        return False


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
        
        # Validate category dynamically against database categories
        valid_categories = manager.storage.get_valid_category_names()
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

        description = data.get('description', '')
        date_val = data.get('date')
        dedup_sig = (round(amount, 2), category, tx_type, str(description).strip().lower(), str(date_val or ''), asset_id)
        if _is_duplicate_add_submission(data.get('client_id'), dedup_sig):
            return jsonify({'success': True, 'deduplicated': True}), 200

        raw_tags = data.get('tags')
        if isinstance(raw_tags, str):
            tags = [t.strip() for t in raw_tags.split(',') if t.strip()]
        elif isinstance(raw_tags, list):
            tags = [str(t).strip() for t in raw_tags if str(t).strip()]
        else:
            tags = None
        
        manager.add_transaction(
            amount=amount,
            category=category,
            type=tx_type,
            description=description,
            date=date_val,
            asset_id=asset_id,
            tags=tags
        )
        # Reinforce category learning whenever the user saves a note with a category
        if description and str(description).strip() and category != 'Transfer':
            try:
                manager.storage.record_category_feedback(str(description).strip(), category, accepted=True)
            except Exception:
                pass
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
        
        # Validate category dynamically against database categories
        valid_categories = manager.storage.get_valid_category_names()
        category = data['category']
        if category not in valid_categories:
            return jsonify({'success': False, 'error': f'Danh mục không hợp lệ: {category}'}), 400

        raw_tags = data.get('tags')
        if raw_tags is None:
            tags = None
        elif isinstance(raw_tags, str):
            tags = [t.strip() for t in raw_tags.split(',') if t.strip()]
        elif isinstance(raw_tags, list):
            tags = [str(t).strip() for t in raw_tags if str(t).strip()]
        else:
            tags = None
        
        old_tx = manager.storage.get_transaction(transaction_id)
        new_desc = data.get('description', '')

        manager.update_transaction(
            transaction_id=transaction_id,
            amount=amount,
            category=category,
            type=tx_type,
            description=new_desc,
            date=data['date'],
            tags=tags
        )
        # Learn automatically when the user edits a transaction to fix its category or note
        learn_desc = str(new_desc or (old_tx.description if old_tx else '') or '').strip()
        if learn_desc and category != 'Transfer':
            try:
                rejected = [old_tx.category] if (old_tx and old_tx.category and old_tx.category != category) else None
                manager.storage.record_category_correction(learn_desc, category, rejected_categories=rejected)
            except Exception:
                pass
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
    
    # Fetch month transactions once and compute balance in memory (avoids extra DB query)
    transactions = manager.get_recent_transactions(effective_month)
    balance = sum(t.amount if t.type == 'income' else -t.amount for t in transactions)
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
        'keyword': request.args.get('q') or None,
        'tag': request.args.get('tag') or None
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
        
        # Load aggregated user feedback from database in SQL
        try:
            user_feedback = manager.storage.get_category_feedback_summary()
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
        rejected_categories = data.get('rejected_categories')

        if not description or not category:
            return jsonify({
                'success': False,
                'error': 'description and category are required'
            }), 400

        if accepted and isinstance(rejected_categories, list) and rejected_categories:
            manager.storage.record_category_correction(description, category, rejected_categories=rejected_categories)
        else:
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
            current_nav=data.get('current_nav', 0),
            classification=data.get('classification')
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
            current_nav=data.get('current_nav', 0),
            classification=data.get('classification')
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
        manager.storage.checkpoint_wal()
        db_path = manager.storage.db_path
        return send_file(
            db_path,
            mimetype="application/x-sqlite3",
            as_attachment=True,
            download_name="money_tracker_backup.db"
        )
    except Exception as e:
        return jsonify({'error': str(e)}), 500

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

# ========== Net Worth, Categories, Tags, Rules, Bulk & CSV Import ==========
@app.route('/api/net-worth-history')
def get_net_worth_history():
    try:
        months = request.args.get('months', 12, type=int) or 12
        return jsonify({'success': True, **manager.get_net_worth_history(months=months)})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/categories', methods=['GET', 'POST'])
def handle_categories():
    if request.method == 'GET':
        try:
            return jsonify({'success': True, 'categories': manager.storage.get_categories()})
        except Exception as e:
            return jsonify({'success': False, 'error': str(e)}), 500

    data = request.get_json(silent=True) or {}
    try:
        cat_id = manager.storage.add_category(
            name=data.get('name'),
            tx_type=data.get('type', 'expense'),
            icon=data.get('icon', '📦'),
            color=data.get('color', '#6366f1')
        )
        socketio.emit('data_updated', {'type': 'category', 'action': 'add'})
        return jsonify({'success': True, 'id': cat_id}), 201
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/categories/<int:category_id>', methods=['PUT', 'DELETE'])
def handle_category_item(category_id):
    if request.method == 'DELETE':
        try:
            ok = manager.storage.delete_category(category_id)
            if not ok:
                return jsonify({'success': False, 'error': 'Không tìm thấy danh mục'}), 404
            socketio.emit('data_updated', {'type': 'category', 'action': 'delete'})
            return jsonify({'success': True})
        except ValueError as e:
            return jsonify({'success': False, 'error': str(e)}), 400
        except Exception as e:
            return jsonify({'success': False, 'error': str(e)}), 500

    data = request.get_json(silent=True) or {}
    try:
        ok = manager.storage.update_category(
            category_id,
            name=data.get('name'),
            tx_type=data.get('type'),
            icon=data.get('icon'),
            color=data.get('color')
        )
        if not ok:
            return jsonify({'success': False, 'error': 'Không tìm thấy danh mục'}), 404
        socketio.emit('data_updated', {'type': 'category', 'action': 'update'})
        return jsonify({'success': True})
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/tags', methods=['GET'])
def get_tags():
    try:
        return jsonify({'success': True, 'tags': manager.storage.get_tags()})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/rules', methods=['GET', 'POST'])
def handle_rules():
    if request.method == 'GET':
        try:
            return jsonify({'success': True, 'rules': manager.storage.get_rules()})
        except Exception as e:
            return jsonify({'success': False, 'error': str(e)}), 500

    data = request.get_json(silent=True) or {}
    try:
        rule_id = manager.storage.add_rule(
            pattern=data.get('pattern'),
            set_category=data.get('set_category'),
            match_type=data.get('match_type', 'contains'),
            tx_type=data.get('tx_type') or None,
            add_tag=data.get('add_tag') or None,
            priority=data.get('priority', 10)
        )
        return jsonify({'success': True, 'id': rule_id}), 201
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/rules/<int:rule_id>', methods=['DELETE'])
def delete_rule(rule_id):
    try:
        ok = manager.storage.delete_rule(rule_id)
        if not ok:
            return jsonify({'success': False, 'error': 'Không tìm thấy luật'}), 404
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/rules/<int:rule_id>/toggle', methods=['PATCH'])
def toggle_rule(rule_id):
    try:
        state = manager.storage.toggle_rule(rule_id)
        if state is None:
            return jsonify({'success': False, 'error': 'Không tìm thấy luật'}), 404
        return jsonify({'success': True, 'enabled': state})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/rules/apply', methods=['POST'])
def apply_rules():
    try:
        result = manager.apply_rules_to_history()
        socketio.emit('data_updated', {'type': 'transaction', 'action': 'bulk'})
        return jsonify({'success': True, **result})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/transactions/bulk', methods=['POST'])
def bulk_transactions():
    data = request.get_json(silent=True) or {}
    action = data.get('action')
    ids = data.get('ids') or []
    if not ids:
        return jsonify({'success': False, 'error': 'Chưa chọn giao dịch nào'}), 400
    try:
        if action == 'delete':
            result = manager.bulk_delete_transactions(ids)
        elif action == 'update':
            category = data.get('category') or None
            if category and category not in manager.storage.get_valid_category_names():
                return jsonify({'success': False, 'error': f'Danh mục không hợp lệ: {category}'}), 400
            result = manager.bulk_update_transactions(ids, category=category, add_tag=data.get('add_tag') or None)
        else:
            return jsonify({'success': False, 'error': 'Hành động không hợp lệ'}), 400
        socketio.emit('data_updated', {'type': 'transaction', 'action': 'bulk'})
        return jsonify({'success': True, **result})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/import/preview', methods=['POST'])
def import_preview():
    data = request.get_json(silent=True) or {}
    csv_text = data.get('csv_text') or ''
    mapping = data.get('mapping') or None
    try:
        result = manager.preview_csv_import(csv_text, mapping=mapping)
        return jsonify({'success': True, **result})
    except ValueError as e:
        return jsonify({'success': False, 'error': str(e)}), 400
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/import/commit', methods=['POST'])
def import_commit():
    data = request.get_json(silent=True) or {}
    rows = data.get('rows') or []
    asset_id = data.get('asset_id')
    if asset_id in ('', None):
        asset_id = None
    else:
        try:
            asset_id = int(asset_id)
        except (TypeError, ValueError):
            asset_id = None
    try:
        result = manager.commit_csv_import(rows, asset_id=asset_id)
        socketio.emit('data_updated', {'type': 'transaction', 'action': 'import'})
        return jsonify({'success': True, **result}), 201
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)
