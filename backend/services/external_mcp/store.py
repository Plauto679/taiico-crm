"""Small persistent SQLite authorization store, shared by workers on one host.

Access, refresh, authorization-code and browser-session tokens are stored as digests; short BEGIN IMMEDIATE transactions serialize
code consumption, refresh rotation, revocation and rate counters across workers.
No CRM or Excel writes take place here.
"""
import hashlib
import json
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager

from fastapi import HTTPException

from .config import settings


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def random_token():
    return secrets.token_urlsafe(32)


@contextmanager
def transaction():
    path = settings().store_path
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    os.close(fd)
    os.chmod(path, 0o600)
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        db.executescript('''
            CREATE TABLE IF NOT EXISTS pending_requests (
                id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, source_row INTEGER
            );
            CREATE TABLE IF NOT EXISTS grants (
                id TEXT PRIMARY KEY, username TEXT NOT NULL, client_id TEXT NOT NULL,
                resource TEXT NOT NULL, scopes TEXT NOT NULL, credential_tag TEXT NOT NULL,
                created INTEGER NOT NULL, expires INTEGER NOT NULL, revoked INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS secrets (
                hash TEXT PRIMARY KEY, kind TEXT NOT NULL, grant_id TEXT,
                data TEXT NOT NULL, expires INTEGER NOT NULL, consumed INTEGER NOT NULL DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS secret_grant ON secrets(grant_id);
            CREATE TABLE IF NOT EXISTS rate_limits (key TEXT PRIMARY KEY, count INTEGER NOT NULL, expires INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS audit (
                id INTEGER PRIMARY KEY, created INTEGER NOT NULL, username TEXT,
                client_id TEXT, grant_id TEXT, event TEXT NOT NULL, outcome TEXT NOT NULL
            );
        ''')
        db.execute('BEGIN IMMEDIATE')
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def put_secret(db, kind, data, ttl, grant_id=None):
    token = random_token()
    db.execute('INSERT INTO secrets(hash,kind,grant_id,data,expires) VALUES(?,?,?,?,?)',
               (digest(token), kind, grant_id, json.dumps(data), int(time.time()) + ttl))
    return token


def read_secret(db, token, kind):
    row = db.execute('SELECT * FROM secrets WHERE hash=? AND kind=?', (digest(token), kind)).fetchone()
    if not row or row['expires'] <= time.time() or row['consumed']:
        return None
    return row


def event(db, name, outcome, grant=None):
    db.execute('INSERT INTO audit(created,username,client_id,grant_id,event,outcome) VALUES(?,?,?,?,?,?)',
               (int(time.time()), grant['username'] if grant else None, grant['client_id'] if grant else None,
                grant['id'] if grant else None, name, outcome))


def rate(key, maximum, window):
    now = int(time.time())
    with transaction() as db:
        db.execute('DELETE FROM rate_limits WHERE expires<=?', (now,))
        # Short-lived forms/codes and old rotated credentials do not grow forever.
        db.execute('DELETE FROM secrets WHERE expires<?', (now - 86400 * 31,))
        row = db.execute('SELECT * FROM rate_limits WHERE key=?', (digest(key),)).fetchone()
        if row and row['count'] >= maximum:
            raise HTTPException(429, 'Demasiadas solicitudes. Inténtalo más tarde.', headers={'Retry-After':str(max(1,row['expires']-now))})
        db.execute('INSERT INTO rate_limits VALUES(?,1,?) ON CONFLICT(key) DO UPDATE SET count=count+1',
                   (digest(key), now + window))
