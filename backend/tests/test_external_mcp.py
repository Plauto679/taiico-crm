import base64
import hashlib
import json
import re
import time
from dataclasses import replace
from urllib.parse import urlsplit, parse_qs
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.auth import AccessProfile
from services import auth, audit_logs
from services.external_mcp import router, metadata_router, store, identity, oauth, protocol
from services.external_mcp.config import settings
from services import crm_capabilities as caps

BASE = 'https://crm.test/external'
RESOURCE = BASE + '/mcp'
REDIRECT = 'https://assistant.test/callback'
VERIFIER = 'v' * 64
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).decode().rstrip('=')
USER = AccessProfile('user@test','admin',('TAIICO',),'',('METLIFE',),{'polizas':'lectura','renovaciones':'lectura','cobranza':'lectura','pendientes':'lectura'})
HEADERS = {'Origin':'https://crm.test'}


@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setenv('MCP_ENABLED','true')
    monkeypatch.setenv('MCP_PUBLIC_BASE_URL',BASE)
    monkeypatch.setenv('MCP_AUTH_SECRET','test-only-secret-'+'x'*40)
    monkeypatch.setenv('MCP_CLIENTS_JSON',json.dumps({'assistant':{'name':'Assistant','redirect_uris':[REDIRECT]},'other':{'name':'Other','redirect_uris':['https://other.test/callback']}}))
    monkeypatch.setenv('MCP_AUTH_STORE_PATH',str(tmp_path/'access.sqlite'))
    monkeypatch.setenv(auth.USERS_FILE_ID_ENV,'test-users')
    identity.clear_cache()
    # Exercise the real Excel parser, not a replacement identity implementation.
    import io
    import pandas as pd
    workbook = io.BytesIO()
    pd.DataFrame([{'Usuario':'user@test','Password':'pass-test','Rol':'admin','Promotoria':'TAIICO',
                   'Aseguradoras':'METLIFE','Permiso_Polizas':'lectura','Permiso_Renovaciones':'lectura',
                   'Permiso_Cobranza':'lectura','Permiso_Pendientes':'lectura'}]).to_excel(workbook,index=False)
    monkeypatch.setattr(auth,'_download_users_workbook',lambda source: workbook.getvalue())
    app = FastAPI()
    app.include_router(router)
    app.include_router(metadata_router)
    @app.middleware('http')
    async def secure(request,call_next):
        return oauth.headers(await call_next(request))
    with TestClient(app,base_url='https://crm.test') as http:
        yield http
    identity.clear_cache()


def begin(client,scope='profile:read policies:read',**kwargs):
    params = {'client_id':'assistant','redirect_uri':REDIRECT,'response_type':'code',
              'resource':RESOURCE,'scope':scope,'state':'state-test',
              'code_challenge':CHALLENGE,'code_challenge_method':'S256',**kwargs}
    return client.get('/external/authorize',params=params)


def csrf(response):
    return re.search(r'name="tx" value="([^"]+)"',response.text).group(1)


def code(client,scope='profile:read policies:read'):
    response = begin(client,scope)
    assert response.status_code == 200,response.text
    data = {'tx':csrf(response),'username':'USER@test','password':'pass-test','decision':'allow','approved_scope':scope.split()}
    result = client.post('/external/authorize',data=data,headers=HEADERS,follow_redirects=False)
    assert result.status_code == 303,result.text
    parsed = parse_qs(urlsplit(result.headers['location']).query)
    assert parsed['state'] == ['state-test']
    return parsed['code'][0]


def exchange(client,authorization_code,**kwargs):
    return client.post('/external/token',data={'client_id':'assistant','resource':RESOURCE,
        'grant_type':'authorization_code','code':authorization_code,'redirect_uri':REDIRECT,'code_verifier':VERIFIER,**kwargs})


def tokens(client,scope='profile:read policies:read'):
    response = exchange(client,code(client,scope))
    assert response.status_code == 200,response.text
    return response.json()


def rpc(client,token,method='tools/list',params=None,**headers):
    return client.post('/external/mcp',json={'jsonrpc':'2.0','id':1,'method':method,'params':params or {}},
        headers={'Accept':'application/json, text/event-stream','Content-Type':'application/json',
                 'Authorization':'Bearer '+token,'MCP-Protocol-Version':'2025-11-25',**headers})


def refresh(client,token,**kwargs):
    return client.post('/external/token',data={'grant_type':'refresh_token','refresh_token':token,
        'client_id':'assistant','resource':RESOURCE,**kwargs})


def test_discovery_and_real_excel_authorization(client):
    resource = client.get('/.well-known/oauth-protected-resource/external/mcp').json()
    assert resource['resource'] == RESOURCE
    assert resource['authorization_servers'] == [BASE]
    metadata = client.get('/.well-known/oauth-authorization-server/external').json()
    assert metadata['code_challenge_methods_supported'] == ['S256']
    assert 'registration_endpoint' not in metadata
    access = tokens(client)['access_token']
    init = rpc(client,access,'initialize',{'protocolVersion':'2025-11-25','clientInfo':{'name':'test','version':'1'},'capabilities':{}}).json()['result']
    assert init['capabilities'] == {'tools':{'listChanged':False}}
    names = [t['name'] for t in rpc(client,access).json()['result']['tools']]
    assert names == ['list_policies','get_my_access']
    assert rpc(client,access,'tools/call',{'name':'get_my_access','arguments':{}}).json()['result']['structuredContent']['username'] == 'user@test'


def test_pkce_redirect_audience_and_code_replay(client):
    c = code(client)
    for change in [{'code_verifier':'x'*64},{'redirect_uri':'https://evil.test'},{'resource':'https://evil.test/mcp'},{'client_id':'other'}]:
        assert exchange(client,c,**change).status_code in (400,401)
    access = exchange(client,c).json()['access_token']
    assert exchange(client,c).json()['error'] == 'invalid_grant'
    assert rpc(client,access).status_code == 401


@pytest.mark.parametrize('change',[{'redirect_uri':'https://evil.test'},{'code_challenge_method':'plain'},{'scope':'clients:propose'},{'resource':'https://evil.test'},{'client_id':'unknown'}])
def test_bad_authorization_requests_never_redirect(client,change):
    result = begin(client,**change)
    assert result.status_code == 400
    assert 'location' not in result.headers


def test_csrf_password_scope_escalation_and_denial(client):
    response = begin(client,'policies:read')
    data = {'tx':csrf(response),'username':'user@test','password':'pass-test','decision':'allow','approved_scope':'policies:read'}
    assert client.post('/external/authorize',data=data).status_code == 403
    assert client.post('/external/authorize',data=data,headers={'Origin':'https://evil.test'}).status_code == 403
    assert client.post('/external/authorize',data={**data,'password':'wrong'},headers=HEADERS).status_code == 401
    assert client.post('/external/authorize',data={**data,'approved_scope':'renewals:read'},headers=HEADERS).status_code == 403
    denied = client.post('/external/authorize',data={**data,'decision':'deny'},headers=HEADERS,follow_redirects=False)
    assert 'access_denied' in denied.headers['location']
    assert client.post('/external/authorize',data=data,headers=HEADERS).status_code == 403


def test_rotating_refresh_reuse_revokes_family(client):
    issued = tokens(client)
    next_tokens = refresh(client,issued['refresh_token']).json()
    assert next_tokens['refresh_token'] != issued['refresh_token']
    assert rpc(client,next_tokens['access_token']).status_code == 200
    assert refresh(client,issued['refresh_token']).json()['error'] == 'invalid_grant'
    assert rpc(client,next_tokens['access_token']).status_code == 401


def test_refresh_cannot_expand_scope_and_can_narrow(client):
    issued = tokens(client)
    assert refresh(client,issued['refresh_token'],scope='pending:read').json()['error'] == 'invalid_scope'
    narrowed = refresh(client,issued['refresh_token'],scope='profile:read').json()
    assert narrowed['scope'] == 'profile:read'
    assert [t['name'] for t in rpc(client,issued['access_token']).json()['result']['tools']] == ['get_my_access']


def test_token_revocation_persists_and_invalidates_refresh(client):
    issued = tokens(client)
    response = client.post('/external/revoke',data={'client_id':'assistant','token':issued['access_token']})
    assert response.status_code == 200
    assert rpc(client,issued['access_token']).status_code == 401
    assert refresh(client,issued['refresh_token']).json()['error'] == 'invalid_grant'
    assert client.post('/external/revoke',data={'client_id':'assistant','token':'unknown'}).status_code == 200


def test_owner_management_revoke_csrf_and_foreign_id(client):
    issued = tokens(client)
    login = client.get('/external/connections')
    response = client.post('/external/connections',data={'tx':csrf(login),'username':'user@test','password':'pass-test'},headers=HEADERS)
    assert response.status_code == 200,response.text
    csrf_token = re.search(r'name="csrf" value="([^"]+)"',response.text).group(1)
    grant_id = re.search(r'name="grant_id" value="([^"]+)"',response.text).group(1)
    assert client.post('/external/connections/revoke',data={'csrf':'bad','grant_id':grant_id},headers=HEADERS).status_code == 403
    assert client.post('/external/connections/revoke',data={'csrf':csrf_token,'grant_id':'foreign'},headers=HEADERS).status_code == 404
    result = client.post('/external/connections/revoke',data={'csrf':csrf_token,'grant_id':grant_id},headers=HEADERS)
    assert result.status_code == 200
    assert rpc(client,issued['access_token']).status_code == 401


def test_excel_freshness_no_stale_fallback_password_and_permission_changes(client):
    issued = tokens(client)
    credentials, profiles = identity.directory()
    changed = replace(profiles['user@test'],module_permissions={})
    with patch.object(identity,'directory',return_value=(credentials,{'user@test':changed})):
        assert [t['name'] for t in rpc(client,issued['access_token']).json()['result']['tools']] == ['get_my_access']
        result = rpc(client,issued['access_token'],'tools/call',{'name':'list_policies','arguments':{}}).json()
        assert result['result']['isError'] is True
    with patch.object(identity,'directory',return_value=({'user@test':'changed'},profiles)):
        assert rpc(client,issued['access_token']).status_code == 401
    identity.clear_cache()
    with patch.object(auth,'_download_users_workbook',side_effect=RuntimeError('secret-file')):
        response = rpc(client,issued['access_token'])
        assert response.status_code == 503
        assert 'secret-file' not in response.text


def test_read_only_boundary_and_missing_token(client):
    issued = tokens(client)
    assert rpc(client,'not-a-token').status_code == 401
    response = rpc(client,'bad')
    assert 'resource_metadata=' in response.headers['www-authenticate']
    for name in ('propose_contact_update','propose_contact','search_documents','delete_client'):
        with patch.object(caps,'execute') as execute:
            assert 'error' in rpc(client,issued['access_token'],'tools/call',{'name':name}).json()
            execute.assert_not_called()
    with patch.object(caps,'execute',return_value={'data':[]}) as execute:
        result = rpc(client,issued['access_token'],'tools/call',{'name':'list_policies','arguments':{}})
        assert result.json()['result']['structuredContent'] == {'data':[]}
        assert execute.call_args.args[2].channel == 'mcp'


def test_origin_accept_size_protocol_and_notifications(client):
    issued = tokens(client)
    assert rpc(client,issued['access_token'],Origin='https://evil.test').status_code == 403
    assert rpc(client,issued['access_token'],Accept='application/json').status_code == 406
    assert rpc(client,issued['access_token'],**{'MCP-Protocol-Version':'bad'}).status_code == 400
    response = client.post('/external/mcp',content='x'*33000,headers={'content-type':'application/json','accept':'application/json, text/event-stream'})
    assert response.status_code == 413
    assert client.get('/external/mcp',headers={'Authorization':'Bearer '+issued['access_token']}).status_code == 405
    response = client.post('/external/mcp',json={'jsonrpc':'2.0','method':'notifications/initialized'},headers={'Authorization':'Bearer '+issued['access_token'],'accept':'application/json, text/event-stream'})
    assert response.status_code == 202 and not response.content


def test_no_plain_tokens_passwords_or_queries_persisted(client):
    issued = tokens(client)
    with patch.object(caps,'execute',return_value={'private':'do not log'}):
        rpc(client,issued['access_token'],'tools/call',{'name':'list_policies','arguments':{'query':'private-input'}})
    with store.transaction() as db:
        text = str([tuple(r) for r in db.execute('SELECT * FROM secrets')])+str([tuple(r) for r in db.execute('SELECT * FROM audit')])
    for secret in ('pass-test',issued['access_token'],issued['refresh_token'],'private-input','do not log'):
        assert secret not in text
    from starlette.requests import Request
    assert not audit_logs.should_audit(Request({'type':'http','method':'POST','path':'/external/token','headers':[]}))


def test_disabled_and_bad_config_fail_closed(client,monkeypatch):
    monkeypatch.setenv('MCP_ENABLED','false')
    assert begin(client).status_code == 404
    monkeypatch.setenv('MCP_ENABLED','true')
    monkeypatch.setenv('MCP_AUTH_SECRET','short')
    assert begin(client).status_code == 503


def test_fresh_cache_expires_in_30_seconds_and_never_reads_snapshot(client):
    identity.clear_cache()
    with patch.object(identity.time,'monotonic',return_value=100), patch.object(auth,'_read_users_snapshot') as snapshot:
        identity.directory()
        snapshot.assert_not_called()
    with patch.object(identity.time,'monotonic',return_value=129), patch.object(auth,'_download_users_workbook',side_effect=RuntimeError()):
        assert identity.directory()[0]['user@test'] == 'pass-test'
    with patch.object(identity.time,'monotonic',return_value=131), patch.object(auth,'_download_users_workbook',side_effect=RuntimeError()):
        with pytest.raises(Exception) as error:
            identity.directory()
        assert error.value.status_code == 503


def test_revoke_during_tool_call_suppresses_results(client):
    issued = tokens(client)
    def read(*args):
        with store.transaction() as db:
            db.execute('UPDATE grants SET revoked=1')
        return {'private':'must not return'}
    with patch.object(caps,'execute',side_effect=read):
        result = rpc(client,issued['access_token'],'tools/call',{'name':'list_policies','arguments':{}})
    assert result.status_code == 401 and 'must not return' not in result.text


def test_concurrent_code_exchange_is_atomic(client):
    from concurrent.futures import ThreadPoolExecutor
    c = code(client)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: exchange(client,c),range(2)))
    assert sorted(r.status_code for r in results) == [200,400]
    with store.transaction() as db:
        assert db.execute('SELECT revoked FROM grants').fetchone()['revoked'] == 1


def test_cookie_and_security_headers(client):
    response = begin(client)
    cookie = response.headers['set-cookie']
    assert 'HttpOnly' in cookie and 'Secure' in cookie and 'SameSite=lax' in cookie
    assert response.headers['referrer-policy'] == 'same-origin'
    assert response.headers['cache-control'] == 'no-store'
    assert "frame-ancestors 'none'" in response.headers['content-security-policy']
    assert 'pass-test' not in response.text


def test_foreign_management_session_cannot_revoke(client):
    issued = tokens(client)
    with store.transaction() as db:
        grant = db.execute('SELECT id FROM grants').fetchone()['id']
    with patch.object(oauth,'management_identity',return_value={'username':'other@test','csrf':'correct'}):
        result = client.post('/external/connections/revoke',data={'csrf':'correct','grant_id':grant},headers=HEADERS)
    assert result.status_code == 404
    assert rpc(client,issued['access_token']).status_code == 200


def test_expired_token_deleted_user_and_disabled_client(client,monkeypatch):
    issued = tokens(client)
    credentials, profiles = identity.directory()
    with patch.object(identity,'directory',return_value=({},{})):
        assert rpc(client,issued['access_token']).status_code == 401
    with store.transaction() as db:
        db.execute("UPDATE secrets SET expires=0 WHERE kind='access'")
    assert rpc(client,issued['access_token']).status_code == 401
    monkeypatch.setenv('MCP_CLIENTS_JSON',json.dumps({'different':{'name':'different','redirect_uris':[REDIRECT]}}))
    assert refresh(client,issued['refresh_token']).status_code == 401


def test_shared_login_rate_limit(client):
    response = begin(client)
    data = {'tx':csrf(response),'username':'user@test','password':'wrong','decision':'allow','approved_scope':'profile:read'}
    for _ in range(10):
        assert client.post('/external/authorize',data=data,headers=HEADERS).status_code == 401
    result = client.post('/external/authorize',data=data,headers=HEADERS)
    assert result.status_code == 429
    assert 'Retry-After' in result.headers


def test_public_proxy_metadata_path(client,monkeypatch):
    monkeypatch.setenv('MCP_PUBLIC_BASE_URL','https://crm.test/api/external')
    resource = client.get('/.well-known/oauth-protected-resource/api/external/mcp').json()
    assert resource['resource'] == 'https://crm.test/api/external/mcp'
    assert client.get('/.well-known/oauth-authorization-server/api/external').json()['issuer'] == 'https://crm.test/api/external'


from test_crm_queries import db, policies


def test_actual_policy_scope_and_pagination_survive_worker_key_change(client,policies):
    from services.crm_capabilities import queries
    access = tokens(client)['access_token']
    result = rpc(client,access,'tools/call',{'name':'list_policies','arguments':{'limit':1}}).json()['result']
    assert result['isError'] is False,result
    data = result['structuredContent']
    assert data['meta']['total_matching'] == 3
    assert data['data'][0]['id'] in {'p1','p2'}
    with patch.object(queries,'_CURSOR_KEY',b'different-worker'):
        result = rpc(client,access,'tools/call',{'name':'list_policies','arguments':{'limit':1,'cursor':data['meta']['next_cursor']}}).json()['result']
    assert result['isError'] is False
    assert result['structuredContent']['data'][0]['id'] != data['data'][0]['id']
    result = rpc(client,access,'tools/call',{'name':'list_policies','arguments':{'client_id':'b'}}).json()['result']
    assert [r['id'] for r in result['structuredContent']['data']] == ['p3']
    result = rpc(client,access,'tools/call',{'name':'list_policies','arguments':{'insurer':'sura'}}).json()['result']
    assert result['structuredContent']['data'] == []


def test_authorization_responses_identify_issuer_for_chatgpt(client):
    metadata = client.get('/.well-known/oauth-authorization-server/external').json()
    assert metadata['authorization_response_iss_parameter_supported'] is True
    response = begin(client,'profile:read')
    result = client.post('/external/authorize',data={'tx':csrf(response),'decision':'deny'},headers=HEADERS,follow_redirects=False)
    assert parse_qs(urlsplit(result.headers['location']).query)['iss'] == [BASE]
    response = begin(client,'profile:read')
    result = client.post('/external/authorize',data={'tx':csrf(response),'username':'user@test','password':'pass-test','decision':'allow','approved_scope':'profile:read'},headers=HEADERS,follow_redirects=False)
    assert parse_qs(urlsplit(result.headers['location']).query)['iss'] == [BASE]


def test_browser_forms_keep_origin_and_reject_opaque_origins(client):
    # no-referrer makes native browser form POSTs send Origin: null (Fetch spec).
    response = begin(client, 'profile:read')
    assert response.headers['referrer-policy'] == 'same-origin'
    assert client.get('/external/connections').headers['referrer-policy'] == 'same-origin'
    # Start a fresh flow after management GET replaces the flow cookie.
    response = begin(client, 'profile:read')
    data = {'tx':csrf(response),'username':'user@test','password':'pass-test',
            'decision':'allow','approved_scope':'profile:read'}
    for origin in ('null', 'https://evil.test'):
        assert client.post('/external/authorize',data=data,headers={'Origin':origin}).status_code == 403
    result = client.post('/external/authorize',data=data,headers=HEADERS,follow_redirects=False)
    assert result.status_code == 303
    assert result.headers['referrer-policy'] == 'no-referrer'
    issued = exchange(client,parse_qs(urlsplit(result.headers['location']).query)['code'][0])
    assert issued.status_code == 200
    assert issued.headers['referrer-policy'] == 'no-referrer'


def test_public_listing_and_support_do_not_need_credentials(client):
    about = client.get('/external/about')
    support = client.get('/external/support')
    assert about.status_code == support.status_code == 200
    assert 'La versión del directorio es de solo lectura' in about.text and 'permisos independientes' in about.text
    assert 'alberto.alfaro@taiico.com' in support.text
    assert 'set-cookie' not in about.headers
    assert 'set-cookie' not in support.headers


def test_form_csp_permits_only_registered_callback_and_survives_middleware(client):
    response = begin(client)
    policy = response.headers['content-security-policy']
    assert "form-action 'self' https://assistant.test/callback;" in policy
    assert 'https://other.test' not in policy
    assert oauth.headers(response).headers['content-security-policy'] == policy
    management = client.get('/external/connections')
    assert "form-action 'self';" in management.headers['content-security-policy']
    assert 'assistant.test' not in management.headers['content-security-policy']
    from fastapi import HTTPException
    with pytest.raises(HTTPException):
        oauth.headers(response, form_redirect='https://attacker.test/callback')


def test_parallel_forms_keep_independent_browser_binding(client):
    first = begin(client, 'profile:read')
    second = begin(client, 'profile:read')
    client.get('/external/connections')
    for response in (first, second):
        data = {'tx':csrf(response),'username':'user@test','password':'pass-test',
                'decision':'allow','approved_scope':'profile:read'}
        result = client.post('/external/authorize',data=data,headers=HEADERS,follow_redirects=False)
        assert result.status_code == 303
        assert client.post('/external/authorize',data=data,headers=HEADERS).status_code == 403


def test_flow_from_another_browser_is_rejected(client):
    response = begin(client, 'profile:read')
    client.cookies.clear()
    data = {'tx':csrf(response),'username':'user@test','password':'pass-test',
            'decision':'allow','approved_scope':'profile:read'}
    assert client.post('/external/authorize',data=data,headers=HEADERS).status_code == 403


def test_consent_all_scopes_uses_live_crm_permissions(client):
    from services.external_mcp.config import SCOPES
    scopes = ' '.join(SCOPES)
    issued = tokens(client, scopes)
    assert set(issued['scope'].split()) == set(SCOPES)
    credentials, profiles = identity.directory()
    original = profiles['user@test']

    def names(token):
        return {t['name'] for t in rpc(client, token).json()['result']['tools']}

    assert 'search_clients' not in names(issued['access_token'])
    assert 'add_receivable_follow_up' not in names(issued['access_token'])
    for name in ('search_clients', 'add_receivable_follow_up'):
        assert rpc(client, issued['access_token'], 'tools/call',
                   {'name': name, 'arguments': {}}).json()['result']['isError'] is True
    expanded = replace(original, module_permissions={**original.module_permissions,
                        'clientes': 'lectura', 'cobranza': 'operacion'})
    with patch.object(identity, 'directory', return_value=(credentials, {'user@test': expanded})):
        assert {'search_clients', 'add_receivable_follow_up'} <= names(issued['access_token'])
    removed = replace(original, module_permissions={})
    with patch.object(identity, 'directory', return_value=(credentials, {'user@test': removed})):
        refreshed = refresh(client, issued['refresh_token'])
        assert refreshed.status_code == 200
        renewed = refreshed.json()
        assert set(renewed['scope'].split()) == set(SCOPES)
        assert names(renewed['access_token']) == {'get_my_access'}
        assert rpc(client, renewed['access_token'], 'tools/call',
                   {'name': 'list_policies', 'arguments': {}}).json()['result']['isError'] is True
    assert client.post('/external/revoke', data={'client_id': 'assistant',
                       'token': renewed['refresh_token']}).status_code == 200
    assert rpc(client, renewed['access_token']).status_code == 401


def test_directory_client_is_read_only_even_for_operators(client, monkeypatch):
    from services.external_mcp.config import DIRECTORY_CLIENT, DIRECTORY_SCOPES, DIRECTORY_TOOLS
    callback = 'https://chatgpt.com/connector_platform_oauth_redirect'
    monkeypatch.setenv('MCP_CLIENTS_JSON', json.dumps({'taiico-chatgpt-pilot':{
        'name':'Pilot','redirect_uris':[callback]}}))
    opts = dict(client_id=DIRECTORY_CLIENT, redirect_uri='https://chatgpt.com/connector/oauth/Ak8DQoaZiR3V')
    assert begin(client,client_id=DIRECTORY_CLIENT,redirect_uri=callback).status_code == 400
    assert begin(client,resource='https://unexpected.test',**opts).status_code == 400
    assert oauth._target({}, DIRECTORY_CLIENT, settings()) == RESOURCE
    assert oauth._target({}, 'assistant', settings()) is None
    for scope in ['pending:write','receivables:write','finance:read','clients:read']:
        assert begin(client,'profile:read '+scope,**opts).status_code == 400
    op = replace(USER,module_permissions={k:'operacion' for k in USER.module_permissions})
    with patch.object(identity,'directory',return_value=({'user@test':'pass-test'},{'user@test':op})):
        form = client.get('/external/authorize',params=dict(response_type='code',
            scope=' '.join(DIRECTORY_SCOPES),state='portal',code_challenge=CHALLENGE,
            code_challenge_method='S256',**opts))
        assert 'solo permite consultas' in form.text
        result = client.post('/external/authorize',data=dict(tx=csrf(form),username='user@test',
            password='pass-test',decision='allow',approved_scope=list(DIRECTORY_SCOPES)),headers=HEADERS,follow_redirects=False)
        import html
        assert result.status_code == 200
        target = html.unescape(re.search(r'href="([^"]+)"', result.text).group(1))
        assert target.split('?')[0] == opts['redirect_uri']
        value = parse_qs(urlsplit(target).query)['code'][0]
        token = client.post('/external/token',data=dict(grant_type='authorization_code',code=value,
            code_verifier=VERIFIER,**opts)).json()['access_token']
        tools = rpc(client,token).json()['result']['tools']
        assert {t['name'] for t in tools} == DIRECTORY_TOOLS
        assert all(t['annotations']['readOnlyHint'] for t in tools)
        for name in ('get_receivable_follow_ups','create_pending_item','add_receivable_follow_up'):
            assert rpc(client,token,'tools/call',dict(name=name,arguments={})).json()['error']['code'] == -32602
