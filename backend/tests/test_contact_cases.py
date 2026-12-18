from dataclasses import replace
from datetime import datetime,timedelta,timezone
import io
from types import SimpleNamespace
import pytest
from openpyxl import Workbook,load_workbook
from database import (ContactCase, ContactEvent, Task, AIRun, AIConfig, CommercialOpportunity,
                      CommercialOpportunityQuote, Policy, Payment, Renewal, AuditLog)
from services import contact_cases as cases, gestion_comercial as commercial, cotizaciones as quotes
from services.authorization import current_access_profile
from services.contact_history import stage_renewal
from test_contact_history import pilot, ADMIN, contact

P=replace(ADMIN,module_permissions={k:'operacion' for k in
          ['clientes','contacto','pendientes','cobranza','renovaciones','cotizaciones','gestion_comercial','accesos']})


@pytest.fixture
def flow(pilot,monkeypatch):
    api,factory,app=pilot
    for service in (cases,quotes,commercial):
        monkeypatch.setattr(service,'SessionLocal',factory)
    monkeypatch.setattr(cases,'list_access_profiles',lambda:[P])
    app.include_router(cases.router)
    app.dependency_overrides[current_access_profile]=lambda:P
    return api,factory,app


def new(api,intent='responder',**changes):
    event=api.post('/communications/manual',json=contact()).json()['id']
    return dict(event_id=event,client_id='c1',policy='001',intent=intent,**changes)


def test_same_task_traced_in_multiple_channels(flow):
    api,factory,app=flow
    data=new(api,'verificar_pago',waiting=True)
    ids=[api.post('/contact-cases',json=payload).json()['id'] for payload in [data,data,new(api,'verificar_pago')]]
    assert len(set(ids))==1
    task=api.get('/contact-cases?module=cobranza').json()['items'][0]
    assert task['owner']=='ana' and len(task['events'])==2 and task['status']=='waiting'
    path='/contact-cases/'+task['id']
    change={'revision':task['revision'],'status':'completed','note':'Se verificó la solicitud'}
    assert api.patch(path,json=change).is_success
    assert api.patch(path,json=change).status_code==409
    assert api.post('/contact-cases',json=data).json()['id']==ids[0]
    change.update(status='pending',revision=task['revision']+1)
    assert api.patch(path,json=change).is_success
    with factory() as db:
        assert db.query(Task).count()==1 and db.query(Payment).count()==0
        assert db.query(AuditLog).count()==0


def test_permissions_and_mixed_policy(flow):
    api,factory,app=flow
    payload=new(api)
    assert api.post('/contact-cases',json={**payload,'policy':'002'}).status_code==404
    assert api.post('/contact-cases',json={**payload,'client_id':'c2'}).status_code==404
    for role in [replace(P,role='agente'),ADMIN]:
        app.dependency_overrides[current_access_profile]=lambda:role
        assert api.get('/contact-cases').status_code==403
        assert api.post('/contact-cases',json=payload).status_code==403
    app.dependency_overrides[current_access_profile]=lambda:replace(P,module_permissions={**P.module_permissions,'cobranza':'lectura'})
    assert api.post('/communications/manual',json=contact(follow_intent='verificar_pago')).status_code==403
    with factory() as db:
        assert db.query(ContactEvent).count()==1 and db.query(Task).count()==0


def test_manual_atomic_replay_and_renewal_evidence(flow):
    api,factory,app=flow
    payload=contact(follow_intent='renovar',follow_due='2026-12-20')
    for _ in range(2):
        assert api.post('/communications/manual',json=payload).is_success
    task=api.get('/contact-cases?module=renovaciones').json()['items'][0]
    assert task['due']=='2026-12-20'
    with factory() as db:
        db.add(AIConfig(revision=1,username='ana',created_at=datetime.utcnow(),settings={'mode':'acciones','close_renewal':True}))
        db.commit()
        p=db.get(Policy,'001')
        for i,deadline in enumerate(['2030-01-01',task['reference']]):
            draft=dict(target='client',id=str(i),end_date=deadline,internal_only=False,sender='admin@example.com',
                       attachments=[{'id':'a','name':'renewal.pdf'}])
            result=dict(accepted_at=(datetime.now(timezone.utc)+timedelta(seconds=1)).isoformat(),
                        actual_recipients=['family@example.com'],fingerprint='test')
            stage_renewal(db,p,draft,SimpleNamespace(subject='Envío',body='Texto',attachment_ids=['a']),P,result)
            db.commit()
            assert db.get(Task,task['id']).status==('completed' if i else 'pending')
        assert db.query(Renewal).count()==0 and db.query(Task).count()==1


def test_quote_reconciles_drive_failure_and_creates_exactly_one_opportunity(flow,monkeypatch):
    api,factory,app=flow
    task=api.post('/contact-cases',json=new(api,'cotizar')).json()['id']
    workbook=Workbook()
    workbook.active.append(list(quotes.HEADERS))
    stored=io.BytesIO()
    workbook.save(stored)
    monkeypatch.setattr(quotes,'_load_workbook',lambda:load_workbook(io.BytesIO(stored.getvalue())))
    calls=[]
    def upload(data):
        stored.seek(0);stored.truncate();stored.write(data)
        calls.append(1)
        if len(calls)==1:
            raise TimeoutError()
    monkeypatch.setattr(quotes,'_upload_workbook',upload)
    monkeypatch.setattr(quotes,'assigned_agent',lambda *a:dict(key='73640',rfc='AAA123',name='Directo',promotoria='TAIICO'))
    payload=dict(revision=1,ramo='Vida',producto='Metalife',agent_rfc='AAA123',agent_promotoria='TAIICO')
    url='/contact-cases/'+task+'/quote'
    assert api.post(url,json=payload).status_code==502
    response=api.post(url,json=payload)
    assert response.is_success,response.text
    assert api.post(url,json=payload).status_code==409
    assert len(calls)==1
    row=api.get('/contact-cases?module=gestion_comercial').json()['items'][0]
    assert row['quote_id']==response.json()['id'] and 'Metalife' in row['context']
    with factory() as db:
        assert db.query(CommercialOpportunity).count()==db.query(CommercialOpportunityQuote).count()==1
        assert db.query(ContactCase).count()==1


def test_opt_in_ignores_history_and_closed_suggestions(flow):
    api,factory,app=flow
    event=new(api)['event_id']
    with factory() as db:
        cfg=AIConfig(revision=1,username='ana',created_at=datetime.utcnow()-timedelta(hours=1),
                     settings={'mode':'observacion','automatic_intents':['responder']})
        suggestion=dict(intent='responder',operation='crear',evidence=[1],deadline_text='mañana',waiting_for='TAIICO')
        run=AIRun(id='run',revision=1,created_at=datetime.utcnow(),thread='thread',source_ids=[event],
                  historical=False,state='listo',version='test',result={'suggestions':[suggestion]},usage=[],reserved=0)
        db.add_all([cfg,run]);db.commit()
        cases.apply_run(db,run,P)
        assert db.query(Task).count()==0
        cfg.settings={**cfg.settings,'mode':'acciones'}
        run.historical=True;db.commit()
        cases.apply_run(db,run,P)
        assert db.query(Task).count()==0
        run.historical=False;db.commit()
        cases.apply_run(db,run,P);db.commit()
        cases.apply_run(db,run,P);db.commit()
        assert db.query(Task).one().due_date.date().isoformat()=='2025-05-21'


def test_worker_applies_only_new_selected_intents_and_can_pause(flow,monkeypatch):
    from services import ai_analysis as ai, ai_observation as obs
    import json
    api,factory,app=flow
    monkeypatch.setattr(obs,'SessionLocal',factory)
    monkeypatch.setattr(obs,'get_access_profile',lambda username:P)
    monkeypatch.setenv('OPENAI_API_KEY','test-only')
    clock=[datetime.utcnow()-timedelta(seconds=30)]
    monkeypatch.setattr(obs,'now',lambda:clock[0])
    def fake_model(*args):
        result=dict(summary='Solicita factura y llamada',categories=['Atención'],review=False,
                    suggestions=[dict(intent=k,operation='crear',evidence=[1],waiting_for='TAIICO',deadline_text=None)
                                 for k in ['enviar_factura','devolver_llamada']])
        return json.dumps(result),dict(model='test',ms=10,usd=0.0001,input_tokens=10,output_tokens=10)
    monkeypatch.setattr(ai,'infer',fake_model)
    app.include_router(obs.router)
    settings={'authorize_text':True,'revision':0,'policy':{'mode':'acciones','automatic_intents':['enviar_factura']}}
    assert api.patch('/ai/settings',json=settings).is_success
    assert api.post('/communications/manual',json=contact(occurred_at=datetime.now(timezone.utc).isoformat())).is_success
    clock[0]=datetime.utcnow()+timedelta(seconds=10)
    obs.tick()
    obs.tick()
    tasks=api.get('/contact-cases').json()['items']
    assert len(tasks)==1 and tasks[0]['intent']=='enviar_factura' and tasks[0]['history'][0]['automatic']
    assert api.patch('/ai/settings',json={'policy':{'mode':'pausa'},'revision':1}).is_success
    assert api.post('/communications/manual',json=contact(occurred_at=datetime.now(timezone.utc).isoformat())).is_success
    obs.tick()
    with factory() as db:
        assert db.query(AIRun).count()==db.query(ContactCase).count()==1


def test_multiple_requests_and_manual_assignment_protected(flow):
    api,factory,app=flow
    payload=new(api,'cotizar')
    first=api.post('/contact-cases',json={**payload,'reference':'Familia'}).json()['id']
    second=api.post('/contact-cases',json={**payload,'reference':'Empresa'}).json()['id']
    assert first!=second
    assert api.patch('/contact-cases/'+first,json=dict(status='pending',revision=1,note='Entrega',owner='fuera')).status_code==403
    assert len(api.get('/contact-cases?module=cotizaciones').json()['items'])==2
    assert api.get('/contact-cases?module=cobranza').json()['items']==[]
    assert api.get('/communications',params={'event_id':payload['event_id']}).json()['total']==1


@pytest.mark.parametrize('variant',['ok','waiting','missing','promise','review','race','wrong_owner','off','replay','unverified'])
def test_close_verified_mail(flow,monkeypatch,tmp_path,variant):
    from services import ai_analysis as ai, ai_observation as obs, contact_gmail as gmail
    from test_contact_gmail import email,owner
    from collections import Counter
    from cryptography.fernet import Fernet
    import json
    api,factory,app=flow
    profile=replace(owner,module_permissions={**P.module_permissions,'configuracion_mail':'operacion'})
    monkeypatch.setattr(obs,'SessionLocal',factory)
    monkeypatch.setattr(obs,'get_access_profile',lambda _:profile)
    monkeypatch.setenv('OPENAI_API_KEY','test-only')
    monkeypatch.setattr(gmail,'ROOT',tmp_path/'mail')
    monkeypatch.setenv('MAIL_CREDENTIALS_ENCRYPTION_KEY',Fernet.generate_key().decode())
    gmail.save(enabled=True)
    app.dependency_overrides[current_access_profile]=lambda:profile
    app.include_router(obs.router)
    clock=[datetime.utcnow()-timedelta(hours=1)]
    monkeypatch.setattr(obs,'now',lambda:clock[0])
    policy=dict(mode='acciones',automatic_intents=['enviar_factura'],own_gmail=True,closures=True,auto_close=variant!='off')
    assert api.patch('/ai/settings',json=dict(revision=0,authorize_text=True,policy=policy)).is_success
    with factory() as db:
        allowed=cases.eligible(db,profile)
        inbound=email(subject='Factura')
        inbound.clear_content()
        inbound.set_content('¿Me envía la factura de mi póliza?')
        gmail.persist(db,inbound,inbound.as_bytes(),('c1','001','cliente@example.org','cliente@example.org'),
                      allowed,'gmail:10','22',datetime.now(timezone.utc)-timedelta(minutes=5),Counter())
    task_id=api.post('/contact-cases',json=dict(event_id='gmail:10',client_id='c1',policy='001',
        intent='enviar_factura',waiting=variant=='waiting')).json()['id']
    with factory() as db:
        task=db.get(Task,task_id)
        if variant=='wrong_owner':
            task.metadata_json={**task.metadata_json,'owner':'otra'}
        reply=email(gmail.OWNER,'cliente@example.org','Re: Factura')
        reply.replace_header('Message-ID','<test2@example.org>')
        reply.clear_content()
        reply.set_content('Mañana te envío la factura.' if variant=='promise' else 'Adjunto la factura solicitada de tu póliza.')
        if variant!='missing':
            reply.add_attachment(b'%PDF-1.7 test',maintype='application',subtype='pdf',filename='factura.pdf')
        gmail.persist(db,reply,reply.as_bytes(),('c1','001',gmail.OWNER,'cliente@example.org'),allowed,
                      'gmail:11','22',datetime.now(timezone.utc)+timedelta(seconds=5),Counter(),sent=variant!='unverified')
    clock[0]=datetime.utcnow()+timedelta(seconds=20)
    def infer(client,model,text):
        outbound=json.loads(text)['mensajes'][0]['sentido']=='Saliente'
        if outbound:
            assert 'enviar_factura' in text and 'cliente@example.org' not in text
            if variant=='race':
                assert api.patch('/contact-cases/'+task_id,json=dict(revision=1,status='in_progress',note='Revisión pendiente')).is_success
        suggestion=dict(intent='enviar_factura',operation='posible_cierre',waiting_for='TAIICO',deadline_text=None,evidence=[1])
        return json.dumps(dict(summary='Prueba',categories=['Facturación'],review=variant=='review',
                 suggestions=[suggestion] if outbound and variant!='promise' else [])),dict(model=model,ms=1,usd=.001,input_tokens=10,output_tokens=5)
    monkeypatch.setattr(ai,'infer',infer)
    for _ in range(3):
        obs.tick()
    with factory() as db:
        case=db.get(ContactCase,task_id)
        if variant in ('ok','replay'):
            assert case.task.status=='completed' and case.active_key is None
            assert case.task.metadata_json['events']==['gmail:10','gmail:11']
            assert case.task.metadata_json['history'][-1]['automatic']
            assert case.task.completed_at and case.revision==2
        else:
            assert case.task.status!='completed' and case.active_key
    if variant=='replay':
        assert api.patch('/contact-cases/'+task_id,json=dict(revision=2,status='pending',note='Reabrir prueba')).is_success
        obs.tick()
        assert api.get('/contact-cases').json()['items'][0]['status']=='pending'
    assert api.patch('/ai/settings',json=dict(revision=1,policy={**policy,'mode':'pausa'})).is_success


def test_callback_evidence_requires_answered_call_and_matching_owner(flow):
    api,factory,_=flow
    from services import ai_observation as obs
    payload=new(api,'devolver_llamada')
    task_id=api.post('/contact-cases',json=payload).json()['id']
    with factory() as db:
        cfg=AIConfig(revision=1,username='ana',created_at=datetime.utcnow()-timedelta(days=1),
                     settings=dict(mode='acciones',automatic_intents=['devolver_llamada'],closures=True,auto_close=True))
        db.add(cfg)
        db.commit()
        row=obs.sources(db,P)[payload['event_id']]
        call=dict(row,id='manual:out',direction='Saliente',outcome='Atendida',notes='Hablé con el cliente y resolví su consulta',
                  occurred_at=(datetime.now(timezone.utc)+timedelta(seconds=2)).isoformat())
        assert cases.closure_targets(db,P,cfg,call,{row['id']:row})['devolver_llamada'][0]==task_id
        for change in [dict(outcome='Buzón'),dict(direction='Entrante'),dict(username='otro'),dict(policy='003')]:
            assert not cases.closure_targets(db,P,cfg,{**call,**change},{row['id']:row})
