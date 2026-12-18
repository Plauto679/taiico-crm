from dataclasses import replace
from datetime import date
import pytest
from fastapi import HTTPException
from database import SuraDocumentRecord, SuraPolicyClient, SuraRenewalStatus, Client, Policy, Insurer, Product, Prospector, PolicyProspectorAssignment
from services import renewal_mail_drafts as service, sura_emision
from test_renewal_mail_drafts import setup, PROFILE, edited
from test_sura_emision import parse, line


@pytest.fixture
def sura(setup, monkeypatch):
    factory,smtp,client,app=setup
    row=parse(line(start=date(2026,1,1),end=date(2027,1,1)))['policies'][0]
    with factory() as db:
        folder=db.get(Policy,'p').document_link
        row.update(document_folder_url=folder,source={'filename':'test.xlsx','sha256':'test','loaded_at':''})
        db.add(SuraDocumentRecord(id=row['id'],summary=row,evidence={}))
        db.add(SuraPolicyClient(policy_id=row['id'],client_id='c',source_names=row['contractors'],agent_codes=['123']))
        db.add(Insurer(id='sura',name='SURA'))
        db.add(Product(id='sura-product',insurer_id='sura',name='Test',branch='Test'))
        db.add(Policy(id='sura-policy',policy_number=row['policy_key'].replace(' / ','-'),client_id='c',insurer_id='sura',product_id='sura-product',responsible_user_id='u',effective_start_date=date(2026,1,1),effective_end_date=date(2027,1,1),premium_amount=1,payment_frequency='annual'))
        db.add(Prospector(id='prospector',name='Prospectador de prueba',normalized_name='prospectador de prueba',email='prospector@example.com',created_by='test',is_active=True))
        db.flush()
        db.add(PolicyProspectorAssignment(policy_id='sura-policy',prospector_id='prospector',created_by='test',commission_rate=10,effective_from=date(2026,1,1),is_active=True))
        db.commit()
    monkeypatch.setattr(sura_emision,'SessionLocal',factory)
    return factory,smtp,row


def request(row, **changes):
    return service.PrepareMail(**dict(dict(insurer='SURA',type='ALL',policy_number=row['policy_key'],sura_policy_id=row['id'],start_date=row['start_date'],end_date=row['end_date'],target='client'),**changes))


@pytest.mark.parametrize('target,status',[('client','Enviada Manual'),('prospector','Enviado al prospectador')])
def test_shared_composer_sends_sura_and_records_exact_term_once(sura,target,status):
    factory,smtp,row=sura
    draft=service.prepare(request(row,target=target),PROFILE)
    smtp.assert_not_called()
    assert draft['policy_number']==row['policy_key']
    assert all('Comisiones' not in a['name'] for a in draft['attachments'])
    assert draft['to']==(['client@example.com'] if target=='client' else ['prospector@example.com'])
    payload=edited(draft,prospector_id='prospector' if target=='prospector' else None)
    result=service.send(draft['id'],payload,PROFILE)
    service.send(draft['id'],payload,PROFILE)
    assert smtp.call_count==1
    assert result['actual_recipients']==['edited@example.com']
    with factory() as db:
        saved=db.get(SuraRenewalStatus,(row['id'],row['start_date'],row['end_date']))
        assert saved.status==status
        assert db.get(SuraDocumentRecord,row['id']).evidence['manual_delivery']['recipients']==['edited@example.com']


def test_sura_email_edit_checks_client_and_is_independent_of_status(sura):
    factory,_,row=sura
    update=sura_emision.RenewalStatusRequest(email='new@example.com',client_id='c',start_date=row['start_date'],end_date=row['end_date'])
    sura_emision.update_renewal_status(row['id'],update,PROFILE)
    with factory() as db:
        assert db.get(Client,'c').email=='new@example.com'
        assert db.query(SuraRenewalStatus).count()==0
    with pytest.raises(HTTPException) as error:
        sura_emision.update_renewal_status(row['id'],update.model_copy(update={'client_id':'other'}),PROFILE)
    assert error.value.status_code==409


def test_draft_rejects_changed_term_or_client_and_unassigned_insurer(sura):
    factory,smtp,row=sura
    with pytest.raises(HTTPException) as error:
        service.prepare(request(row),replace(PROFILE,aseguradoras=('METLIFE',)))
    assert error.value.status_code==403
    draft=service.prepare(request(row),PROFILE)
    with factory() as db:
        record=db.get(SuraDocumentRecord,row['id'])
        record.summary={**record.summary,'end_date':'2028-01-01'}
        db.commit()
    with pytest.raises(HTTPException) as error:service.send(draft['id'],edited(draft),PROFILE)
    assert error.value.status_code==409
    smtp.assert_not_called()


def test_sura_folder_upload_is_scoped_to_client_and_term(sura, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from services import renewal_expediente as folders
    from services.sura_manual_renewals import policy_for
    from test_renewal_expediente import drive

    factory, smtp, row = sura
    with factory() as db:
        record = db.get(SuraDocumentRecord, row['id'])
        record.summary = {**record.summary, 'document_folder_url': None}
        db.get(Client, 'c').drive_folder_id = 'parent'
        db.commit()
    service = drive()
    service.files().list().execute.return_value = {"files": []}
    service.reset_mock()
    monkeypatch.setattr(folders, 'SessionLocal', factory)
    monkeypatch.setattr(folders, 'build_client_folder_drive_service', lambda: service)
    monkeypatch.setattr(folders, 'list_folder_children', lambda *_: [])
    app = FastAPI()
    app.include_router(folders.router)
    for route in folders.router.routes:
        app.dependency_overrides[route.dependant.dependencies[0].call] = lambda: PROFILE
    http = TestClient(app)
    path = '/renovaciones/expediente'
    data = dict(insurer='SURA', type='ALL', policy_number=row['policy_key'], sura_policy_id=row['id'],
                start_date=row['start_date'], end_date=row['end_date'], client_id='c')
    assert http.post(path, data=data).status_code == 409
    with factory() as db:
        db.get(Client, 'c').rfc = 'GODE900101ABC'
        db.commit()
    for change in [dict(client_id='other'), dict(start_date='2025-01-01')]:
        assert http.post(path, data={**data, **change}).status_code == 409
    service.files.assert_not_called()
    assert http.get(path, params=data).json()['ready']
    response = http.post(path, data=data, files={'files': ('test.pdf', b'test', 'application/pdf')})
    assert response.status_code == 200, response.text
    assert response.json()['files'][0]['ok']
    url = response.json()['expediente_url']
    assert sura_emision.policy_detail(row['id'], 'renovaciones', PROFILE)['document_folder_url'] == url
    assert sura_emision.list_policies('renovaciones', profile=PROFILE)['rows'][0]['document_folder_url'] == url
    with factory() as db:
        assert policy_for(db, row['id'], PROFILE, row['start_date'], row['end_date']).document_link == url
        record = db.get(SuraDocumentRecord, row['id'])
        record.summary = {**record.summary, 'end_date': '2028-01-01'}
        db.commit()
    assert not sura_emision.policy_detail(row['id'], 'renovaciones', PROFILE)['document_folder_url']
    smtp.assert_not_called()


@pytest.mark.parametrize('email', ['agent@example.com', ''])
def test_sura_agent_draft_uses_sura_key_and_records_manual_send(sura, monkeypatch, email):
    factory, smtp, row = sura
    agent = dict(promotoria='SURA', clave_definitiva='002015', nombre='Agente de prueba',
                 correo_personal=email, recibir_comunicaciones=True)
    monkeypatch.setattr('services.agentes.load_agents_directory', lambda: {'agents': [
        {**agent, 'promotoria': 'TAIICO', 'correo_personal': 'other@example.com'}, agent]})
    draft = service.prepare(request(row, target='agent'), PROFILE)
    smtp.assert_not_called()
    assert draft['to'] == ([email] if email else [])
    assert draft['agent_name'] == 'Agente de prueba · 002015'
    assert 'SURA' in draft['body'] and 'Metlife' not in draft['body']
    assert draft['cc'] == ['agentcopy@example.com']
    service.send(draft['id'], edited(draft), PROFILE)
    smtp.assert_called_once()
    with factory() as db:
        saved = db.get(SuraRenewalStatus, (row['id'], row['start_date'], row['end_date']))
        assert saved.status == 'Enviado al agente'
        assert db.get(SuraDocumentRecord, row['id']).evidence['manual_delivery']['target'] == 'agent'


def test_sura_agent_draft_rechecks_contact_and_blocks_ambiguous_assignments(sura, monkeypatch):
    factory, smtp, row = sura
    agent = dict(promotoria='SURA', clave_definitiva='2015', nombre='Agente',
                 correo_personal='agent@example.com', recibir_comunicaciones=True)
    monkeypatch.setattr('services.agentes.load_agents_directory', lambda: {'agents': [agent]})
    draft = service.prepare(request(row, target='agent'), PROFILE)
    agent['correo_personal'] = 'changed@example.com'
    with pytest.raises(HTTPException, match='cambió'):
        service.send(draft['id'], edited(draft), PROFILE)
    agent['recibir_comunicaciones'] = False
    with pytest.raises(HTTPException, match='desactivadas'):
        service.send(draft['id'], edited(draft), PROFILE)
    with factory() as db:
        doc = db.get(SuraDocumentRecord, row['id'])
        doc.summary = {**doc.summary, 'agent_codes': ['002015', '007531']}
        db.commit()
    with pytest.raises(HTTPException, match='única'):
        service.prepare(request(row, target='agent'), PROFILE)
    smtp.assert_not_called()


@pytest.fixture
def blank_sura_agent(monkeypatch):
    from services import agentes
    from test_agentes import workbook_bytes
    from unittest.mock import Mock
    raw = agentes.mutate_agent_workbook(workbook_bytes(), agentes.AgentFields(
        nombres='Prueba', clave_definitiva='002015', promotoria='SURA'))
    store = {'bytes': raw}
    monkeypatch.setattr(agentes, '_download_workbook', lambda _: store['bytes'])
    monkeypatch.setattr(agentes, 'apply_preferences', lambda d: {
        'agents': [{**a, 'recibir_comunicaciones': True} for a in d['agents']]})
    monkeypatch.setattr(agentes, 'sync_identity', Mock())
    monkeypatch.setattr(agentes, 'clear_agent_directory_cache', Mock())
    monkeypatch.setattr(agentes.data_cache, 'invalidate', Mock())
    def upload(_, original, updated):
        assert original == store['bytes']
        store['bytes'] = updated
    upload_mock = Mock(side_effect=upload)
    monkeypatch.setattr(agentes, '_replace_unchanged_directory', upload_mock)
    return store, upload_mock, replace(PROFILE, module_permissions={'renovaciones': 'operacion', 'agentes': 'operacion'})


def test_agent_address_persisted_only_after_delivery_and_reused(sura, blank_sura_agent):
    from services import agentes
    _, smtp, row = sura
    store, upload, profile = blank_sura_agent
    original = agentes.build_agent_directory(store['bytes'])['agents']
    draft = service.prepare(request(row, target='agent'), profile)
    assert draft['save_agent_email'] and not draft['to']
    upload.assert_not_called()
    payload = edited(draft, to=['new@example.com'], cc=['copy@example.com'])
    result = service.send(draft['id'], payload, profile)
    assert result['agent_email_saved']
    assert service.send(draft['id'], payload, profile) == result
    smtp.assert_called_once()
    upload.assert_called_once()
    after = agentes.build_agent_directory(store['bytes'])['agents']
    assert after[0] == original[0]
    assert after[1]['correo_personal'] == 'new@example.com'
    next_draft = service.prepare(request(row, target='agent'), profile)
    assert next_draft['to'] == ['new@example.com']
    assert not next_draft.get('save_agent_email')
    service.send(next_draft['id'], edited(next_draft), profile)
    upload.assert_called_once()


def test_agent_directory_failure_does_not_repeat_delivery(sura, blank_sura_agent):
    _, smtp, row = sura
    _, upload, profile = blank_sura_agent
    upload.side_effect = RuntimeError('Drive unavailable')
    draft = service.prepare(request(row, target='agent'), profile)
    for _ in range(2):
        assert service.send(draft['id'], edited(draft), profile)['agent_email_saved'] is False
    smtp.assert_called_once()
    upload.assert_called_once()


@pytest.mark.parametrize('case', ['multiple', 'no_permission', 'smtp_failure', 'internal'])
def test_agent_address_not_saved_for_ineligible_sends(sura, blank_sura_agent, case, monkeypatch):
    _, smtp, row = sura
    _, upload, profile = blank_sura_agent
    if case == 'no_permission':
        profile = PROFILE
    if case == 'internal':
        monkeypatch.setenv('RENEWAL_EMAIL_INTERNAL_ONLY', 'true')
        monkeypatch.setenv('RENEWAL_EMAIL_INTERNAL_RECIPIENTS', 'internal@example.com')
    draft = service.prepare(request(row, target='agent'), profile)
    if case == 'smtp_failure':
        smtp.side_effect = RuntimeError('smtp')
        with pytest.raises(HTTPException):
            service.send(draft['id'], edited(draft), profile)
    else:
        recipients = ['one@example.com', 'two@example.com'] if case == 'multiple' else draft['to'] or ['one@example.com']
        result = service.send(draft['id'], edited(draft, to=recipients, cc=draft['cc']), profile)
        assert 'agent_email_saved' not in result
    upload.assert_not_called()
