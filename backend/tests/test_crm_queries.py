from dataclasses import replace
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from database import Policy, Product, Renewal
from services import crm_capabilities as caps, plauto, renovaciones, pendientes, polizas
from services.crm_capabilities import queries
from services.auth import AccessProfile
from test_plauto import db, profile

PERIOD = {'date_from': '2026-12-01', 'date_to': '2026-12-31'}
CASES = [
    ('list_policies', 'polizas', 'policies:read', {}),
    ('list_renewals', 'renovaciones', 'renewals:read', {**PERIOD, 'insurer': 'METLIFE'}),
    ('list_receivables', 'cobranza', 'receivables:read', {**PERIOD, 'branch': 'VIDA'}),
    ('list_pending_items', 'pendientes', 'pending:read', {**PERIOD, 'source': 'emision-servicios'}),
]


def user(module, **kwargs):
    return replace(profile(), module_permissions={module: 'lectura'}, aseguradoras=('METLIFE',), **kwargs)


def call(name, args, person):
    return caps.execute(name, args, caps.CapabilityContext(person))


@pytest.fixture
def policies(db):
    with db() as session:
        session.add(Product(id='prod_met_vida', name='Vida', insurer_id='metlife', branch='VIDA'))
        for key, client, insurer in [('p1', 'a', 'metlife'), ('p2', 'a', 'metlife'), ('p3', 'b', 'metlife'), ('p4', 'a', 'sura')]:
            session.add(Policy(id=key, policy_number=key, client_id=client, insurer_id=insurer,
                               product_id='prod_met_vida', effective_start_date=date(2026,1,1),
                               effective_end_date=date(2026,12,15), premium_amount=100,
                               payment_frequency='annual', responsible_user_id='owner'))
            session.add(Renewal(id='r'+key, original_policy_id=key, client_id=client,
                                renewal_deadline=date(2026,12,15), insurer_response='Revision Manual Necesaria'))
        session.commit()
    return db


@pytest.mark.parametrize('name,module,scope,args', CASES)
def test_module_and_delegated_scope_both_required(name, module, scope, args):
    with patch.dict(queries.HANDLERS, {name: lambda a, c: {'ok': True}}):
        assert call(name, args, user(module)) == {'ok': True}
        with pytest.raises(HTTPException) as denied:
            call(name, args, profile())
        assert denied.value.status_code == 403
        with pytest.raises(HTTPException) as denied:
            caps.execute(name, args, caps.CapabilityContext(user(module), 'mcp'))
        assert denied.value.status_code == 403
        assert caps.execute(name, args, caps.CapabilityContext(user(module), 'mcp', frozenset([scope]))) == {'ok': True}


def test_policy_scope_filters_and_pages(policies):
    person = user('polizas')
    result = call('list_policies', {'limit': 1}, person)
    assert result['meta']['total_matching'] == 3
    assert result['meta']['partial'] is True
    other = call('list_policies', {'limit': 1, 'cursor': result['meta']['next_cursor']}, person)
    assert {result['data'][0]['id'], other['data'][0]['id']} == {'p1', 'p2'}
    third = call('list_policies', {'limit': 1, 'cursor': other['meta']['next_cursor']}, person)
    assert third['data'][0]['id'] == 'p3'
    assert third['meta']['next_cursor'] is None
    # Explicit insurer access includes clients from another promotoria.
    assert [r['id'] for r in call('list_policies', {'client_id': 'b'}, person)['data']] == ['p3']
    assert call('list_policies', {'insurer': 'sura'}, person)['data'] == []
    assert [r['id'] for r in call('list_policies', {'policy_number': 'p3'}, person)['data']] == ['p3']
    assert call('list_policies', {'policy_number': 'p4'}, person)['data'] == []
    assert call('list_policies', {'status': 'cancelled'}, person)['data'] == []
    assert result['data'][0]['premium_amount'] == '100.00'
    assert 'email' not in result['data'][0]


def test_agent_policy_scope(policies):
    person = replace(user('polizas'), role='agente', rfc='AGENT')
    with patch.object(polizas, 'profile_policy_numbers', return_value=frozenset(['p2'])):
        assert [r['id'] for r in call('list_policies', {}, person)['data']] == ['p2']


def test_cursor_tampering_identity_filters_and_snapshot(policies):
    person = user('polizas')
    cursor = call('list_policies', {'limit': 1}, person)['meta']['next_cursor']
    for args, actor in [({'limit': 1, 'cursor': cursor+'x'}, person),
                        ({'limit': 1, 'cursor': cursor, 'status': 'in_force'}, person),
                        ({'limit': 1, 'cursor': cursor}, replace(person, username='other')),
                        ({'limit': 1, 'cursor': cursor}, replace(person, promotorias=('EKILIBRA',)))]:
        with pytest.raises(HTTPException) as error:
            call('list_policies', args, actor)
        assert error.value.status_code == 409
    with policies() as session:
        session.get(Policy, 'p1').premium_amount = 200
        session.commit()
    with pytest.raises(HTTPException) as error:
        call('list_policies', {'limit': 1, 'cursor': cursor}, person)
    assert error.value.status_code == 409


def test_renewals_use_real_source_scope_and_strip_document_contact(policies):
    agents = {(p, '2026-12-15'): {'AGENTE': agent} for p, agent in [('p1','1'),('p2','1'),('p3','2')]}
    with patch.object(renovaciones, 'SessionLocal', policies), patch.object(renovaciones, 'metlife_vida_agents', return_value=agents), patch.object(renovaciones, 'promotoria_by_agent_key', return_value={'1':'TAIICO','2':'EKILIBRA'}):
        args = {**PERIOD, 'insurer': 'METLIFE', 'branch': 'VIDA'}
        result = call('list_renewals', args, user('renovaciones'))
        assert {r['policy_number'] for r in result['data']} == {'p1', 'p2'}
        assert all('EXPEDIENTE' not in r and 'Email' not in r for r in result['data'])
        assert result['meta']['date_field'] == 'renewal_deadline'
        assert call('list_renewals', {**args, 'date_from':'2026-12-16'}, user('renovaciones'))['data'] == []
        agent = replace(user('renovaciones'), role='agente', rfc='AGENT')
        with patch.object(renovaciones, 'profile_allows_agent_key', side_effect=lambda p,k: k == '2'):
            assert [r['policy_number'] for r in call('list_renewals', args, agent)['data']] == ['p3']


def test_pending_scope_dates_projection_and_agent(db):
    rows = [{'id': str(i), 'history': [{'update': 'secret'}], 'summary': {
        'Promotoria': scope, 'RFC Agente': agent, 'Poliza':'p'+str(i), 'Estatus actual':'Pendiente Taiico',
        'Fecha Inicio': day, 'Asegurado':'Client', 'Diagnóstico':'sensitive'}}
        for i, scope, agent, day in [(1,'TAIICO','A','01/12/2026'),(2,'EKILIBRA','B','02/12/2026'),
                                     (3,'TAIICO','A','01/11/2026'),(4,'TAIICO','A','')]]
    args = {**PERIOD, 'source':'emision-servicios'}
    with patch.object(pendientes, 'load_pending_source', return_value={'rows':rows}):
        result = call('list_pending_items', args, user('pendientes'))
        assert [r['id'] for r in result['data']] == ['1']
        assert 'secret' not in str(result) and 'sensitive' not in str(result)
        agent = replace(user('pendientes'), role='agente', rfc='B')
        with patch.object(pendientes, 'resolve_agent_scope', return_value=SimpleNamespace(rfc='B',keys={'2'})):
            assert [r['id'] for r in call('list_pending_items', args, agent)['data']] == ['2']


@pytest.mark.parametrize('bad', [{'date_from':'2026-02-30'}, {'date_to':'2026-11-01'}, {'limit':101}, {'limit':True}, {'role':'admin'}])
def test_invalid_contract_fails_before_source_read(bad):
    with patch.object(renovaciones, 'load_upcoming_renewals') as read:
        with pytest.raises(HTTPException) as error:
            call('list_renewals', {**PERIOD, 'insurer':'METLIFE', **bad}, user('renovaciones'))
        assert error.value.status_code == 422
        read.assert_not_called()


def test_unsupported_insurer_branch_rejected_before_read():
    with patch.object(renovaciones, 'load_upcoming_renewals') as read:
        with pytest.raises(HTTPException) as error:
            call('list_renewals', {**PERIOD, 'insurer':'SURA','branch':'VIDA'}, user('renovaciones'))
        assert error.value.status_code == 422
        read.assert_not_called()


def test_plauto_supports_module_only_users(db):
    person = user('polizas')
    assert plauto.status(person)['available']
    assert not plauto.status(person)['can_search_clients']
    with patch.dict(queries.HANDLERS, {'list_policies': lambda a,c: {'data':[]}}):
        assert plauto.execute_tool('list_policies', {}, person) == {'data':[]}
    with pytest.raises(HTTPException) as error:
        plauto.search_clients('Ana', person)
    assert error.value.status_code == 403


from test_metlife_collection_base import base
from services import metlife_collection_base


@pytest.mark.parametrize('branch', ['VIDA', 'GMM'])
def test_receivables_canonical_date_and_scope(base, branch):
    args = {'date_from':'2026-09-15', 'date_to':'2026-09-15', 'branch':branch}
    person = user('cobranza')
    result = call('list_receivables', args, person)
    assert [r['policy_number'] for r in result['data']] == ['000123']
    assert result['data'][0]['modal_premium'] == '1000.0'
    assert result['meta']['date_field'] == 'paid_until'
    assert result['meta']['source_updated_at'] is None
    assert call('list_receivables', args, replace(person, promotorias=('EKILIBRA',)))['data'] == []
    assert call('list_receivables', args, replace(person, aseguradoras=('SURA',)))['data'] == []
    agent = replace(person, role='agente', rfc='AGENT')
    with patch.object(metlife_collection_base, 'profile_allows_agent_key', return_value=False):
        assert call('list_receivables', args, agent)['data'] == []


def test_pending_commercial_uses_authorized_service_and_omits_free_text():
    person = user('pendientes')
    with patch.object(pendientes, 'list_commercial_pending', return_value={'rows':[
        {'id':'1','status':'pending','due_date':'2026-12-10','description':'private','title':'private'},
        {'id':'2','status':'pending','due_date':'2026-11-10'}]}) as read:
        result = call('list_pending_items', {**PERIOD,'source':'commercial'}, person)
    read.assert_called_once_with(person)
    assert [r['id'] for r in result['data']] == ['1']
    assert 'private' not in str(result)
    assert result['meta']['date_field'] == 'due_date'


def test_cursor_expiry(policies):
    person = user('polizas')
    with patch.object(queries.time, 'time', return_value=1000):
        cursor = call('list_policies', {'limit':1}, person)['meta']['next_cursor']
    with patch.object(queries.time, 'time', return_value=2000):
        with pytest.raises(HTTPException) as error:
            call('list_policies', {'limit':1,'cursor':cursor}, person)
    assert error.value.status_code == 409


def test_model_can_consult_policies_without_clients_permission(policies, monkeypatch):
    from unittest.mock import MagicMock
    monkeypatch.setenv('OPENAI_API_KEY', 'test')
    monkeypatch.setenv('PLAUTO_MODEL', 'test')
    first, second = MagicMock(), MagicMock()
    first.json.return_value = {'output':[{'type':'function_call', 'name':'list_policies', 'call_id':'1', 'arguments':'{}'}]}
    second.json.return_value = {'output':[{'type':'message','content':[{'type':'output_text','text':'Dos pólizas autorizadas.'}]}]}
    with patch.object(plauto.httpx, 'Client') as client:
        client.return_value.__enter__.return_value.post.side_effect = [first,second]
        result = plauto.chat(plauto.ChatRequest(message='Consulta mis pólizas'), user('polizas'))
    assert result['answer'] == 'Dos pólizas autorizadas.'
    assert result['sources'][0]['url'] == '/polizas'
    tools = client.return_value.__enter__.return_value.post.call_args.kwargs['json']['tools']
    assert 'list_policies' in [t['name'] for t in tools]
    assert 'search_clients' not in [t['name'] for t in tools]


def test_renewal_source_failure_is_not_reported_as_empty(policies):
    with patch.object(renovaciones, 'SessionLocal', policies), patch.object(renovaciones, 'metlife_vida_agents', side_effect=RuntimeError('private source detail')):
        with pytest.raises(HTTPException) as error:
            call('list_renewals', {**PERIOD,'insurer':'METLIFE','branch':'VIDA'}, user('renovaciones'))
        assert error.value.status_code == 502
        assert 'private' not in error.value.detail
