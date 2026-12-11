"""External client contact search: delegated consent and CRM row isolation."""
from dataclasses import replace

from database import Client
from services.external_mcp import identity
from services import mcp_demo
from services.crm_capabilities import CapabilityContext, execute
from fastapi import HTTPException
import pytest

from test_external_mcp import client, tokens, rpc
from test_plauto import db, profile


def test_external_search_returns_only_authorized_contacts(client, db, monkeypatch):
    user = profile(username='user@test', permission='lectura')
    monkeypatch.setattr(identity, 'directory', lambda: ({user.username: 'pass-test'}, {user.username: user}))
    with db() as session:
        session.get(Client, 'a').phone = 'DEMO-PHONE-001'
        session.get(Client, 'b').phone = 'FORBIDDEN-PHONE'
        session.commit()
    access = tokens(client, 'profile:read clients:read')['access_token']
    tools = rpc(client, access).json()['result']['tools']
    assert {t['name'] for t in tools} == {'get_my_access', 'search_clients'}
    search = next(t for t in tools if t['name'] == 'search_clients')
    assert search['annotations']['readOnlyHint'] is True
    result = rpc(client, access, 'tools/call', {'name': 'search_clients', 'arguments': {'query': 'Perez'}}).json()['result']
    data = result['structuredContent']
    assert [c['id'] for c in data['clients']] == ['a']
    assert data['clients'][0]['telefono'] == 'DEMO-PHONE-001'
    assert 'FORBIDDEN-PHONE' not in str(result)
    assert data['source'] == 'CRM · Clientes'
    # Removing the CRM module permission blocks this capability immediately.
    user.module_permissions['clientes'] = 'ninguno'
    assert {t['name'] for t in rpc(client, access).json()['result']['tools']} == {'get_my_access'}
    denied = rpc(client, access, 'tools/call', {'name': 'search_clients', 'arguments': {'query': 'Perez'}}).json()['result']
    assert denied['isError'] is True
    assert 'DEMO-PHONE-001' not in str(denied)


def test_old_grants_cannot_acquire_client_access(client, db, monkeypatch):
    user = profile(username='user@test', permission='lectura')
    monkeypatch.setattr(identity, 'directory', lambda: ({user.username: 'pass-test'}, {user.username: user}))
    access = tokens(client, 'profile:read')['access_token']
    assert {t['name'] for t in rpc(client, access).json()['result']['tools']} == {'get_my_access'}
    result = rpc(client, access, 'tools/call', {'name': 'search_clients', 'arguments': {'query': 'Perez'}}).json()['result']
    assert result['isError'] is True
    assert 'old@example.test' not in str(result)


def test_missing_phone_stays_empty_and_demo_cannot_use_live_search(db):
    context = CapabilityContext(profile(), 'mcp', frozenset({'clients:read'}))
    assert execute('search_clients', {'query': 'Ana'}, context)['clients'][0]['telefono'] == ''
    demo = replace(profile(), username=mcp_demo.USERNAME)
    with pytest.raises(HTTPException):
        execute('search_clients', {'query': 'Ana'}, CapabilityContext(demo, 'mcp', frozenset({'clients:read'})))
