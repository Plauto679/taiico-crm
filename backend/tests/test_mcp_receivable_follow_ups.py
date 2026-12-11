from dataclasses import replace
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database import AuditLog
from services import crm_capabilities as caps, collection_follow_ups as history
from services.external_mcp import identity
from test_external_mcp import client, USER, tokens, rpc, refresh


@pytest.fixture
def logdb():
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    AuditLog.__table__.create(engine)
    factory=sessionmaker(bind=engine)
    with patch.object(history,'SessionLocal',factory), patch.object(history,'visible_policies',return_value={'000123'}) as visible:
        yield factory, visible
    engine.dispose()


def operator():
    return replace(USER,module_permissions={**USER.module_permissions,'cobranza':'operacion'})


def args():
    return dict(insurer='METLIFE',branch='VIDA',policy_number='000123',request_id=str(uuid4()),
                channel='WhatsApp',outcome='Sin respuesta',comment='Se contactó al cliente; pendiente de respuesta.')


def context(profile=None,scopes=('receivables:write','receivables:read')):
    return caps.CapabilityContext(profile or operator(),'mcp',frozenset(scopes))


def test_append_replay_read_and_conflict(logdb):
    payload=args()
    saved=caps.execute('add_receivable_follow_up',payload,context())
    assert saved['saved'] is True and saved['entry']['username']=='user@test'
    assert saved['entry']['occurred_at'].endswith('+00:00')
    assert caps.execute('add_receivable_follow_up',payload,context())==saved
    read=caps.execute('get_receivable_follow_ups',{k:payload[k] for k in ('insurer','branch','policy_number')},context())
    assert read['entries']==[saved['entry']]
    assert saved['entry']['whatsapp'] is None  # Manual note is not a provider-confirmed send.
    with pytest.raises(HTTPException) as error:
        caps.execute('add_receivable_follow_up',{**payload,'comment':'Different'},context())
    assert error.value.status_code==409
    with logdb[0]() as db:
        assert db.query(AuditLog).count()==1
        assert db.query(AuditLog).one().changes_json['provenance']=={'channel':'mcp','request_id':payload['request_id']}


@pytest.mark.parametrize('ctx',[context(USER),context(scopes=('receivables:read',)),context(scopes=())])
def test_write_requires_both_scope_and_crm_operation(logdb,ctx):
    with pytest.raises(HTTPException) as error: caps.execute('add_receivable_follow_up',args(),ctx)
    assert error.value.status_code==403
    logdb[1].assert_not_called()


@pytest.mark.parametrize('changes',[{'username':'spoof'},{'comment':'  '},{'branch':'GENERAL'}, {'request_id':'bad'}, {'channel':'SMS'}, {'comment':'x'*5001}])
def test_strict_input(logdb,changes):
    with pytest.raises(HTTPException) as error: caps.execute('add_receivable_follow_up',{**args(),**changes},context())
    assert error.value.status_code==422
    logdb[1].assert_not_called()


def test_replay_rechecks_policy_scope(logdb):
    payload=args();caps.execute('add_receivable_follow_up',payload,context())
    logdb[1].return_value=set()
    with pytest.raises(HTTPException) as error: caps.execute('add_receivable_follow_up',payload,context())
    assert error.value.status_code==404


def test_different_intentions_and_users_do_not_deduplicate(logdb):
    payload=args();first=caps.execute('add_receivable_follow_up',payload,context())
    second=caps.execute('add_receivable_follow_up',{**payload,'request_id':str(uuid4())},context())
    third=caps.execute('add_receivable_follow_up',payload,context(replace(operator(),username='other@test')))
    assert len({x['entry']['id'] for x in (first,second,third)})==3


def test_oauth_and_protocol_end_to_end(client,logdb):
    with patch.object(identity,'directory',return_value=({'user@test':'pass-test'},{'user@test':operator()})):
        issued=tokens(client,'profile:read receivables:read receivables:write')
        tools=rpc(client,issued['access_token']).json()['result']['tools']
        tool=next(t for t in tools if t['name']=='add_receivable_follow_up')
        assert tool['annotations']=={'readOnlyHint':False,'destructiveHint':False,'idempotentHint':True,'openWorldHint':False}
        payload=args()
        call={'name':'add_receivable_follow_up','arguments':payload}
        result=rpc(client,issued['access_token'],'tools/call',call).json()['result']
        assert result['isError'] is False
        assert rpc(client,issued['access_token'],'tools/call',call).json()['result']==result
        conflict=rpc(client,issued['access_token'],'tools/call',{'name':call['name'],'arguments':{**payload,'comment':'other'}}).json()['result']
        assert conflict['isError'] is True and 'request_id' in conflict['content'][0]['text']
    with logdb[0]() as db: assert db.query(AuditLog).count()==1


def test_existing_read_grant_cannot_upgrade_on_refresh_or_write(client,logdb):
    with patch.object(identity,'directory',return_value=({'user@test':'pass-test'},{'user@test':operator()})):
        issued=tokens(client,'profile:read receivables:read')
        tools=rpc(client,issued['access_token']).json()['result']['tools']
        assert not any(t['name']=='add_receivable_follow_up' for t in tools)
        assert any(t['name']=='get_receivable_follow_ups' for t in tools)
        result=rpc(client,issued['access_token'],'tools/call',{'name':'add_receivable_follow_up','arguments':args()}).json()['result']
        assert result['isError'] is True
        assert refresh(client,issued['refresh_token'],scope='receivables:write').status_code==400
    assert 'receivables:write' not in identity.allowed_scopes(USER)
    logdb[1].assert_not_called()
