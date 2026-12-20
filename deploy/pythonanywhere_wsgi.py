# PythonAnywhere WSGI config for Money Tracker.
# Copy this content into the WSGI file linked from the "Web" tab
# (/var/www/<username>_pythonanywhere_com_wsgi.py) and replace <username>.
#
# Expected layout on PythonAnywhere:
#   /home/<username>/money_tracker/      <- git clone of this repo
#   /home/<username>/.env                <- secrets (APP_PASSWORD, VAULT_ENCRYPTION_KEY, ...)
#   /home/<username>/money_tracker.db    <- SQLite database (created automatically if missing)
import os
import sys

HOME = os.path.expanduser('~')
os.environ['MT_CLOUD'] = '1'
if HOME not in sys.path:
    sys.path.insert(0, HOME)

# Single free worker: turn off Socket.IO long-polling so it cannot block requests.
os.environ.setdefault('DISABLE_REALTIME', '1')

from money_tracker.web.app import app as application  # noqa: E402
