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
