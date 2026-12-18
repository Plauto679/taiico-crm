from dataclasses import replace
from uuid import uuid4
import hashlib
import hmac
import json
import time
import pytest
from cryptography.fernet import Fernet
from database import Client, Policy, ContactEvent
from services import contact_whatsapp as wa
from services.authorization import current_access_profile
from test_contact_history import ADMIN, pilot

NUMBER='525512345678'
BASE='/communications/whatsapp/'


@pytest.fixture
def line(pilot,monkeypatch,tmp_path):
    api,factory,app=pilot
    app.include_router(wa.router)
    monkeypatch.delenv('WHATSAPP_CONTACT_PHONE_ID',raising=False)
    monkeypatch.setattr(wa,'ROOT',tmp_path/'wa')
    monkeypatch.setattr(wa,'SessionLocal',factory)
    monkeypatch.setattr(wa,'get_access_profile',lambda u: ADMIN)
    monkeypatch.setenv('MAIL_CREDENTIALS_ENCRYPTION_KEY',Fernet.generate_key().decode())
    for k,v in dict(PHONE_NUMBER_ID='55',BUSINESS_ACCOUNT_ID='88',APP_SECRET='abc',VERIFY_TOKEN='verify',
                    ACCESS_TOKEN='mock',API_VERSION='v25.0',SENDER_NUMBER='+525599998888',SCOPE_USER='ana',
                    TEST_MODE='true',TEST_ALLOWLIST=NUMBER,CONTACT_ENABLED='true',SEND_ENABLED='true',
                    LOCAL_WHISPER_DIR='').items():
        monkeypatch.setenv('WHATSAPP_'+k,v)
    with factory() as db:
        db.get(Client,'c1').phone='5512345678'
        db.query(Policy).filter(Policy.policy_number.in_(['002','004'])).delete()
        db.commit()
    return api,factory,app


def receive(api,msg=None,states=None,line='55'):
    data={'object':'whatsapp_business_account','entry':[{'id':'88','changes':[{'field':'messages','value':{
        'metadata':{'phone_number_id':line},'messages':[msg] if msg else [],'statuses':states or []}}]}]}
    raw=json.dumps(data).encode()
    signature='sha256='+hmac.new(b'abc',raw,hashlib.sha256).hexdigest()
    assert api.post(wa.CALLBACK,content=raw,headers={'x-hub-signature-256':signature}).status_code==200


def message():
    return {'id':'incoming','from':NUMBER,'timestamp':str(int(time.time())),'type':'text','text':{'body':'Mi póliza'}}


def test_signature_line_and_shared_phone(line):
    api,factory,_=line
    assert api.get(wa.CALLBACK).status_code==403
    assert api.get(wa.CALLBACK+'?hub.mode=subscribe&hub.verify_token=verify&hub.challenge=123').text=='123'
    assert api.post(wa.CALLBACK,content=b'{}').status_code==403
    receive(api,message(),line='66')
    receive(api,{**message(),'from':'525511111111'})
    with factory() as db:
        db.get(Client,'c2').phone=NUMBER
        db.commit()
    receive(api,message())
    with factory() as db:
        assert db.query(ContactEvent).count()==0


def test_reply_and_receipts(line,monkeypatch):
    api,factory,app=line
    receive(api,message())
    receive(api,message())
    rows=api.get('/communications?source=WhatsApp').json()['items']
    assert len(rows)==1 and rows[0]['notes']=='Mi póliza' and not rows[0]['username']
    path=BASE+rows[0]['id']
    payload=dict(request_id=str(uuid4()),text='Respuesta',consent=True)
    assert api.post(path+'/reply',json=payload).status_code==403
    assert api.post(path+'/claim').is_success
    app.dependency_overrides[current_access_profile]=lambda:replace(ADMIN,username='otra')
    assert api.post(path+'/claim').status_code==409
    app.dependency_overrides[current_access_profile]=lambda:ADMIN
    calls=[]
    def post(url,**kwargs):
        calls.append(kwargs['json'])
        return wa.httpx.Response(200,request=wa.httpx.Request('POST',url),json={'messages':[{'id':'sent-id'}]})
    monkeypatch.setattr(wa.httpx,'post',post)
    assert api.post(path+'/reply',json={**payload,'consent':False}).status_code==422
    assert api.post(path+'/reply',json=payload).is_success
    assert api.post(path+'/reply',json=payload).status_code==409
    assert len(calls)==1 and calls[0]['to']==NUMBER
    receive(api,states=[dict(id='sent-id',status=s,recipient_id=NUMBER) for s in ('delivered','read','sent')])
    rows=api.get('/communications?source=WhatsApp').json()['items']
    assert len(rows)==2 and rows[0]['outcome']=='Leído' and rows[0]['username']=='ana'
    with factory() as db:
        assert all('Respuesta' not in str(r.details) for r in db.query(ContactEvent))


def test_audio_and_expiry(line,monkeypatch):
    api,_,app=line
    monkeypatch.setattr(wa,'media_bytes',lambda c,m:b'audio-demo')
    receive(api,{**message(),'timestamp':str(int(time.time())-90000),'type':'audio','audio':{'id':'1234'}})
    row=api.get('/communications?source=WhatsApp').json()['items'][0]
    path=BASE+row['id']
    assert api.get(path+'/media').content==b'audio-demo'
    assert api.post(path+'/claim').is_success
    assert api.post(path+'/transcript',json={'text':'Prueba'}).is_success
    assert api.get('/communications?source=WhatsApp').json()['items'][0]['notes']=='Prueba'
    assert api.post(path+'/reply',json=dict(request_id=str(uuid4()),text='test',consent=True)).status_code==409
    app.dependency_overrides[current_access_profile]=lambda:replace(ADMIN,role='agente')
    assert api.get(path+'/media').status_code==403
    assert api.get(BASE+'status').status_code==403


def test_contact_line_never_uses_legacy_access_token(monkeypatch):
    monkeypatch.setenv('WHATSAPP_CONTACT_PHONE_ID','55')
    monkeypatch.setenv('WHATSAPP_CONTACT_WABA_ID','88')
    monkeypatch.setenv('WHATSAPP_ACCESS_TOKEN','old')
    monkeypatch.delenv('WHATSAPP_CONTACT_ACCESS_TOKEN',raising=False)
    c=wa.config()
    assert not c['token'] and c['phone_id']=='55' and c['business_account_id']=='88'


def test_mexico_wa_id_matches_without_changing_reply_number(line):
    api,factory,_=line
    mx='521'+NUMBER[2:]
    receive(api,{**message(),'from':mx})
    row=api.get('/communications?source=WhatsApp').json()['items'][0]
    assert row['sender']=='+'+mx and row['client_id']=='c1'
    with factory() as db:
        db.get(Client,'c2').phone='+'+mx
        db.commit()
        assert not wa.resolve(db,ADMIN,NUMBER)
        assert not wa.resolve(db,ADMIN,mx)
    assert wa.identity('+525560960157')==wa.identity('+5215560960157')
    assert wa.identity('+15560960157')!=wa.identity('+525560960157')


def test_reception_probe_is_signed_scoped_and_never_creates_history(line):
    import json
    api,factory,_=line
    wa.ROOT.mkdir()
    msg=message()
    stamp=int(msg['timestamp'])
    marker=wa.ROOT/'probe.json'
    marker.write_text(json.dumps(dict(start=stamp-10,end=stamp+60,digest=wa.digest('55|'+NUMBER+'|mi póliza'))))
    receive(api,msg,line='999')
    receive(api,{**msg,'from':'525511111111'})
    assert 'received' not in json.loads(marker.read_text())
    receive(api,msg)
    receive(api,msg)
    assert 'received' in json.loads(marker.read_text())
    assert NUMBER not in marker.read_text() and 'póliza' not in marker.read_text()
    with factory() as db:
        assert db.query(ContactEvent).count()==0


@pytest.mark.parametrize('automatic',[False,True])
def test_claimed_message_ai_auto_task(line,monkeypatch,automatic):
    from services import ai_observation as obs, ai_analysis as ai, contact_cases as cases
    from database import AIRun,ContactCase
    from test_contact_cases import P
    from datetime import datetime,timedelta,timezone
    api,factory,app=line
    for service in (obs,cases):
        monkeypatch.setattr(service,'SessionLocal',factory)
    monkeypatch.setattr(obs,'get_access_profile',lambda _:P)
    monkeypatch.setattr(wa,'get_access_profile',lambda _:P)
    monkeypatch.setenv('WHATSAPP_SEND_ENABLED','false')
    monkeypatch.setenv('OPENAI_API_KEY','fake')
    monkeypatch.setattr(wa.httpx,'post',lambda *a,**kw:pytest.fail('Unexpected send'))
    app.dependency_overrides[current_access_profile]=lambda:P
    app.include_router(obs.router)
    app.include_router(cases.router)
    before=datetime.now(timezone.utc).replace(tzinfo=None)-timedelta(seconds=5)
    monkeypatch.setattr(obs,'now',lambda:before)
    calls=[]
    def infer(client,model,content):
        calls.append(content)
        assert NUMBER not in content and 'Mi póliza' in content
        response=dict(categories=['Atención'],summary='Solicita una copia de su póliza.',review=False,
                      suggestions=[dict(intent='enviar_poliza',operation='crear',waiting_for='TAIICO',evidence=[1],deadline_text=None)])
        return json.dumps(response),dict(model=model,usd=.001,ms=1,input_tokens=1,output_tokens=1)
    monkeypatch.setattr(ai,'infer',infer)
    assert api.patch('/ai/settings',json=dict(revision=0,authorize_text=True,
        policy=dict(mode='acciones',assign_whatsapp=automatic,automatic_intents=['enviar_poliza']))).is_success
    msg=message()
    msg['text']['body']='Mi póliza 001, ¿me envías una copia?'
    receive(api,msg)
    row=api.get('/communications?source=WhatsApp').json()['items'][0]
    monkeypatch.setattr(obs,'now',lambda:before+timedelta(seconds=15))
    if automatic:
        assert row['mine']
    else:
        obs.tick()
        assert not calls
        assert api.post(BASE+row['id']+'/claim').is_success
    obs.tick()
    receive(api,msg)
    obs.tick()
    assert len(calls)==1
    with factory() as db:
        assert db.query(AIRun).one().state=='listo'
        assert db.query(ContactCase).one().intent=='enviar_poliza'
    task=api.get('/contact-cases').json()['items'][0]
    assert task['owner']==P.username and task['events']==[row['id']]
    assert task['history'][0]['automatic']
    detail=api.get('/communications?client_id=c1').json()['items'][0]
    assert detail['analysis']['result']['categories']==['Atención']
    general=api.get('/communications').json()['items'][0]
    assert general['linked_tasks']==detail['linked_tasks']==[dict(id=task['id'],title=task['title'])]
    assert general['can_reply'] is False
    app.dependency_overrides[current_access_profile]=lambda:ADMIN
    assert 'linked_tasks' not in api.get('/communications').json()['items'][0]


def test_general_message_even_with_single_policy(line):
    api,_,_=line
    receive(api,{**message(),'text':{'body':'Gracias por la felicitación de cumpleaños'}})
    row=api.get('/communications?client_id=c1').json()['items'][0]
    assert row['policy']==row['branch']==''
    assert not api.get('/communications?policy=001').json()['items']


def test_mixed_requires_unambiguous_explicit_direct_policy(line,monkeypatch):
    api,factory,_=line
    monkeypatch.setattr(wa,'eligible',lambda *a:{'431559':dict(client_id='c1',policy='431559',branch='GMM')})
    for text in ['Hola','Pago 431559','Póliza 999999','Póliza 431559 y 999999',
                 'VIDA 431559','Póliza 431559-01','Póliza 1431559']:
        receive(api,{**message(),'id':str(uuid4()),'text':{'body':text}})
    with factory() as db:
        assert not db.query(ContactEvent).count()
    receive(api,{**message(),'text':{'body':'Mi póliza GMM 431559, por favor'}})
    with factory() as db:
        event=db.query(ContactEvent).one()
        assert (event.client_id,event.policy_number,event.branch)==('c1','431559','GMM')
        db.get(Client,'c2').phone=NUMBER
        db.commit()
        assert not wa.resolve(db,ADMIN,NUMBER,'Póliza 431559')
