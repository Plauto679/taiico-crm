from datetime import datetime, timedelta, timezone
from io import BytesIO
from types import SimpleNamespace
import json

import pytest
from reportlab.pdfgen import canvas
from database import ContactCase, Client, Policy, ContactEvent
from services import policy_self_service as service, contact_whatsapp as wa, ai_observation as obs, ai_analysis as ai
from services.authorization import current_access_profile
from test_contact_whatsapp import line, pilot, receive, message, NUMBER
from test_contact_cases import P


def fake_pdf(title):
    out=BytesIO()
    page=canvas.Canvas(out)
    page.drawString(20,520,title)
    page.save()
    return out.getvalue()


@pytest.fixture
def request_case(line,monkeypatch):
    api,factory,app=line
    for module in (service,obs,service.cases):
        monkeypatch.setattr(module,'SessionLocal',factory)
    for module in (obs,wa):
        monkeypatch.setattr(module,'get_access_profile',lambda _:P)
    monkeypatch.setenv('WHATSAPP_POLICY_SELF_SERVICE','true')
    monkeypatch.setenv('OPENAI_API_KEY','fake')
    app.dependency_overrides[current_access_profile]=lambda:P
    for router in (obs.router,service.cases.router,service.router):
        app.include_router(router)
    before=datetime.now(timezone.utc).replace(tzinfo=None)-timedelta(seconds=5)
    monkeypatch.setattr(obs,'now',lambda:before)
    def infer(*args):
        response=dict(categories=['Atención'],summary='Copia',review=False,
                      suggestions=[dict(intent='enviar_poliza',operation='crear',waiting_for='TAIICO',evidence=[1],deadline_text=None)])
        return json.dumps(response),dict(model='test',usd=.001,ms=1,input_tokens=1,output_tokens=1)
    monkeypatch.setattr(ai,'infer',infer)
    assert api.patch('/ai/settings',json=dict(revision=0,authorize_text=True,policy=dict(mode='acciones',
        assign_whatsapp=True,automatic_intents=['enviar_poliza']))).is_success
    today=datetime.now(service.MX).date()
    rfc='PERE900101AB1'
    with factory() as db:
        client=db.get(Client,'c1')
        client.rfc=rfc
        policy=db.get(Policy,'001')
        policy.effective_start_date=today-timedelta(days=30)
        policy.effective_end_date=today+timedelta(days=30)
        policy.document_link='https://drive.google.com/drive/folders/abcdefghijklmnopqrstuv'
        db.commit()
        src=dict(policy_number='001',client_name=client.full_name,rfc=rfc,policy_status_source='VIGENTE',
                 effective_start_date=policy.effective_start_date,renewal_deadline=policy.effective_end_date)
    monkeypatch.setattr(service.scope,'portfolio_index',lambda:{'001':('GMM','73640',rfc)})
    monkeypatch.setitem(service.scope.PARSERS,'GMM',lambda path:([SimpleNamespace(normalized_payload=src)],[]))
    monkeypatch.setattr(service.drafts.renewal,'require_renewal_policy_access',lambda *a:None)
    files=[dict(name='Poliza_001.pdf',content=fake_pdf('Poliza 001 Contratante Cliente 1'))]
    monkeypatch.setattr(service.drafts,'documents',lambda _: (files,''))
    calls=[]
    def post(url,**kwargs):
        calls.append(url)
        if url.endswith('/media'):
            assert kwargs['files']['file'][1]==files[0]['content']
            data={'id':'media1'}
        else:
            assert kwargs['json']['to']==NUMBER and kwargs['json']['document']['id']=='media1'
            data={'messages':[{'id':'wamid.123'}]}
        return wa.httpx.Response(200,request=wa.httpx.Request('POST',url),json=data)
    monkeypatch.setattr(wa.httpx,'post',post)
    msg=message()
    msg['text']['body']='¿Me puedes enviar una copia de mi póliza 001?'
    receive(api,msg)
    monkeypatch.setattr(obs,'now',lambda:before+timedelta(seconds=15))
    obs.tick()
    task=api.get('/contact-cases').json()['items'][0]
    return api,factory,task,'/contact-cases/'+task['id']+'/self-service',src,files,calls


@pytest.mark.parametrize('change',['expired','rfc','status','name','duplicate','wrong_pdf','phone','number','missing'])
def test_blocked(request_case,change):
    api,factory,task,url,src,files,calls=request_case
    with factory() as db:
        if change=='expired':db.get(Policy,'001').effective_end_date=datetime.now(service.MX).date()
        if change=='rfc':src['rfc']='TOOX900101AC1'
        if change=='status':src['policy_status_source']='L: LAPSE'
        if change=='name':src['client_name']='Otra persona'
        if change=='duplicate':files.append(dict(name='Caratula.pdf',content=files[0]['content']))
        if change=='wrong_pdf':files[0]['content']=fake_pdf('Poliza 999 Contratante Cliente 1')
        if change=='phone':db.get(Client,'c2').phone=NUMBER
        if change=='number':db.get(Client,'c1').phone='5577777777'
        if change=='missing':files.clear()
        db.commit()
    assert api.get(url+'?revision=1').status_code==409
    service.dispatch(task['id'])
    assert not calls


@pytest.mark.parametrize('mode',['ok','off','changed','failed','revoke','timeout','owner_change'])
def test_dispatch(request_case,monkeypatch,mode):
    api,factory,task,url,src,files,calls=request_case
    tid=task['id']
    if mode=='off':monkeypatch.setenv('WHATSAPP_SEND_ENABLED','false')
    response=api.get(url+'?revision=1')
    assert response.is_success,response.text
    binding=response.json()['binding']
    assert api.get(url+'?revision=1&download='+binding).content==files[0]['content']
    payload=dict(verified=True,revision=1,binding=binding)
    assert api.post(url,json={**payload,'verified':False}).status_code==409
    assert api.post(url,json=payload).is_success==(mode!='off')
    if mode=='changed':files[0]['content']=fake_pdf('Nueva Poliza 001 Contratante Cliente 1')
    if mode=='revoke':assert api.post(url+'/revoke',json={'revision':2}).is_success
    if mode=='timeout':
        def fail(*a):
            calls.append('timeout')
            raise TimeoutError
        monkeypatch.setattr(service,'send_document',fail)
    for _ in range(2):service.dispatch(tid)
    with factory() as db:
        assert db.get(ContactCase,tid).task.status=='pending'
    if mode in ('changed','revoke','off'):
        assert not calls
        return
    if mode=='timeout':
        assert calls==['timeout']
        return
    assert len(calls)==2
    def status(state,recipient=NUMBER):
        receive(api,states=[{'id':'wamid.123','status':state,'recipient_id':recipient}])
    status('sent')
    status('delivered','525511111111')
    if mode=='failed':status('failed')
    with factory() as db:
        case=db.get(ContactCase,tid)
        assert case.task.status=='pending'
        if mode=='owner_change':
            service.cases.record(db,case,service.cases.action('ana','Atención manual'),owner='otra')
            db.commit()
    status('delivered')
    status('read')
    with factory() as db:
        case=db.get(ContactCase,tid)
        assert (case.task.status=='completed')==(mode=='ok')
        assert len(case.task.metadata_json['events'])==2
        assert db.query(ContactEvent).count()==2


def test_next_request_uses_verified_binding(request_case,monkeypatch):
    api,factory,task,url,src,files,calls=request_case
    binding=api.get(url+'?revision=1').json()['binding']
    assert api.post(url,json=dict(verified=True,revision=1,binding=binding)).is_success
    service.dispatch(task['id'])
    receive(api,states=[dict(id='wamid.123',recipient_id=NUMBER,status='delivered')])
    msg=message()
    msg['id']='another'
    msg['timestamp']=str(int(msg['timestamp'])+2)
    msg['text']['body']='Solicito copia de mi póliza 001 por WhatsApp'
    receive(api,msg)
    obs.tick()
    items=api.get('/contact-cases').json()['items']
    assert len(items)==2
    new=next(t for t in items if t['status']=='pending')
    sent=[]
    monkeypatch.setattr(service,'send_document',lambda *a:sent.append(True) or 'wamid.456')
    with factory() as db:
        db.get(ContactEvent,new['events'][0]).occurred_at=datetime.utcnow()
        db.commit()
    service.dispatch(new['id'])
    assert sent==[True]
    receive(api,states=[dict(id='wamid.456',recipient_id=NUMBER,status='delivered')])
    assert all(t['status']=='completed' for t in api.get('/contact-cases').json()['items'])
