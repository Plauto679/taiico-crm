from dataclasses import replace
from datetime import date
from unittest.mock import patch

import pytest
from fastapi import HTTPException

from database import Client
from services import crm_capabilities as caps, cumpleanos
from services.crm_capabilities import queries
from services.external_mcp import identity
from test_external_mcp import client, rpc, tokens
from test_plauto import db, profile


TOOL = 'list_client_birthdays'
USER = replace(profile(), module_permissions={'clientes': 'lectura', 'cumpleanos': 'lectura'})
CTX = caps.CapabilityContext(USER, 'mcp', frozenset({'clients:read'}))


@pytest.fixture
def directory(db, monkeypatch):
    with db() as session:
        session.get(Client, 'a').rfc = 'AAAA900102AAA'
        session.get(Client, 'b').rfc = 'BBBB900102AAA'
        for key, day in [('c', '1231'), ('d', '0131'), ('e', '0104'), ('f', '0229')]:
            session.add(Client(id=key, full_name=key, responsible_user_id='owner',
                               status='active', rfc=f'CCCC00{day}AAA'))
        session.commit()
    people = [
        {'client_ids': ['b', 'a'], 'birth_date': '1990-01-02', 'client_name': 'Hidden'},
        {'client_ids': ['b'], 'birth_date': '1990-01-02'},
        *[{'client_ids': [key], 'birth_date': '2000-' + day} for key, day in
          [('c', '12-31'), ('d', '01-31'), ('e', '01-04'), ('f', '02-29')]],
    ]
    from database import ClientPromotoria
    with db() as session:
        for key in 'cdef':
            session.add(ClientPromotoria(client_id=key, promotoria='TAIICO'))
        session.commit()
    monkeypatch.setattr(cumpleanos, 'birthday_clients', lambda profile: {'clients': people})
    with patch.object(queries, 'datetime') as clock:
        clock.now.return_value.date.return_value = date(2027, 1, 2)
        yield clock


def test_periods_and_visibility(directory):
    def read(period):
        return caps.execute(TOOL, {'period': period}, CTX)['data']
    assert read('today') == [{'birthday': '2027-01-02', 'client_name': 'Ana Perez'}]
    assert [r['birthday'] for r in read('week')] == ['2026-12-31', '2027-01-02']
    assert [r['birthday'] for r in read('month')] == ['2027-01-02', '2027-01-04', '2027-01-31']
    directory.now.return_value.date.return_value = date(2027, 2, 28)
    assert read('today') == [{'birthday': '2027-02-28', 'client_name': 'f'}]
    directory.now.return_value.date.return_value = date(2028, 2, 28)
    assert read('today') == []
    assert read('month')[0]['birthday'] == '2028-02-29'


def test_cursor_and_input(directory):
    args = {'period': 'week', 'limit': 1}
    first = caps.execute(TOOL, args, CTX)
    assert first['meta']['total_matching'] == 2
    args['cursor'] = first['meta']['next_cursor']
    assert caps.execute(TOOL, args, CTX)['data'][0]['client_name'] == 'Ana Perez'
    directory.now.return_value.date.return_value = date(2027, 1, 4)
    with pytest.raises(HTTPException) as error:
        caps.execute(TOOL, args, CTX)
    assert error.value.status_code == 409
    for invalid in [{}, {'period': 'year'}, {'period': 'today', 'username': 'other'}]:
        with pytest.raises(HTTPException) as error:
            caps.execute(TOOL, invalid, CTX)
        assert error.value.status_code == 422


@pytest.mark.parametrize('context', [
    replace(CTX, scopes=frozenset()), replace(CTX, profile=profile()),
    replace(CTX, profile=replace(USER, module_permissions={'cumpleanos': 'lectura'})),
    caps.CapabilityContext(USER),
])
def test_requires_mcp_scope_and_both_modules(context):
    assert TOOL not in {c.name for c in caps.available(context)}
    with pytest.raises(HTTPException) as error:
        caps.execute(TOOL, {'period': 'today'}, context)
    assert error.value.status_code == 403


def test_mcp_discovery_and_call(client, directory):
    token = tokens(client, 'clients:read')['access_token']
    credentials, profiles = identity.directory()
    user = replace(USER, username=profiles['user@test'].username)
    with patch.object(identity, 'directory', return_value=(credentials, {'user@test': user})):
        catalog = rpc(client, token).json()['result']['tools']
        assert next(t for t in catalog if t['name'] == TOOL)['annotations']['readOnlyHint']
        result = rpc(client, token, 'tools/call', {'name': TOOL, 'arguments': {'period': 'today'}})
        assert result.json()['result']['structuredContent']['meta']['total_matching'] == 1
