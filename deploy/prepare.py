"""Run from the app's PythonAnywhere console before reloading the web app."""
import os
import secrets
import sqlite3
from contextlib import closing
from getpass import getpass
from pathlib import Path

from dotenv import load_dotenv, set_key


def prepare(home):
    env = home / '.env'
    repo = home / 'money_tracker'
    load_dotenv(env)
    load_dotenv(repo / '.env')
    db = Path(os.getenv('MONEY_TRACKER_DB_PATH') or home / 'money_tracker.db')
    if not db.is_absolute() or not db.is_file():
        raise SystemExit('Không tìm thấy database. Kiểm tra MONEY_TRACKER_DB_PATH trước khi Reload.')
    with closing(sqlite3.connect(db.as_uri() + '?mode=ro', uri=True)) as conn:
        print('Database:', db)
        for name, count in conn.execute('''
            SELECT a.name, COUNT(*) FROM assets a JOIN transactions t ON a.id=t.asset_id
            WHERE t.description LIKE 'Transfer In: Initial funding for %'
               OR (t.category='Savings' AND t.description LIKE 'Auto-deposit to %')
            GROUP BY a.id
        '''):
            print(f'Đối chiếu số dư với sao kê: {name} ({count} giao dịch cần xem lại)')

    password = (os.getenv('APP_PASSWORD') or '').strip()
    secret = (os.getenv('APP_SECRET_KEY') or '').strip()
    if not password:
        password = getpass('Đặt mật khẩu đăng nhập mới (ít nhất 12 ký tự): ').strip()
        if len(password) < 12 or password != getpass('Nhập lại mật khẩu: ').strip() or '${' in password:
            raise SystemExit('Mật khẩu không hợp lệ hoặc không khớp. Chạy lại trước khi Reload.')
    env.touch(mode=0o600, exist_ok=True)
    env.chmod(0o600)
    if not (os.getenv('APP_PASSWORD') or '').strip():
        set_key(str(env), 'APP_PASSWORD', password)
    if len(secret) < 32 or secret == password:
        set_key(str(env), 'APP_SECRET_KEY', secrets.token_urlsafe(48))
        print('Đã tạo khóa phiên mới. Bạn sẽ cần đăng nhập lại.')
    set_key(str(env), 'MT_CLOUD', '1')
    set_key(str(env), 'DISABLE_REALTIME', '1')
    print('OK - Web > Reload')


if __name__ == '__main__':
    prepare(Path.home())
