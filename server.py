import os
import sqlite3
import hashlib
import secrets
import time
import json
import requests
try:
    import cloudinary
    import cloudinary.uploader
except ImportError:
    cloudinary = None
from flask import Flask, request, jsonify, send_from_directory

app = Flask(__name__, static_folder='.', static_url_path='')

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'portfolio.db')
DEFAULT_USER = 'sachin'
DEFAULT_PASS_HASH = '1f31c8f6fe84c10aea9007dee340caecf2687193e8c75e0781e6ce380deb442e'

ADMIN_SESSIONS = {}   # token -> expires_at
CLOUDINARY_ENABLED = bool(cloudinary and os.getenv('CLOUDINARY_CLOUD_NAME') and os.getenv('CLOUDINARY_API_KEY') and os.getenv('CLOUDINARY_API_SECRET'))
if CLOUDINARY_ENABLED:
    cloudinary.config(cloud_name=os.getenv('CLOUDINARY_CLOUD_NAME'), api_key=os.getenv('CLOUDINARY_API_KEY'), api_secret=os.getenv('CLOUDINARY_API_SECRET'), secure=True)
STATE_PUBLIC_ID = 'sachin_portfolio/portfolio_state'

def upload_media(data_url, folder='sachin_portfolio/media'):
    if not CLOUDINARY_ENABLED: return data_url
    result = cloudinary.uploader.upload(data_url, folder=folder, resource_type='auto')
    return result.get('secure_url', data_url)

def remoteize(value):
    if isinstance(value, dict): return {k: remoteize(v) for k, v in value.items()}
    if isinstance(value, list): return [remoteize(v) for v in value]
    if isinstance(value, str) and value.startswith('data:') and ';base64,' in value: return upload_media(value)
    return value

def save_remote_state(state):
    if not CLOUDINARY_ENABLED: return False
    payload = json.dumps(state, ensure_ascii=False, separators=(',', ':'))
    cloudinary.uploader.upload(payload.encode('utf-8'), public_id=STATE_PUBLIC_ID, resource_type='raw', overwrite=True, invalidate=True)
    return True

def load_remote_state():
    if not CLOUDINARY_ENABLED: return None
    url = f"https://res.cloudinary.com/{os.getenv('CLOUDINARY_CLOUD_NAME')}/raw/upload/{STATE_PUBLIC_ID}.json"
    response = requests.get(url, timeout=12)
    if response.status_code == 200:
        try: return response.json()
        except Exception: return None
    return None


def hash_text(val: str) -> str:
    return hashlib.sha256(val.encode('utf-8')).hexdigest()


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS admin_config (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            username TEXT NOT NULL,
            pass_hash TEXT NOT NULL
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            contact TEXT DEFAULT '',
            text TEXT NOT NULL,
            created_at TEXT NOT NULL,
            reply TEXT DEFAULT '',
            reply_at TEXT DEFAULT ''
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS portfolio_state (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            data_json TEXT NOT NULL
        )
    """)

    cur.execute('SELECT id FROM admin_config WHERE id = 1')
    if not cur.fetchone():
        cur.execute(
            'INSERT INTO admin_config (id, username, pass_hash) VALUES (1, ?, ?)',
            (DEFAULT_USER, DEFAULT_PASS_HASH)
        )
    else:
        pass  # Preserve the admin password configured in the database.
    conn.commit()
    conn.close()


def verify_token(req) -> bool:
    auth = req.headers.get('Authorization', '')
    token = auth.replace('Bearer ', '').strip()
    if not token or token not in ADMIN_SESSIONS:
        return False
    if time.time() > ADMIN_SESSIONS[token]:
        del ADMIN_SESSIONS[token]
        return False
    return True


@app.route('/')
def serve_index():
    return send_from_directory('.', 'index.html')


@app.route('/api/state', methods=['GET'])
def get_state():
    conn = get_db()
    row = conn.execute('SELECT data_json FROM portfolio_state WHERE id = 1').fetchone()
    msgs = conn.execute('SELECT * FROM messages ORDER BY id DESC').fetchall()
    conn.close()

    state = None
    try: state = load_remote_state()
    except Exception: state = None
    if state is None and row: state = json.loads(row['data_json'])
    is_admin = verify_token(request)
    msg_list = []
    for m in msgs:
        msg_list.append({
            'id': m['id'],
            'name': m['name'],
            'contact': m['contact'] if is_admin else '',
            'text': m['text'],
            'time': m['created_at'],
            'reply': m['reply'],
            'replyTime': m['reply_at']
        })
    return jsonify({'state': state, 'messages': msg_list, 'isAdmin': is_admin})


@app.route('/api/state', methods=['POST'])
def save_state():
    if not verify_token(request):
        return jsonify({'ok': False, 'error': 'Unauthorized! Login required.'}), 401
    payload = request.get_json(force=True)
    state = remoteize(payload.get('state', {}))
    conn = get_db()
    conn.execute('INSERT INTO portfolio_state (id, data_json) VALUES (1, ?) ON CONFLICT(id) DO UPDATE SET data_json = excluded.data_json', (json.dumps(state, ensure_ascii=False),))
    conn.commit(); conn.close()
    try:
        if CLOUDINARY_ENABLED: save_remote_state(state)
    except Exception: return jsonify({'ok': False, 'error': 'Cloud storage save failed. Check Cloudinary settings and logs.'}), 502
    return jsonify({'ok': True, 'persistentStorage': CLOUDINARY_ENABLED})


@app.route('/api/login', methods=['POST'])
def login():
    data = request.get_json(force=True)
    password = str(data.get('password', ''))

    conn = get_db()
    admin = conn.execute('SELECT * FROM admin_config WHERE id = 1').fetchone()
    conn.close()

    if hash_text(password) == admin['pass_hash']:
        token = secrets.token_hex(32)
        ADMIN_SESSIONS[token] = time.time() + 3600 * 4
        return jsonify({'ok': True, 'token': token})
    return jsonify({'ok': False, 'error': 'Invalid Password!'}), 401


@app.route('/api/update-security', methods=['POST'])
def update_security():
    if not verify_token(request):
        return jsonify({'ok': False, 'error': 'Unauthorized'}), 401
    data = request.get_json(force=True)
    new_user = str(data.get('username', '')).strip()
    new_pass = str(data.get('password', ''))

    conn = get_db()
    if new_user:
        conn.execute('UPDATE admin_config SET username = ? WHERE id = 1', (new_user,))
    if new_pass:
        conn.execute('UPDATE admin_config SET pass_hash = ? WHERE id = 1', (hash_text(new_pass),))
    conn.commit()
    conn.close()
    return jsonify({'ok': True})


@app.route('/api/messages', methods=['POST'])
def post_message():
    data = request.get_json(force=True)
    name = str(data.get('name', '')).strip()
    contact = str(data.get('contact', '')).strip()
    text = str(data.get('text', '')).strip()
    created_at = str(data.get('time', '')).strip()
    if not name or not text:
        return jsonify({'ok': False, 'error': 'Name and message required'}), 400

    conn = get_db()
    conn.execute(
        'INSERT INTO messages (name, contact, text, created_at) VALUES (?, ?, ?, ?)',
        (name, contact, text, created_at)
    )
    conn.commit()
    conn.close()
    return jsonify({'ok': True})


@app.route('/api/messages/<int:msg_id>/reply', methods=['POST'])
def reply_message(msg_id):
    if not verify_token(request):
        return jsonify({'ok': False, 'error': 'Unauthorized'}), 401
    data = request.get_json(force=True)
    reply = str(data.get('reply', '')).strip()
    reply_at = str(data.get('replyTime', '')).strip()

    conn = get_db()
    conn.execute('UPDATE messages SET reply = ?, reply_at = ? WHERE id = ?', (reply, reply_at, msg_id))
    conn.commit()
    conn.close()
    return jsonify({'ok': True})


@app.route('/api/messages/<int:msg_id>', methods=['DELETE'])
def delete_message(msg_id):
    if not verify_token(request):
        return jsonify({'ok': False, 'error': 'Unauthorized'}), 401
    conn = get_db()
    conn.execute('DELETE FROM messages WHERE id = ?', (msg_id,))
    conn.commit()
    conn.close()
    return jsonify({'ok': True})


# Ensure tables exist when hosted via WSGI (PythonAnywhere).
init_db()

if __name__ == '__main__':
    print("====================================================", flush=True)
    print("  Sachin Yadav Portfolio Server Running!", flush=True)
    print("  Open in browser: http://127.0.0.1:5000", flush=True)
    print("  Database: portfolio.db (SQLite)", flush=True)
    print("====================================================", flush=True)
    app.run(host='0.0.0.0', port=5000, debug=False)
