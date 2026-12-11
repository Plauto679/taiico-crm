import io
from dataclasses import replace

import pandas as pd
import pytest
from fastapi import HTTPException

from services import auth, mcp_demo, crm_capabilities as caps
from services.external_mcp import identity


@pytest.fixture
def reviewer(tmp_path, monkeypatch):
    path = tmp_path / 'review.xlsx'
    row = {'Usuario': mcp_demo.USERNAME, 'Password': 'synthetic-test-password',
           'Rol': 'agente', 'RFC': 'DEMO-ONLY', 'Aseguradoras': 'METLIFE',
           **{c: 'lectura' if m in mcp_demo.MODULES else 'ninguno'
              for m, c in auth.MODULE_COLUMNS.items()}}
    pd.DataFrame([row]).to_excel(path, index=False)
    path.chmod(0o600)
    monkeypatch.setenv('MCP_REVIEW_USERS_PATH', str(path))
    monkeypatch.setenv('MCP_ENABLED', 'true')
    monkeypatch.setenv('MCP_PUBLIC_BASE_URL', 'https://crm.test/external')
    monkeypatch.setenv('MCP_AUTH_SECRET', 'test-secret-' + 'x'*40)
    monkeypatch.setenv('MCP_CLIENTS_JSON', '{"test":{"name":"Test","redirect_uris":["https://test.example/callback"]}}')
    monkeypatch.setenv('MCP_AUTH_STORE_PATH', str(tmp_path / 'store.sqlite'))
    def forbidden(*a, **k):
        raise AssertionError('Production directory must never be read for demo')
    monkeypatch.setattr(identity, 'directory', forbidden)
    profile, _ = identity.identity(mcp_demo.USERNAME, 'synthetic-test-password')
    return caps.CapabilityContext(profile, 'mcp', frozenset({'profile:read', 'policies:read', 'renewals:read', 'receivables:read', 'pending:read'}))


def test_demo_queries_never_call_live_handlers(reviewer, monkeypatch):
    from services.crm_capabilities import queries
    def forbidden(*a, **k):
        raise AssertionError('Production handler called')
    monkeypatch.setattr(queries, 'HANDLERS', dict.fromkeys(mcp_demo.TOOLS - {'get_my_access'}, forbidden))
    period = {'date_from': '2026-12-01', 'date_to': '2026-12-31'}
    cases = [('list_policies', {'status': 'in_force'}, 5),
             ('list_renewals', {**period, 'insurer': 'METLIFE'}, 6),
             ('list_receivables', {**period, 'branch': 'VIDA'}, 3),
             ('list_pending_items', {**period, 'source': 'commercial'}, 6)]
    for name, args, expected in cases:
        result = caps.execute(name, args, reviewer)
        assert result['meta']['total_matching'] == expected
        assert result['meta']['demo'] is True
        assert '007' not in str(result['data'])
    assert set(caps.execute('get_my_access', {}, reviewer)['tools']) == mcp_demo.TOOLS


def test_demo_permissions_and_no_plauto_or_admin(reviewer):
    for context in [replace(reviewer, scopes=frozenset({'profile:read'})),
                    replace(reviewer, channel='plauto'),
                    replace(reviewer, profile=replace(reviewer.profile, role='admin')),
                    replace(reviewer, profile=replace(reviewer.profile, module_permissions={}))]:
        with pytest.raises(HTTPException) as err:
            caps.execute('list_policies', {}, context)
        assert err.value.status_code == 403


def test_demo_out_of_scope_and_pagination(reviewer):
    assert caps.execute('list_policies', {'policy_number': 'DEMO-ML-007'}, reviewer)['data'] == []
    assert caps.execute('list_policies', {'client_id': 'real-client'}, reviewer)['data'] == []
    first = caps.execute('list_policies', {'limit': 2}, reviewer)
    second = caps.execute('list_policies', {'limit': 2, 'cursor': first['meta']['next_cursor']}, reviewer)
    assert {r['id'] for r in first['data']}.isdisjoint(r['id'] for r in second['data'])
    with pytest.raises(HTTPException):
        caps.execute('list_policies', {'limit': 2, 'status': 'in_force', 'cursor': first['meta']['next_cursor']}, reviewer)


def test_demo_disabled_missing_corrupt_and_password_change(reviewer, monkeypatch):
    from pathlib import Path
    import os
    path = Path(os.environ['MCP_REVIEW_USERS_PATH'])
    with pytest.raises(HTTPException) as err:
        identity.identity(mcp_demo.USERNAME, 'incorrect')
    assert err.value.status_code == 401
    _, old_tag = identity.identity(mcp_demo.USERNAME)
    df = pd.read_excel(path, keep_default_na=False)
    df['Password'] = 'rotated-test-password'
    df.to_excel(path, index=False)
    assert identity.identity(mcp_demo.USERNAME)[1] != old_tag
    df['Rol'] = 'admin'
    df.to_excel(path, index=False)
    with pytest.raises(HTTPException):
        identity.identity(mcp_demo.USERNAME)
    path.unlink()
    with pytest.raises(HTTPException):
        identity.identity(mcp_demo.USERNAME)
    monkeypatch.delenv('MCP_REVIEW_USERS_PATH')
    with pytest.raises(HTTPException) as err:
        identity.identity(mcp_demo.USERNAME)
    assert err.value.status_code == 401
