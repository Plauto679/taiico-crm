"""Explicit deployment configuration; no credentials or dynamic client fetching."""
import json
import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import HTTPException

DIRECTORY_CLIENT = 'taiico-chatgpt-directory'
DIRECTORY_CALLBACK = 'https://chatgpt.com/connector/oauth/Ak8DQoaZiR3V'
DIRECTORY_SCOPES = frozenset({'profile:read', 'policies:read', 'renewals:read', 'receivables:read', 'pending:read'})
DIRECTORY_TOOLS = frozenset({'get_my_access', 'list_policies', 'list_renewals', 'list_receivables', 'list_pending_items'})

SCOPES = {
    'finance:read': ('Consultar Finanzas: ingresos, egresos y flujo proyectado', 'finanzas'),
    'profile:read': ('Tu acceso', None),
    'clients:read': ('Consultar clientes, sus datos de contacto y cumpleaños', 'clientes'),
    'policies:read': ('Consultar pólizas', 'polizas'),
    'renewals:read': ('Consultar renovaciones', 'renovaciones'),
    'receivables:read': ('Consultar cobranza y su bitácora', 'cobranza'),
    'receivables:write': ('Añadir seguimientos a la bitácora de cobranza', 'cobranza'),
    'pending:write': ('Crear pendientes de servicios y asignarlos a responsables administrativos (requiere consultar pólizas)', 'pendientes'),
    'pending:read': ('Consultar pendientes', 'pendientes'),
}
TOOLS = frozenset({'get_finance_overview', 'list_finance_movements', 'get_finance_cash_flow', 'get_my_access', 'search_clients', 'list_client_birthdays', 'list_policies', 'list_renewals', 'list_receivables', 'list_pending_items', 'get_pending_options', 'create_pending_item', 'get_receivable_follow_ups', 'add_receivable_follow_up'})

WRITE_SCOPES = frozenset({'receivables:write', 'pending:write'})


@dataclass(frozen=True)
class Settings:
    base: str
    secret: bytes
    clients: dict
    store_path: Path
    origins: frozenset[str]

    @property
    def resource(self):
        return self.base + '/mcp'

    @property
    def origin(self):
        parts = urlsplit(self.base)
        return parts.scheme + '://' + parts.netloc

    @property
    def secure(self):
        return self.base.startswith('https://')


def _url(value, local):
    parts = urlsplit(value)
    return bool(parts.hostname and not parts.username and not parts.password and not parts.fragment and
                (parts.scheme == 'https' or (local and parts.scheme == 'http' and parts.hostname in {'localhost', '127.0.0.1', '::1'})))


def settings():
    if os.getenv('MCP_ENABLED', 'false').lower() != 'true':
        raise HTTPException(404, 'Conexiones externas deshabilitadas.')
    try:
        local = os.getenv('TAIICO_ENV', 'development') != 'production' and os.getenv('MCP_ALLOW_LOCAL_HTTP', 'false') == 'true'
        base = os.environ['MCP_PUBLIC_BASE_URL'].rstrip('/')
        secret = os.environ['MCP_AUTH_SECRET'].encode()
        clients = json.loads(os.environ['MCP_CLIENTS_JSON'])
        assert _url(base, local) and not urlsplit(base).query and len(secret) >= 32
        assert isinstance(clients, dict) and clients
        # Public client, PKCE only. Enable the portal callback only on deployments with the ChatGPT pilot.
        callback = 'https://chatgpt.com/connector_platform_oauth_redirect'
        if callback in clients.get('taiico-chatgpt-pilot', {}).get('redirect_uris', []):
            clients.setdefault(DIRECTORY_CLIENT, {'name': 'TAIICO CRM · Directorio de ChatGPT',
                                                  'redirect_uris': [DIRECTORY_CALLBACK]})
        for client_id, client in clients.items():
            assert isinstance(client_id, str) and 1 <= len(client_id) <= 200
            assert isinstance(client['name'], str) and 1 <= len(client['name']) <= 200
            assert isinstance(client['redirect_uris'], list) and client['redirect_uris']
            assert all(isinstance(uri, str) and len(uri) <= 2048 and _url(uri, local) for uri in client['redirect_uris'])
        origins = frozenset(x.strip().rstrip('/') for x in os.getenv('MCP_ALLOWED_ORIGINS', '').split(',') if x.strip())
        assert all(_url(x, local) and urlsplit(x).path in {'', '/'} and not urlsplit(x).query for x in origins)
        store_path = Path(os.environ['MCP_AUTH_STORE_PATH']).expanduser()
        assert store_path.is_absolute()
        return Settings(base, secret, clients, store_path, origins)
    except (KeyError, ValueError, TypeError, AssertionError):
        raise HTTPException(503, 'La configuración de conexiones externas no está completa.') from None
