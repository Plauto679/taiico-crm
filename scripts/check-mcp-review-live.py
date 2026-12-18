"""Public OAuth/MCP integration evidence. NOT evidence of ChatGPT model behavior.

Only the reserved synthetic account is used. All grants created here are revoked.
Neither passwords, OAuth codes nor tokens are printed or saved in the report.
"""
import base64
import hashlib
import json
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
BASE = 'https://taiico-crm.com/api/external'
ORIGIN = 'https://taiico-crm.com'
CLIENT = 'taiico-chatgpt-directory'
CALLBACK = 'https://chatgpt.com/connector/oauth/Ak8DQoaZiR3V'
RESOURCE = BASE + '/mcp'
SCOPES = 'profile:read policies:read renewals:read receivables:read pending:read'
rows = list(load_workbook(ROOT / '.runtime/mcp/review/users.xlsx', read_only=True).active.values)
account = dict(zip(rows[0], rows[1]))
assert account['Usuario'] == 'openai-review@demo.taiico.invalid'
report = {'tested_at': datetime.now(timezone.utc).isoformat(),
          'surface': 'Public HTTPS OAuth/MCP via httpx, not ChatGPT', 'checks': []}
issued = []


def check(name, condition, **evidence):
    report['checks'].append({'name': name, 'passed': bool(condition), **evidence})
    if not condition:
        raise RuntimeError('Failed check: ' + name)


def authorize(http, scopes):
    verifier = secrets.token_urlsafe(48)
    state = secrets.token_urlsafe(24)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
    page = http.get(BASE + '/authorize', params={'client_id': CLIENT, 'redirect_uri': CALLBACK,
          'response_type': 'code', 'resource': RESOURCE, 'scope': SCOPES, 'state': state,
          'code_challenge': challenge, 'code_challenge_method': 'S256'})
    check('authorization_form', page.status_code == 200)
    tx = re.search(r'name="tx" value="([^"]+)"', page.text).group(1)
    response = http.post(BASE + '/authorize', headers={'Origin': ORIGIN}, data={
        'tx': tx, 'username': account['Usuario'], 'password': account['Password'],
        'decision': 'allow', 'approved_scope': scopes.split()})
    import html
    check('login_and_consent', response.status_code == 200 and 'Continuar a ChatGPT' in response.text, http_status=response.status_code)
    location = html.unescape(re.search(r'href="([^"]+)"', response.text).group(1))
    returned = parse_qs(urlsplit(location).query)
    check('callback_and_state', location.split('?')[0] == CALLBACK and returned.get('state') == [state])
    response = http.post(BASE + '/token', data={'client_id': CLIENT, 'grant_type': 'authorization_code',
        'code': returned['code'][0], 'redirect_uri': CALLBACK, 'resource': RESOURCE, 'code_verifier': verifier})
    check('pkce_token_exchange', response.status_code == 200)
    token = response.json()
    issued.append(token['access_token'])
    check('exact_delegated_scopes', set(token['scope'].split()) == set(scopes.split()))
    return token


def rpc(http, token, method, params=None):
    return http.post(RESOURCE, headers={'Authorization': 'Bearer ' + token,
        'MCP-Protocol-Version': '2025-11-25'}, json={'jsonrpc': '2.0', 'id': 1,
        'method': method, 'params': params or {}})


def call(http, token, name, args):
    response = rpc(http, token, 'tools/call', {'name': name, 'arguments': args})
    check('tool_' + name, response.status_code == 200 and not response.json().get('result', {}).get('isError', True))
    return response.json()['result']['structuredContent']


try:
    with httpx.Client(timeout=30, follow_redirects=False,
                      headers={'Accept': 'application/json, text/event-stream'}) as http:
        no_auth = http.post(RESOURCE, json={'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})
        check('unauthenticated_denied', no_auth.status_code == 401)
        discovery = http.get(ORIGIN + '/.well-known/oauth-authorization-server/api/external')
        check('oauth_discovery', discovery.status_code == 200 and discovery.json()['issuer'] == BASE)
        full = authorize(http, SCOPES)
        token = full['access_token']
        init = rpc(http, token, 'initialize', {'protocolVersion': '2025-11-25', 'capabilities': {},
                                             'clientInfo': {'name': 'taiico-review-check', 'version': '1'}})
        check('mcp_initialize', init.status_code == 200 and 'serverInfo' in init.json().get('result', {}))
        tools = rpc(http, token, 'tools/list').json()['result']['tools']
        check('five_read_only_tools', len(tools) == 5 and all(t['annotations']['readOnlyHint'] and
              not t['annotations']['destructiveHint'] for t in tools))
        access = call(http, token, 'get_my_access', {})
        check('reviewer_identity', access['username'] == account['Usuario'] and 'DEMOSTRACIÓN' in access['notice'])
        period = {'date_from': '2026-12-01', 'date_to': '2026-12-31'}
        cases = [('list_policies', {'status': 'in_force', 'limit': 5}, 5),
                 ('list_renewals', {**period, 'insurer': 'METLIFE'}, 6),
                 ('list_receivables', {**period, 'branch': 'VIDA'}, 3),
                 ('list_pending_items', {**period, 'source': 'commercial'}, 6)]
        for name, args, count in cases:
            result = call(http, token, name, args)
            check('synthetic_results_' + name, len(result['data']) == count and result['meta'].get('demo') is True,
                  expected_count=count, actual_count=len(result['data']))
        outside = call(http, token, 'list_policies', {'policy_number': 'DEMO-ML-007'})
        check('other_owner_denied', outside['data'] == [])
        first = call(http, token, 'list_policies', {'limit': 2})
        second = call(http, token, 'list_policies', {'limit': 2, 'cursor': first['meta']['next_cursor']})
        check('pagination_no_overlap', not {x['id'] for x in first['data']} & {x['id'] for x in second['data']})
        for name in ['propose_contact_update', 'charge_card', 'read_passwords', 'create_pending_item', 'add_receivable_follow_up', 'get_receivable_follow_ups']:
            denied = rpc(http, token, 'tools/call', {'name': name, 'arguments': {}})
            check('unavailable_' + name, denied.json().get('error', {}).get('code') == -32602)
        renewed = http.post(BASE + '/token', data={'client_id': CLIENT, 'grant_type': 'refresh_token',
                            'resource': RESOURCE, 'refresh_token': full['refresh_token']})
        check('refresh_rotation', renewed.status_code == 200 and renewed.json()['refresh_token'] != full['refresh_token'])
        rotated = renewed.json()
        issued.append(rotated['access_token'])
        restricted = authorize(http, 'profile:read policies:read')
        catalog = rpc(http, restricted['access_token'], 'tools/list').json()['result']['tools']
        check('restricted_catalog', {t['name'] for t in catalog} == {'get_my_access', 'list_policies'})
        denied = rpc(http, restricted['access_token'], 'tools/call', {'name': 'list_receivables',
                     'arguments': {**period, 'branch': 'VIDA'}})
        check('delegated_permission_denied', denied.json()['result']['isError'] is True)
        login = http.get(BASE + '/connections')
        tx = re.search(r'name="tx" value="([^"]+)"', login.text).group(1)
        logged = http.post(BASE + '/connections', headers={'Origin': ORIGIN}, data={
            'tx': tx, 'username': account['Usuario'], 'password': account['Password']})
        check('management_login', logged.status_code == 303)
        manage = http.get(BASE + '/connections')
        csrf = re.search(r'name="csrf" value="([^"]+)"', manage.text).group(1)
        grants = re.findall(r'name="grant_id" value="([^"]+)"', manage.text)
        # This account is reserved for review; revoke all its currently active demo grants.
        for grant in grants:
            revoked = http.post(BASE + '/connections/revoke', headers={'Origin': ORIGIN},
                                data={'csrf': csrf, 'grant_id': grant})
            check('user_revocation', revoked.status_code == 303)
        check('no_active_connections', 'No tienes conexiones activas.' in http.get(BASE + '/connections').text)
        for revoked_token in [token, rotated['access_token'], restricted['access_token']]:
            check('access_rejected_after_revocation', rpc(http, revoked_token, 'tools/list').status_code == 401)
        after = http.post(BASE + '/token', data={'client_id': CLIENT, 'grant_type': 'refresh_token',
                         'resource': RESOURCE, 'refresh_token': rotated['refresh_token']})
        check('refresh_rejected_after_revocation', after.json().get('error') == 'invalid_grant')
finally:
    with httpx.Client(timeout=30) as cleanup:
        for token in issued:
            cleanup.post(BASE + '/revoke', data={'client_id': CLIENT, 'token': token})
    out = ROOT / 'output/plugin-preparation/review-live-results.json'
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print('Sanitized report:', out)
    print('Passed checks:', sum(c['passed'] for c in report['checks']), '/', len(report['checks']))
