"""Durable handoff from legacy collectors to the independent data backend."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
import threading
import time
import uuid

from .db import connect
from . import data_backend_client as backend

_lock = threading.Lock()
_wake = threading.Event()
_thread = None
_stop = threading.Event()


def enabled():
    try:
        if backend.read_only():
            return False
        config = backend.config()
        return bool(config.get('enabled', True) and config.get('remote_documents', False))
    except Exception:
        return False


def ensure_schema(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS source_document_outbox (
        document_id INTEGER PRIMARY KEY, revision INTEGER NOT NULL DEFAULT 1,
        status TEXT NOT NULL DEFAULT 'pending', queued_at TEXT NOT NULL,
        lease_token TEXT, lease_until REAL, attempts INTEGER NOT NULL DEFAULT 0,
        next_retry_at REAL NOT NULL DEFAULT 0, last_error_code TEXT, synced_at TEXT)''')


def enqueue(conn, ids):
    """Join the collector's transaction; never issue a network request here."""
    if not ids:
        return
    ensure_schema(conn)
    stamp = datetime.now(timezone.utc).isoformat()
    conn.executemany('''INSERT INTO source_document_outbox(document_id,queued_at) VALUES(?,?)
        ON CONFLICT(document_id) DO UPDATE SET revision=source_document_outbox.revision+1,
        queued_at=excluded.queued_at,status='pending',next_retry_at=0,last_error_code=NULL''',
        [(int(ident), stamp) for ident in set(ids)])


def _iso(value):
    if not value:
        return None
    try:
        result = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        if result.tzinfo is None:
            result = result.replace(tzinfo=timezone(timedelta(hours=8)))
        return result.astimezone(timezone.utc).isoformat()
    except ValueError:
        return None


def _metadata(value):
    if isinstance(value, dict):
        return {key: _metadata(item) for key, item in value.items()
                if not any(word in str(key).casefold() for word in
                           ('path', 'api_key', 'apikey', 'token', 'password', 'cookie', 'secret', 'authorization', 'base_url'))}
    if isinstance(value, list):
        return [_metadata(item) for item in value]
    return value


def record(row, database_path, revision):
    value = dict(row)
    try:
        metadata = json.loads(value.pop('metadata_json', '{}') or '{}')
    except (TypeError, ValueError):
        metadata = {}
    value['metadata'] = _metadata(metadata) if isinstance(metadata, dict) else {}
    value.pop('raw_path', None)
    acquired = _iso(value.get('captured_at')) or datetime.now(timezone.utc).isoformat()
    return {'schema_version': 1, 'record_id': 'source-document:' + str(value['id']),
        'data_type': 'source_document', 'source': {'name': value.get('source_name') or 'legacy-collector', 'url': value.get('source_url')},
        'acquired_at': acquired, 'event_time': _iso(value.get('published_at') or value.get('observed_at')),
        'payload': value, 'metadata': {'sqlite_table': 'source_documents', 'outbox_revision': revision,
            'migration_id': hashlib.sha256((database_path + '|source_documents').encode()).hexdigest()}}


def _claim():
    token = uuid.uuid4().hex
    with closing(connect()) as conn:
        ensure_schema(conn)
        conn.execute('BEGIN IMMEDIATE')
        now = time.time()
        item = conn.execute('''SELECT document_id,revision FROM source_document_outbox
            WHERE status!='sent' AND next_retry_at<=? AND (lease_until IS NULL OR lease_until<?)
            ORDER BY queued_at,document_id LIMIT 1''', (now, now)).fetchone()
        if item is None:
            conn.commit()
            return None
        ident, revision = int(item[0]), int(item[1])
        row = conn.execute('SELECT * FROM source_documents WHERE id=?', (ident,)).fetchone()
        if row is None:
            conn.execute('DELETE FROM source_document_outbox WHERE document_id=?', (ident,))
            conn.commit()
            return None
        conn.execute('UPDATE source_document_outbox SET lease_token=?,lease_until=?,attempts=attempts+1 WHERE document_id=?',
                     (token, now + 120, ident))
        database_path = conn.execute('PRAGMA database_list').fetchone()[2]
        conn.commit()
        return ident, revision, token, record(row, database_path, revision)


def flush_once(limit=50, *, stop_event=None):
    if not enabled():
        return {'synced': 0, 'failed': 0, 'enabled': False}
    result = {'synced': 0, 'failed': 0, 'enabled': True}
    for _ in range(max(1, min(int(limit), 500))):
        if stop_event is not None and stop_event.is_set():
            break
        item = _claim()
        if item is None:
            break
        ident, revision, token, document = item
        try:
            response = backend.request('/v1/records', body={'items': [document]}, timeout=30)
            if response.get('upserted') != 1:
                raise ValueError('OUTBOX_UNACKNOWLEDGED')
        except Exception as error:
            with closing(connect()) as conn:
                conn.execute('''UPDATE source_document_outbox SET lease_token=NULL,lease_until=NULL,
                    next_retry_at=?,last_error_code=? WHERE document_id=? AND lease_token=?''',
                    (time.time() + 30, type(error).__name__, ident, token))
                conn.commit()
            result['failed'] += 1
            break
        with closing(connect()) as conn:
            conn.execute('''UPDATE source_document_outbox SET status=CASE WHEN revision=? THEN 'sent' ELSE 'pending' END,
                lease_token=NULL,lease_until=NULL,synced_at=?,next_retry_at=0,last_error_code=NULL
                WHERE document_id=? AND lease_token=?''',
                (revision, datetime.now(timezone.utc).isoformat(), ident, token))
            conn.commit()
        result['synced'] += 1
    if result['synced']:
        with backend._lock:
            backend._documents = None
            backend._documents_at = 0.
    return result


def _loop():
    while not _stop.is_set():
        _wake.wait(5)
        _wake.clear()
        if _stop.is_set():
            break
        try:
            result = flush_once(stop_event=_stop)
            if result['synced'] >= 50:
                _wake.set()
        except Exception:
            # The durable queue remains pending; no credential-bearing exception is logged.
            continue


def kick():
    global _thread
    if not enabled():
        return
    with _lock:
        if _thread is None or not _thread.is_alive():
            _stop.clear()
            _thread = threading.Thread(target=_loop, name='source-document-outbox', daemon=True)
            _thread.start()
        _wake.set()


def start():
    """Startup hook: drain records committed before a crash or backend outage."""
    kick()


def stop():
    _stop.set()
    _wake.set()
    if _thread:
        _thread.join(35)
