import json
from datetime import datetime, timezone, timedelta
from dataclasses import replace
from cryptography.fernet import Fernet
import pytest
from database import Client, ContactEvent, Policy
from services import contact_scope,contact_history
from services.external_mcp import identity, muse
from services.external_mcp.config import settings
from test_external_mcp import client, begin, rpc, tokens, USER
from test_contact_history import pilot


def configure(monkeypatch,scope,line='+525500000003'):
    clients=settings().clients
    clients['assistant']['muse']=dict(username=USER.username,scope=scope,line=line)
    monkeypatch.setenv('MCP_CLIENTS_JSON',json.dumps(clients))


@pytest.fixture
def setup(client,pilot,monkeypatch):
    api,factory,_=pilot
    monkeypatch.setattr(muse,'SessionLocal',factory)
    monkeypatch.setenv('MAIL_CREDENTIALS_ENCRYPTION_KEY',Fernet.generate_key().decode())
    monkeypatch.setenv('WHATSAPP_SENDER_NUMBER','+525500000099')
    credentials,profiles=identity.directory()
    profiles[USER.username]=replace(USER,module_permissions={'clientes':'lectura','contacto':'operacion'})
    with factory() as db:
        db.get(Client,'c1').phone='5500000001'
        db.query(Policy).filter(Policy.policy_number.in_(['002','004'])).delete()
        db.commit()
    return api,factory,profiles


def test_probe_has_no_read_or_import(client,setup,monkeypatch):
    api,factory,profiles=setup
    assert begin(client,'muse:probe').status_code==400
    configure(monkeypatch,'muse:probe')
    assert begin(client,'profile:read').status_code==400
    token=tokens(client,'muse:probe')['access_token']
    assert [t['name'] for t in rpc(client,token).json()['result']['tools']]==[muse.PROBE]
    for name in ('get_my_access','search_clients',muse.IMPORT):
        assert 'error' in rpc(client,token,'tools/call',dict(name=name,arguments={})).json()
    assert rpc(client,token,'tools/call',dict(name=muse.PROBE,arguments=dict(test='TAIICO-MUSE'))).json()['result']['structuredContent']==dict(connected=True,saved=False)
    configure(monkeypatch,'muse:write')
    assert rpc(client,token).status_code==401
    with factory() as db:
        assert not db.query(ContactEvent).count()


def sample():
    return dict(chat='direct',phone='+525500000001',kind='message',direction='inbound',
                source_id='test-01',occurred_at=datetime.now(timezone.utc).isoformat(),text='Mensaje ficticio',confirmed=True)


def test_import(client,setup,monkeypatch):
    api,factory,profiles=setup
    configure(monkeypatch,'muse:write')
    token=tokens(client,'muse:write')['access_token']
    data=sample()
    def send(**changes):
        return rpc(client,token,'tools/call',dict(name=muse.IMPORT,arguments={**data,**changes})).json()['result']
    assert send()['structuredContent']==dict(saved=True,status='recorded')
    assert send()['structuredContent']['status']=='duplicate'
    assert send(text='Otro')['isError']
    assert send(source_id='test-02',direction='outbound')['structuredContent']['saved']
    assert send(source_id='test-03',kind='report',direction='unknown')['structuredContent']['saved']
    rows=api.get('/communications?client_id=c1&source=Muse').json()['items']
    assert {r['direction'] for r in rows}=={'Entrante','Saliente','Registro'}
    assert all(r['username']==USER.username and not r['policy'] and r['notes']==data['text'] for r in rows)
    assert not api.get('/communications?policy=001').json()['items']
    with factory() as db:
        assert all(data['text'] not in str(e.details) for e in db.query(ContactEvent))
        assert not list(contact_history.timeline(db,contact_scope.eligible(db,profiles[USER.username])))
    configure(monkeypatch,'muse:write','+525500000004')
    assert rpc(client,token).status_code==401


def test_restrictions(client,setup,monkeypatch):
    api,factory,profiles=setup
    configure(monkeypatch,'muse:write')
    token=tokens(client,'muse:write')['access_token']
    def send(**changes):
        return rpc(client,token,'tools/call',dict(name=muse.IMPORT,arguments={**sample(),**changes})).json()['result']
    for change in [dict(confirmed=False),dict(chat='group'),dict(username='alguien'),dict(client_id='c1'),
                   dict(direction='unknown'),dict(source_id=''),dict(occurred_at='hoy'),
                   dict(occurred_at=(datetime.now(timezone.utc)-timedelta(days=366)).isoformat())]:
        assert send(**change)['isError']
    assert send(phone='+525500000099')['isError']
    assert send(phone='+525500000002')['structuredContent']['status']=='excluded'
    with factory() as db:
        db.get(Client,'c2').phone='5500000001'
        db.commit()
    assert not send()['structuredContent']['saved']
    profiles[USER.username]=USER
    assert rpc(client,token).status_code==401
    with factory() as db:
        assert not db.query(ContactEvent).count()


def test_mixed_report_is_never_policy_evidence(client,setup,monkeypatch):
    api,factory,profiles=setup
    configure(monkeypatch,'muse:write')
    token=tokens(client,'muse:write')['access_token']
    with factory() as db:
        db.get(Policy,'003').client_id='c1'
        db.get(Policy,'001').policy_number='123456'
        db.commit()
    monkeypatch.setattr(contact_scope,'portfolio_index',lambda:{'123456':('GMM','73640','RFC1')})
    def send(kind,text):
        data={**sample(),'kind':kind,'text':text}
        return rpc(client,token,'tools/call',dict(name=muse.IMPORT,arguments=data)).json()['result']['structuredContent']
    assert not send('report','Póliza 123456')['saved']
    assert not send('message','Hola')['saved']
    assert not send('message','Póliza 123456 y 999999')['saved']
    assert send('message','Póliza 123456')['saved']
    assert api.get('/communications?policy=123456').json()['items'][0]['source']=='Muse'


def test_muse_probe_with_sdk(client,setup,monkeypatch):
    import asyncio
    import httpx
    pytest.importorskip('mcp')
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client
    from test_external_mcp import RESOURCE
    configure(monkeypatch,'muse:probe')
    token=tokens(client,'muse:probe')['access_token']
    async def exercise():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=client.app),
                                     headers={'Authorization':'Bearer '+token}) as http:
            async with streamable_http_client(RESOURCE,http_client=http) as (read,write,_):
                async with ClientSession(read,write) as session:
                    await session.initialize()
                    assert [t.name for t in (await session.list_tools()).tools]==[muse.PROBE]
                    result=await session.call_tool(muse.PROBE,{'test':'TAIICO-MUSE'})
                    assert not result.isError and result.structuredContent=={'connected':True,'saved':False}
    asyncio.run(exercise())


def test_recap_scoped_task_and_retries(client,setup,monkeypatch):
    from database import ContactCase
    api,factory,profiles=setup
    actor=profiles[USER.username]
    profiles[USER.username]=replace(actor,module_permissions={**actor.module_permissions,'pendientes':'operacion','cobranza':'operacion'})
    with factory() as db:
        db.get(Policy,'001').policy_number='000123456'
        db.commit()
    monkeypatch.setattr(contact_scope,'portfolio_index',lambda:{'000123456':('GMM','73640','RFC1')})
    configure(monkeypatch,'muse:recap')
    clients=settings().clients
    clients['assistant']['muse']['targets']={'000123456':dict(client_id='c1',phone='+525500000001')}
    monkeypatch.setenv('MCP_CLIENTS_JSON',json.dumps(clients))
    token=tokens(client,'muse:recap')['access_token']
    assert [t['name'] for t in rpc(client,token).json()['result']['tools']]==[muse.RECAP]
    now=datetime.now(timezone.utc).replace(microsecond=0)
    args=dict(phone='+525500000001',chat='direct',policy='000123456',summary='Pregunta por pagos.',intent='verificar_pago',
              next_step='Revisar mensualidades.',last_message_at=now.isoformat(),confirmed=True)
    def send(**changes):
        return rpc(client,token,'tools/call',dict(name=muse.RECAP,arguments={**args,**changes})).json()['result']
    for change in [dict(phone='+525500000002'),dict(policy='123456'),dict(confirmed=False),dict(intent='cancelar'),
                   dict(next_step=''),dict(username='otro'),dict(chat='group'),dict(last_message_at='hoy')]:
        assert send(**change)['isError']
    with factory() as db:
        assert not db.query(ContactEvent).count()
    assert send()['structuredContent']['linked']
    assert send()['structuredContent']['status']=='duplicate'
    assert send(summary='Cambio')['isError']
    assert send(last_message_at=(now-timedelta(days=1)).isoformat())['structuredContent']['linked']
    with factory() as db:
        task=db.query(ContactCase).one().task
        assert len(task.metadata_json['events'])==2 and task.metadata_json['owner']==USER.username
        assert task.status=='pending' and not task.due_date
        assert db.query(ContactEvent).count()==2


@pytest.mark.parametrize('scope',['muse:recap','muse:contact'])
def test_direct_portfolio_without_fixed_targets(client,setup,monkeypatch,scope):
    from services import contact_cases as cases
    from database import ContactCase
    api,factory,profiles=setup
    monkeypatch.setattr(cases,'SessionLocal',factory)
    actor=profiles[USER.username]
    profile=replace(actor,module_permissions={**actor.module_permissions,'pendientes':'operacion','cobranza':'operacion'})
    profiles[USER.username]=profile
    configure(monkeypatch,'muse:probe')
    old=tokens(client,'muse:probe')['access_token']
    configure(monkeypatch,scope)
    clients=settings().clients
    clients['assistant']['muse']['portfolio']='direct'
    monkeypatch.setenv('MCP_CLIENTS_JSON',json.dumps(clients))
    assert rpc(client,old).status_code==401
    assert begin(client,'pending:write').status_code==400
    token=tokens(client,scope)['access_token']
    expected={muse.IDENTIFY,muse.RECAP,muse.IMPORT} if scope=='muse:contact' else {muse.RECAP}
    assert {t['name'] for t in rpc(client,token).json()['result']['tools']}==expected
    if scope=='muse:contact':
        assert rpc(client,token,'tools/call',dict(name=muse.IMPORT,arguments=sample())).json()['result']['structuredContent']['saved']
    for name in ['search_clients','get_my_access','create_pending_item',muse.PROBE]:
        assert 'error' in rpc(client,token,'tools/call',dict(name=name,arguments={})).json()
    stamp=datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    def send(**changes):
        args=dict(phone='+525500000001',chat='direct',summary='Consulta ficticia.',intent='responder',
                  next_step='Devolver respuesta.',last_message_at=stamp,confirmed=True)
        return rpc(client,token,'tools/call',dict(name=muse.RECAP,arguments={**args,**changes})).json()['result']
    assert send(phone='+525500000088')['isError']
    assert send(policy='123456')['isError']
    assert send()['structuredContent']==dict(saved=True,status='recorded',linked=True,scope='client')
    assert send()['structuredContent']['status']=='duplicate'
    task=cases.inbox(client_id='c1',profile=profile)['items'][0]
    assert task['policy']=='' and task['owner']==USER.username
    assert cases.inbox(event_id=task['events'][0],profile=profile)['items'][0]['id']==task['id']
    assert not cases.inbox(policy='001',profile=profile)['items']
    with factory() as db:
        assert cases.require_case(db,profile,task['id'],1)[1]['policy']==''
        assert db.query(ContactCase).count()==1
        db.get(Policy,'001').policy_number='123456'
        db.get(Policy,'003').client_id='c1'
        db.commit()
    monkeypatch.setattr(contact_scope,'portfolio_index',lambda:{'123456':('GMM','73640','RFC1')})
    if scope=='muse:contact':
        def message(text):
            args={**sample(),'source_id':'mixed-01','text':text}
            return rpc(client,token,'tools/call',dict(name=muse.IMPORT,arguments=args)).json()['result']['structuredContent']
        assert not message('Póliza 999999')['saved']
        assert message('¡Feliz cumpleaños!')['saved']
        assert send(summary='Póliza 999999',intent='verificar_pago')['isError']
        assert send(intent='verificar_pago')['structuredContent']['scope']=='client'
        assert send(intent='sin_pendiente',summary='Felicitación',next_step='')['structuredContent']['linked'] is False
        with factory() as db:
            assert all(not row.policy_number for row in db.query(ContactEvent))
    else:
        assert send(intent='verificar_pago')['isError']
    assert send(policy='123456',intent='verificar_pago')['structuredContent']['linked']
    assert send(policy='123456',intent='modificar_poliza')['structuredContent']['linked']
    assert len(cases.inbox(policy='123456',profile=profile)['items'])==2
    assert send(policy='123456',intent='sin_pendiente',next_step='')['structuredContent']['linked'] is False
    profiles[USER.username]=actor
    assert rpc(client,token).status_code==401


def test_identify_minimal_read_and_policy_boundaries(client,setup,monkeypatch):
    from database import ClientContact
    api,factory,profiles=setup
    actor=profiles[USER.username]
    profiles[USER.username]=replace(actor,module_permissions={**actor.module_permissions,'pendientes':'operacion'})
    configure(monkeypatch,'muse:contact')
    clients=settings().clients
    clients['assistant']['muse']['portfolio']='direct'
    monkeypatch.setenv('MCP_CLIENTS_JSON',json.dumps(clients))
    token=tokens(client,'muse:contact')['access_token']
    tools=rpc(client,token).json()['result']['tools']
    lookup=next(t for t in tools if t['name']==muse.IDENTIFY)
    assert lookup['annotations']['readOnlyHint'] and lookup['inputSchema']['required']==['phone']
    def call(**args):
        return rpc(client,token,'tools/call',dict(name=muse.IDENTIFY,arguments=args)).json()['result']
    def expect(status,phone='+525500000001',**args):
        assert call(phone=phone,**args)['structuredContent']==dict(status=status,may_record=status=='eligible')
    for args in [{},{'phone':'5500000001'},{'phone':['+525500000001']},
                 {'phone':'+525500000001','text':'contenido privado'},{'phone':'+525500000001','policy':'*'}]:
        assert call(**args)['isError']
    for phone in ['+525500000003','+525500000099','+525500000045']:
        expect('excluded',phone)
    expect('eligible')
    expect('eligible','+5215500000001')
    expect('policy_mismatch',policy='888888')
    with factory() as db:
        db.get(Client,'c2').phone='5500000001'
        db.commit()
        expect('ambiguous')
        db.get(Client,'c2').phone=None
        contact=ClientContact(client_id='c2',name='Otra persona',whatsapp='5500000001')
        db.add(contact)
        db.commit()
        expect('ambiguous')
        db.delete(contact)
        db.get(Policy,'001').policy_number='000123456'
        db.get(Policy,'003').client_id='c1'
        db.commit()
        monkeypatch.setattr(contact_scope,'portfolio_index',lambda:{'000123456':('GMM','73640','RFC1')})
        expect('eligible')
        expect('policy_mismatch',policy='123456')
        expect('eligible',policy='000123456')
        db.get(Client,'c1').identity_status='prospect'
        db.commit()
        expect('excluded')
        assert not db.query(ContactEvent).count()
    profiles[USER.username]=USER
    assert rpc(client,token).status_code==401
