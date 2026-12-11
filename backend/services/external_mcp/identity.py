"""Excel identity with bounded freshness, independent of the CRM offline cache."""
import copy
import hashlib
import hmac
import os
import threading
import time

from fastapi import HTTPException
from services import auth
from .config import settings, SCOPES, WRITE_SCOPES

_lock = threading.Lock()
_cached = None
_until = 0.0
_source = None


def clear_cache():
    global _cached, _until
    with _lock:
        _cached, _until = None, 0.0


def directory():
    global _cached, _until, _source
    source = os.getenv(auth.USERS_FILE_ID_ENV, '')
    with _lock:
        if _cached is not None and source == _source and time.monotonic() < _until:
            return _cached
        try:
            if not source:
                raise ValueError()
            result = auth._read_user_directory(auth._download_users_workbook(source))
        except Exception:
            # Never extend a stale snapshot when Drive is unavailable.
            raise HTTPException(503, 'No se pudo verificar el directorio de acceso. Inténtalo nuevamente.') from None
        _cached, _source, _until = result, source, time.monotonic() + 30
        return result


def identity(username, password=None):
    username = username.strip().casefold()
    from services import mcp_demo
    credentials, profiles = mcp_demo.directory() if mcp_demo.is_reviewer(username) else directory()
    stored = credentials.get(username)
    profile = profiles.get(username)
    if not stored or not profile or (password is not None and not hmac.compare_digest(stored.encode(), password.encode())):
        raise HTTPException(401, 'Credenciales o acceso inválidos.')
    tag = hmac.new(settings().secret, ('credential\0'+username+'\0'+stored).encode(), hashlib.sha256).hexdigest()
    return copy.deepcopy(profile), tag


def allowed_scopes(profile):
    return {scope for scope, (_, module) in SCOPES.items() if module is None or (profile.can_read(module) and (scope not in WRITE_SCOPES or profile.can_operate(module)))}
