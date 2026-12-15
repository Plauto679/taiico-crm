from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database import AIConfig, AIRun
from services import ai_analysis as ai, ai_observation as obs
from services.auth import AccessProfile, PROMOTORIAS
from services.authorization import current_access_profile

OWNER = AccessProfile('pilot','admin',PROMOTORIAS,'',(),
                      {'clientes':'lectura','accesos':'operacion','contacto':'operacion'})


def result(review=False, action='crear', evidence=None):
    return json.dumps(dict(categories=['Atención'],summary='Solicita la póliza',review=review,
                      suggestions=[dict(intent='enviar_poliza',operation=action,waiting_for='TAIICO',
                                        deadline_text=None,evidence=evidence or [1])]))


def messages():
    return [dict(id=str(i),text=s,time=i,speaker='a',direction='Entrante')
            for i,s in enumerate(['Hola','Buenos días','Oye','Me puedes mandar','Mi póliza por favor'])]


def test_group_preserves_originals_and_boundaries():
    rows=messages()
    policy=ai.Policy()
    assert ai.group(rows,policy)==[rows]
    assert ai.fingerprint(rows)!=ai.fingerprint(rows[:-1])
    rows[3]['speaker']='b'
    assert list(map(len,ai.group(rows,policy)))==[3,1,1]
    rows=messages()
    rows[-1]['time']=20
    assert list(map(len,ai.group(rows,policy)))==[4,1]
    assert len(ai.group([dict(rows[0],time=i) for i in range(11)],policy))==2


def test_validation_and_minimization():
    rows=messages()
    rows[0]['text']='correo: prueba@example.com 5512345678 https://test.invalid'
    policy=ai.Policy()
    prompt=ai.prepare(rows,'anterior',policy)
    assert 'anterior' in prompt and 'example.com' not in prompt and '5512345678' not in prompt
    with pytest.raises(ValueError):
        ai.validate(result(evidence=[6]),rows,policy)
    with pytest.raises(ValueError):
        ai.validate(json.dumps({**json.loads(result()),'send':True}),rows,policy)
    assert not ai.validate(result(action='posible_cierre'),rows,policy).suggestions
    assert not ai.validate(result(),rows,ai.Policy(extract=False)).suggestions
    with pytest.raises(ValueError):
        ai.prepare([dict(rows[0],text='a'*3000)],'',ai.Policy(context_tokens=500))


@pytest.fixture
def pilot(monkeypatch):
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    for table in [AIConfig,AIRun]:
        table.__table__.create(engine)
    db=sessionmaker(bind=engine)
    monkeypatch.setattr(obs,'SessionLocal',db)
    current=[datetime(2026,12,14,12)]
    monkeypatch.setattr(obs,'now',lambda:current[0])
    monkeypatch.setattr(obs,'get_access_profile',lambda _:OWNER)
    monkeypatch.setenv('OPENAI_API_KEY','synthetic')
    rows={m['id']:dict(id=m['id'],notes=m['text'],name='Cliente',client_id='c',policy='p1',
          channel='WhatsApp',username='op',thread_id='chat',direction='Entrante',
          occurred_at=(current[0]+timedelta(seconds=m['time'])).replace(tzinfo=timezone.utc).isoformat())
          for m in messages()}
    calls=[]
    monkeypatch.setattr(obs,'sources',lambda *_:rows)
    def infer(client,model,text):
        calls.append((model,text))
        return result(review=model=='gpt-6-luna'),dict(model=model,ms=100,usd=.001,input_tokens=120,output_tokens=10)
    monkeypatch.setattr(ai,'infer',infer)
    app=FastAPI()
    app.include_router(obs.router)
    app.dependency_overrides[current_access_profile]=lambda:OWNER
    with TestClient(app) as client:
        yield client,db,current,rows,calls,app
    engine.dispose()


def settings(**values):
    return dict(revision=0,authorize_text=True,policy={'mode':'observacion',**values})


def test_no_access_or_consent(pilot):
    client,db,clock,rows,calls,app=pilot
    assert client.get('/ai/overview').json()['policy']['mode']=='pausa'
    assert client.patch('/ai/settings',json={**settings(),'authorize_text':False}).status_code==422
    assert client.patch('/ai/settings',json=settings(mode='automatico')).status_code==422
    assert client.patch('/ai/settings',json=settings(monthly_usd=0)).status_code==422
    obs.tick()
    assert not calls
    for p in [replace(OWNER,role='agente'),replace(OWNER,module_permissions={'contacto':'operacion','clientes':'lectura'})]:
        app.dependency_overrides[current_access_profile]=lambda:p
        assert client.get('/ai/overview').status_code==403
        assert client.patch('/ai/settings',json=settings()).status_code==403


def test_simulation_idempotency_escalation_review_and_scope(pilot):
    client,db,clock,rows,calls,app=pilot
    assert client.patch('/ai/settings',json=settings(model='gpt-6-luna',escalation=True)).status_code==200
    assert client.patch('/ai/settings',json=settings()).status_code==409
    obs.tick()
    assert not calls
    clock[0]+=timedelta(seconds=6)
    obs.tick()
    obs.tick()
    assert len(calls)==2
    state=client.get('/ai/overview').json()
    s=state['stats']
    assert (s['messages'],s['batches'],s['escalated'],s['live'])==(5,1,1,.002)
    run=state['recent'][0]
    assert len(run['result']['suggestions'])==1
    url='/ai/runs/'+run['id']+'/review'
    feedback={'decision':'incorrecto','correction':'Ejemplo de corrección'}
    assert client.post(url,json=feedback).status_code==200
    assert client.post(url,json=feedback).status_code==409
    rows.clear()
    assert not client.get('/ai/overview').json()['recent']
    assert client.post(url,json=feedback).status_code==404


def test_budget_and_history_explicit(pilot):
    client,db,clock,rows,calls,app=pilot
    clock[0]+=timedelta(days=1)
    assert client.patch('/ai/settings',json=settings()).is_success
    obs.tick()
    assert not calls
    assert client.patch('/ai/settings',json={**settings(historical_usd=.00001),'authorize_history':True,'revision':1}).is_success
    obs.tick()
    assert not calls
    assert client.patch('/ai/settings',json={**settings(historical_usd=1),'authorize_history':True,'revision':2}).is_success
    obs.tick()
    assert len(calls)==1 and calls[0][0]=='gpt-6-luna'
    stats=client.get('/ai/overview').json()['stats']
    assert stats['historical']==.001 and stats['live']==0


def test_provider_failure_no_replay(pilot,monkeypatch):
    client,db,clock,rows,calls,app=pilot
    assert client.patch('/ai/settings',json=settings()).is_success
    clock[0]+=timedelta(seconds=12)
    def broken(*args):
        calls.append(1)
        raise ValueError
    monkeypatch.setattr(ai,'infer',broken)
    obs.tick()
    obs.tick()
    state=client.get('/ai/overview').json()
    assert state['stats']['reserved']>0 and state['stats']['errors']==1
    assert len(calls)==1


def test_separate_threads_and_pause(pilot):
    client,db,clock,rows,calls,app=pilot
    rows['4']['client_id']='other'
    client.patch('/ai/settings',json=settings())
    clock[0]+=timedelta(seconds=12)
    obs.tick()
    client.patch('/ai/settings',json={'policy':{'mode':'pausa'},'revision':1})
    obs.tick()
    assert len(calls)==1
    assert 'Mi póliza' not in calls[0][1]


def test_followup_reuses_summary_without_second_creation(pilot):
    client,db,clock,rows,calls,app=pilot
    client.patch('/ai/settings',json=settings(model='gpt-5.4-mini'))
    clock[0]+=timedelta(seconds=8)
    obs.tick()
    rows['new']={**rows['4'],'id':'new','notes':'¿Me la mandan hoy?',
                 'occurred_at':clock[0].replace(tzinfo=timezone.utc).isoformat()}
    clock[0]+=timedelta(seconds=6)
    obs.tick()
    assert len(calls)==2 and 'enviar_poliza' in calls[1][1]
    run=client.get('/ai/overview').json()['recent'][0]
    assert run['result']['suggestions'][0]['operation']=='actualizar'


def test_structured_output_rejects_invalid_model_and_unsupported_modes(pilot):
    client,*_=pilot
    for body in [settings(model='otro'),settings(silence_seconds=0),
                 settings(extract=False,summarize=False,classify=False),settings(monthly_usd=101)]:
        assert client.patch('/ai/settings',json=body).status_code==422


def test_import_is_only_eligible_as_history_never_a_new_contact():
    moment=datetime(2026,12,14)
    cfg=type('Config',(),dict(live_since=moment,history_before=None))()
    records={'x':dict(id='x',client_id='id',policy='001',channel='Sin identificar',
                      username=None,direction='Registro',occurred_at=None,
                      recorded_at='2026-12-14T01:00:00+00:00',provenance={'row':7},notes='Revisar')}
    assert obs.batches(records,set(),cfg,ai.Policy(),moment+timedelta(days=1))==[]
    cfg.history_before=moment
    group=obs.batches(records,set(),cfg,ai.Policy(),moment+timedelta(days=1))[0]
    assert group[0] and 'importada' in group[2][0]['text']
