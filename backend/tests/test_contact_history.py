from dataclasses import replace
from datetime import date, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database import Base, Client, Policy, AuditLog, ContactEvent
from services import auth, contact_history as history, contact_scope as scope, collection_follow_ups as collection
from services.authorization import current_access_profile

ADMIN = auth.AccessProfile('ana', 'admin', auth.PROMOTORIAS, '', (),
                           {'clientes': 'lectura', 'contacto': 'operacion'})


@pytest.fixture
def pilot(monkeypatch):
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(history, 'SessionLocal', factory)
    index = {'001': ('GMM', '73640', 'RFC1'), '002': ('VIDA', '16190', 'RFC1'),
             '003': ('GMM', '16200', 'RFC2'), '004': ('GMM', '73640', 'DIFFERENT')}
    monkeypatch.setattr(scope, 'portfolio_index', lambda: index)
    with factory() as db:
        for n in (1, 2):
            db.add(Client(id=f'c{n}', full_name=f'Cliente {n}', rfc=f'RFC{n}', email='family@example.com',
                          identity_status='identified' if n==1 else 'prospect', responsible_user_id='u'))
        for number, (branch, _, _) in index.items():
            db.add(Policy(id=number, policy_number=number, insurer_id='metlife', product_id=branch.lower(),
                          client_id='c2' if number=='003' else 'c1', responsible_user_id='u',
                          effective_start_date=date(2025,1,1),effective_end_date=date(2026,1,1),
                          payment_frequency='annual',premium_amount=1))
        db.commit()
    app = FastAPI()
    app.include_router(history.router)
    app.dependency_overrides[current_access_profile] = lambda: ADMIN
    with TestClient(app) as api:
        yield api, factory, app
    engine.dispose()


def contact(**changes):
    return dict(dict(request_id=str(uuid4()),client_id='c1',policy='001',channel='Llamada',
                     direction='Entrante',area='Siniestros',reason='Reembolso',outcome='En revisión',
                     notes='Revisar documentación',next_step='Devolver llamada',
                     occurred_at='2025-05-20T22:30'), **changes)


def test_pilot_is_explicit_and_restricted(pilot):
    api, _, app = pilot
    assert auth._default_module_permissions('admin',auth.PROMOTORIAS)['contacto']=='ninguno'
    assert api.get('/communications/policies').json()['total']==1
    for profile in [replace(ADMIN,role='agente'),replace(ADMIN,aseguradoras=('SURA',)),
                    replace(ADMIN,module_permissions={'contacto':'operacion'})]:
        app.dependency_overrides[current_access_profile] = lambda: profile
        for path in ('/communications', '/communications/policies'):
            assert api.get(path).status_code==403
        assert api.post('/communications/manual',json=contact()).status_code==403


def test_mixed_scope_and_prospect(pilot):
    api, _, _ = pilot
    for number in ['002','003','004','missing']:
        assert api.get('/communications',params={'policy':number}).status_code==404
        assert api.post('/communications/manual', json=contact(policy=number)).status_code==404
    assert api.post('/communications/manual', json=contact(client_id='c2')).status_code==404
    assert api.post('/communications/manual', json=contact(username='other')).status_code==422


def test_replay_filters_and_read_only(pilot):
    api, factory, app = pilot
    payload=contact()
    for _ in range(2):
        assert api.post('/communications/manual',json=payload).status_code==200
    assert api.post('/communications/manual',json={**payload,'notes':'otra'}).status_code==409
    with factory() as db:
        assert db.query(ContactEvent).count()==1
    app.dependency_overrides[current_access_profile] = lambda: replace(
        ADMIN,username='otra',module_permissions={'clientes':'lectura','contacto':'lectura'})
    assert api.post('/communications/manual',json=contact()).status_code==403
    result=api.get('/communications?start=2025-05-20&end=2025-05-20&q=reembolso').json()
    assert not result['can_write']
    assert result['items'][0]['username']=='ana'
    assert result['items'][0]['occurred_at']=='2025-05-21T04:30:00+00:00'
    assert not api.get('/communications?area=Cobranza').json()['items']


def test_projection_without_copy(pilot):
    api, factory, _ = pilot
    with factory() as db:
        for number,branch,email in [('001','GMM',None),('002','VIDA',None),('001','VIDA',None),
                                    ('001','GMM',{'to':'other@example.com'})]:
            db.add(AuditLog(username='admin',module='cobranza',action=collection.ACTION,
                            entity_type='collection_policy',entity_id=collection.entity_key('Metlife',branch,number),
                            http_method='POST',endpoint='test',status_code=200,outcome='exitoso',
                            changes_json={'policy_number':number,'channel':'Correo electrónico',
                                          'outcome':'Nota interna','comment':'Gestión','email':email}))
        db.commit()
    for _ in range(2):
        items=api.get('/communications').json()['items']
        assert len(items)==1 and items[0]['direction']=='Registro'
    with factory() as db:
        assert db.query(ContactEvent).count()==0


def test_renewal_replay_and_recipient(pilot):
    api, factory, _ = pilot
    with factory() as db:
        policy=db.get(Policy,'001')
        payload=SimpleNamespace(subject='Renovación',body='Contenido',attachment_ids=[])
        result=dict(actual_recipients=['family@example.com'],fingerprint='test',accepted_at='2025-03-01T12:00:00+00:00')
        draft=dict(id='d1',target='client',sender='admin@example.com',attachments=[],internal_only=False)
        for _ in range(2):
            history.stage_renewal(db,policy,draft,payload,ADMIN,result)
            db.commit()
        for d in [dict(target='agent'),dict(internal_only=True)]:
            history.stage_renewal(db,policy,{**draft,'id':'d2',**d},payload,ADMIN,result)
        history.stage_renewal(db,policy,{**draft,'id':'d3'},payload,ADMIN,
                              {**result,'actual_recipients':['other@example.com']})
        db.commit()
    items=api.get('/communications').json()['items']
    assert len(items)==1 and items[0]['notes']=='Contenido'


def test_cursor_same_timestamp(pilot):
    api, factory, _ = pilot
    with factory() as db:
        for i in range(45):
            db.add(ContactEvent(id=str(i),client_id='c1',policy_number='001',branch='GMM',username='u',
                                source='Manual',occurred_at=datetime(2025,1,1),fingerprint='x',
                                details=contact()))
        db.commit()
    first=api.get('/communications').json()
    second=api.get('/communications',params={'cursor':first['cursor']}).json()
    assert len(first['items'])==40 and len(second['items'])==5
    assert len({r['id'] for r in first['items']+second['items']})==45


def test_registered_contact_normalization():
    item={'phone':'55 1234 5678','email':'primero@example.com; Segundo@example.com'}
    assert history.registered(item,'WhatsApp','+52 (55) 1234-5678')
    assert not history.registered(item,'WhatsApp','')
    assert history.registered(item,'Correo electrónico','segundo@example.com')
    assert not history.registered(item,'Correo electrónico','otro@example.com')


def test_permissions_cannot_override_role_or_client_scope():
    def permissions(role, clientes):
        return auth._normalize_module_permissions({'contacto':'operacion','clientes':clientes},
                                                  role=role,promotorias=auth.PROMOTORIAS)['contacto']
    assert permissions('agente','lectura')=='ninguno'
    assert permissions('admin','ninguno')=='ninguno'
    assert permissions('admin','lectura')=='operacion'


def test_import_metadata_not_contact_or_actor(pilot):
    api,factory,_=pilot
    with factory() as db:
        db.add(AuditLog(id='excel',username='loader',module='cobranza',action=collection.ACTION,
                        entity_type='collection_policy',entity_id=collection.entity_key('Metlife','GMM','001'),
                        http_method='IMPORT',endpoint='import_collection_follow_ups',status_code=201,outcome='exitoso',
                        occurred_at=datetime(2026,12,11,20,5),
                        changes_json={'policy_number':'001','channel':'Otro','outcome':'Pendiente',
                            'comment':'Revisar','provenance':{'type':'collection_excel_import',
                            'filename':'private/Seguimiento.xlsx','sheet':'Datos','row':7,'batch_id':'sensitive'}}))
        db.commit()
    url='/communications?client_id=c1'
    view=api.get(url+'&source=Importación&start=2026-12-11&end=2026-12-11').json()
    assert view['total']==view['imports']==1
    row=view['items'][0]
    assert row['username'] is None and row['occurred_at'] is None
    assert row['source']=='Importación' and row['channel']=='Sin identificar'
    assert row['provenance']==dict(filename='Seguimiento.xlsx',sheet='Datos',row=7,
             imported_by='loader',imported_at='2026-12-11T20:05:00+00:00')
    assert api.get(url+'&username=loader').json()['total']==0
    assert api.get(url+'&q=Seguimiento.xlsx').json()['total']==1
    assert [p['policy'] for p in view['client']['policies']]==['001']
    assert api.get('/communications?client_id=c2').status_code==404
    assert api.get('/communications?start=2026-12-12&end=2026-12-11').status_code==422
    with factory() as db:
        assert db.get(AuditLog,'excel').username=='loader'
        assert db.query(ContactEvent).count()==0


def test_analysis_is_scoped_to_visible_evidence_and_ia_permission(pilot):
    from database import AIRun, AIConfig
    api,factory,app=pilot
    contact_id=api.post('/communications/manual',json=contact()).json()['id']
    with factory() as db:
        db.add(AIConfig(revision=1,username='pilot',created_at=datetime.now(),settings={}))
        for key,ids in [('allowed',[contact_id]),('mixed',[contact_id,'inaccessible'])]:
            db.add(AIRun(id=key,revision=1,created_at=datetime.now(),thread='a',source_ids=ids,
                         historical=False,state='listo',version='test',result={'summary':key},usage=[],reserved=0))
        db.commit()
    url='/communications?client_id=c1'
    assert 'analysis' not in api.get(url).json()['items'][0]
    app.dependency_overrides[current_access_profile]=lambda: replace(
        ADMIN,module_permissions={**ADMIN.module_permissions,'accesos':'operacion'})
    assert api.get(url).json()['items'][0]['analysis']['id']=='allowed'
    assert 'analysis' not in api.get('/communications').json()['items'][0]


def test_general_birthday_contact_is_client_only(pilot):
    api,_,_=pilot
    data=contact(policy='',reason='Felicitación de cumpleaños',area='Atención',direction='Saliente')
    assert api.post('/communications/manual',json=data).is_success
    row=api.get('/communications?client_id=c1').json()['items'][0]
    assert row['policy']==row['branch']==''
    assert not api.get('/communications?policy=001').json()['items']
    assert api.post('/communications/manual',json=contact(client_id='c2',policy='')).status_code==404
    assert api.post('/communications/manual',json=contact(policy='',follow_intent='enviar_poliza')).status_code==422


def test_waiting_across_channels_before_filters(pilot):
    api, _, _ = pilot
    url='/communications?awaiting_reply=true'
    for minute in ('30','31'):
        assert api.post('/communications/manual',json=contact(occurred_at='2025-05-20T22:'+minute)).is_success
    data=api.get(url).json()
    assert data['total']==1 and data['items'][0]['waiting_reason']=='Sin respuesta registrada'
    assert api.post('/communications/manual',json=contact(direction='Saliente',channel='WhatsApp',
                    policy='',occurred_at='2025-05-20T22:32')).is_success
    assert api.get(url+'&direction=Entrante&channel=Llamada&policy=001').json()['total']==0
    assert api.get('/communications').json()['items'][0]['direction']=='Saliente'


def test_waiting_notes_failures_and_tasks():
    def row(key,day,direction,**extra):
        return dict(id=key,client_id='c',direction=direction,occurred_at=day,recorded_at='2026-01-05T00:00:00+00:00',**extra)
    rows=[row('in','2026-01-02T10:00:00+00:00','Entrante'),
          row('failed','2026-01-03T11:00:00+00:00','Saliente',outcome='Fallido'),
          row('note',None,'Registro'),row('summary','2026-01-04T11:00:00+00:00','Registro')]
    assert min(rows,key=history.sort_key)['id']=='note'
    assert history.waiting_clients(rows,{})[0]['id']=='in'
    assert not history.waiting_clients(rows,{'in':{'completed'}})
    assert history.waiting_clients(rows,{'summary':{'pending'}})[0]['id']=='summary'
