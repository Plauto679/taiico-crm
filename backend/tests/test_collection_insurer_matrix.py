"""Read/write scope for all collection tabs, including notices and same-number policies."""
from datetime import date
from dataclasses import replace
from unittest.mock import patch

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database import Base, Client, Policy, Payment, Product, SuraPolicyClient
from services import cobranza, collection_follow_ups as history, collection_mail as mail, collection_whatsapp as whatsapp
from services.auth import AccessProfile, PROMOTORIAS
from services.authorization import current_access_profile, require_module_access
from services.agent_scope import AgentScope
from services.collection_scope import collection_policy_numbers

CONTEXTS = [('Metlife', 'VIDA'), ('Metlife', 'GMM'), ('SURA', 'GENERAL'), ('AARCO_AXA', 'GENERAL')]


@pytest.fixture
def env(tmp_path):
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    with factory() as db:
        db.add(Client(id='client', full_name='Cliente de prueba', responsible_user_id='operator', email='test@example.test'))
        for carrier in ['metlife', 'sura', 'aarco']:
            db.add(Product(id=carrier, name=carrier, insurer_id=carrier, branch='VIDA'))
            db.add(Policy(id=carrier, policy_number=carrier, insurer_id=carrier, product_id=carrier,
                client_id='client', responsible_user_id='operator', effective_start_date=date(2024, 12, 11),
                effective_end_date=date(2027, 12, 11), premium_amount=100, payment_frequency='annual',
                metadata_json={'aarco_source': {'AGENTE': '999'}}))
            db.add(Payment(id=carrier, policy_id=carrier, client_id='client', grace_period_deadline=date(2026,12,31), expected_amount=100,
                paid_amount=0, due_date=date(2026, 12, 11), status='expected'))
        db.commit()
    actor = [AccessProfile('operator@example.test', 'admin', PROMOTORIAS, '', ('SURA',), {'cobranza':'operacion'})]
    app = FastAPI()
    app.dependency_overrides[current_access_profile] = lambda: actor[0]
    app.include_router(cobranza.router, dependencies=[Depends(require_module_access('cobranza'))])
    for router in [history.router, mail.router, whatsapp.router]: app.include_router(router, prefix='/cobranza')
    with patch.object(cobranza, 'SessionLocal', factory), patch.object(history, 'SessionLocal', factory), patch.object(mail, 'SessionLocal', factory), patch.object(whatsapp, 'SessionLocal', factory), patch.object(mail, 'ROOT', tmp_path), patch.object(mail, 'manual_renewal_smtp_settings', return_value={'sender':'operator@example.test'}), patch.object(history, 'collection_base', return_value=[{'# de Póliza':'metlife'}]), patch.object(cobranza, 'collection_base', return_value=[{'# de Póliza':'metlife'}]), patch.object(whatsapp.channel, 'prepare_draft', return_value={'id':'draft', 'recipient':'+525500000000', 'sender':'TAIICO', 'message':'Aviso'}) as wa, patch.object(whatsapp.channel, 'channel_status', return_value={'ready':False}), TestClient(app) as client:
        yield client, actor, factory, wa
    engine.dispose()


@pytest.mark.parametrize('insurer,branch', CONTEXTS)
@pytest.mark.parametrize('permission', ['lectura', 'operacion', 'ninguno'])
def test_each_tab_respects_assignment_and_operation(env, insurer, branch, permission):
    client, actor, _, wa = env
    actor[0] = replace(actor[0], aseguradoras=(insurer,), module_permissions={'cobranza':permission})
    number = {'Metlife':'metlife','SURA':'sura','AARCO_AXA':'aarco'}[insurer]
    params = {'insurer':insurer, 'branch':branch, 'policy_number':number}
    result = client.get('/cobranza/follow-ups', params=params)
    assert result.status_code == (403 if permission == 'ninguno' else 200)
    if permission != 'ninguno': assert result.json()['can_operate'] == (permission == 'operacion')
    payload = {**params, 'channel':'Otro', 'outcome':'Pagado', 'comment':''}
    assert client.post('/cobranza/follow-ups', json=payload).status_code == (201 if permission == 'operacion' else 403)
    for path in ['cancellation-mail', 'cancellation-whatsapp']:
        assert client.post('/cobranza/'+path, json=params).status_code == (200 if permission == 'operacion' else 403)
    if permission == 'operacion':
        summary = client.get('/cobranza/follow-ups', params={'insurer':insurer,'branch':branch}).json()['summaries'][number]
        assert summary['follow_up']['outcome'] == 'Pagado'
    for other, other_branch in CONTEXTS:
        if other == insurer: continue
        query = {'insurer':other,'branch':other_branch,'policy_number':{'Metlife':'metlife','SURA':'sura','AARCO_AXA':'aarco'}[insurer]}
        assert client.get('/cobranza/follow-ups', params=query).status_code == 403
        assert client.post('/cobranza/follow-ups', json={**payload,**query}).status_code == 403
        assert client.post('/cobranza/cancellation-mail', json=query).status_code == 403
        assert client.post('/cobranza/cancellation-whatsapp', json=query).status_code == 403


@pytest.mark.parametrize('insurer', ['SURA','AARCO_AXA'])
def test_non_metlife_table_and_follow_ups_use_same_portfolio(env, insurer):
    client, actor, _, _ = env
    actor[0] = replace(actor[0], aseguradoras=(insurer,))
    rows = client.get('/cobranza/vida', params={'insurer':insurer}).json()
    assert len(rows) == 1
    assert rows[0]['Inicio Vigencia'] == '2024-12-11'
    assert rows[0]['Pagado Hasta'] is None
    assert client.get('/cobranza/follow-ups', params={'insurer':insurer,'branch':'GENERAL','policy_number':{'Metlife':'metlife','SURA':'sura','AARCO_AXA':'aarco'}[insurer]}).status_code == 200
    actor[0] = replace(actor[0], aseguradoras=('METLIFE',))
    assert client.get('/cobranza/vida', params={'insurer':insurer}).json() == []


def test_agent_cannot_reuse_metlife_number_for_other_carriers(env):
    client, actor, factory, _ = env
    actor[0] = replace(actor[0], role='agente', aseguradoras=('METLIFE','SURA','AARCO'))
    agent = AgentScope('RFC','Agent','TAIICO',frozenset({'123'}),frozenset({'METLIFE','SURA','AARCO'}))
    with patch('services.collection_scope.resolve_agent_scope', return_value=agent), patch('services.collection_scope.profile_policy_numbers', return_value=frozenset({'metlife','sura','aarco'})):
        with factory() as db:
            assert collection_policy_numbers(db,'Metlife',actor[0]) == {'metlife','sura','aarco'}
            assert collection_policy_numbers(db,'SURA',actor[0]) == set()
            assert collection_policy_numbers(db,'AARCO_AXA',actor[0]) == set()
        for insurer in ['SURA','AARCO_AXA']:
            assert client.get('/cobranza/vida',params={'insurer':insurer}).json() == []
            assert client.get('/cobranza/follow-ups',params={'insurer':insurer,'branch':'GENERAL','policy_number':{'Metlife':'metlife','SURA':'sura','AARCO_AXA':'aarco'}[insurer]}).status_code == 404
        with factory() as db:
            db.get(Policy,'aarco').metadata_json={'aarco_source':{'AGENTE':'123'}}
            db.commit()
        assert len(client.get('/cobranza/vida',params={'insurer':'AARCO_AXA'}).json()) == 1


def test_sura_agent_requires_unique_policy_identity_and_linked_client(env):
    _, actor, factory, _ = env
    actor[0] = replace(actor[0], role='agente', aseguradoras=('SURA',))
    agent = AgentScope('RFC','Agent','TAIICO',frozenset({'123'}),frozenset({'SURA'}))
    summary = {'id':'canonical','policy_number':'sura','policy_key':'19 / 420 / sura','agent_codes':['123']}
    with factory() as db:
        db.add(SuraPolicyClient(policy_id='canonical', client_id='client', agent_codes=['123'], source_names=[]))
        db.commit()
        with patch('services.collection_scope.resolve_agent_scope', return_value=agent), patch('services.sura_emision.applied_loads', return_value=[]), patch('services.sura_emision.policies_from', return_value={'canonical':summary}) as source:
            assert collection_policy_numbers(db, 'SURA', actor[0]) == {'sura'}
            summary['agent_codes'] = ['123','999']
            assert collection_policy_numbers(db, 'SURA', actor[0]) == set()
            summary['agent_codes'] = ['123']
            source.return_value = {'canonical':summary, 'another':{**summary,'id':'another','policy_key':'20 / 420 / sura'}}
            assert collection_policy_numbers(db, 'SURA', actor[0]) == set()
            source.return_value = {'canonical':summary}
            db.get(SuraPolicyClient, 'canonical').issue = 'Ambiguous client'
            assert collection_policy_numbers(db, 'SURA', actor[0]) == set()
