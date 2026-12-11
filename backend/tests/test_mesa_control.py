"""Real HTTP workflow with isolated storage and fake Drive (no external actions)."""
import io
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database import MesaCase
from services import mesa_control as mesa
from services.auth import AccessProfile
from services.authorization import current_access_profile


def profile(role='agente', rfc='AGENTE1', scope=('TAIICO',), permission='operacion', username=None):
    return AccessProfile(username=username or rfc, role=role, rfc=rfc, promotorias=scope,
                         aseguradoras=('METLIFE',), module_permissions={'pendientes': permission})


@pytest.fixture
def app(monkeypatch):
    engine = create_engine('sqlite://', poolclass=StaticPool, connect_args={'check_same_thread': False})
    MesaCase.__table__.create(engine)
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(mesa, 'SessionLocal', factory)
    monkeypatch.setattr(mesa, 'mesa_available', lambda p: True)
    monkeypatch.setattr(mesa.pendientes, 'resolve_agent_scope', lambda p: SimpleNamespace(keys=('key1',)))
    monkeypatch.setattr(mesa.pendientes, '_agent_options_for_profile', lambda p, service=None: [
        {'rfc': 'AGENTE1', 'name': 'Agente Uno', 'promotoria': 'TAIICO'},
        *([] if p.is_agent else [{'rfc': 'AGENTE2', 'name': 'Agente Dos', 'promotoria': 'TAIICO'}])])
    monkeypatch.setenv('PLAUTO_ENABLED', 'false')
    api = FastAPI()
    api.include_router(mesa.router)
    api.dependency_overrides[current_access_profile] = lambda: profile()
    yield api, TestClient(api), factory
    engine.dispose()


def create(client, **overrides):
    body = {'request_id': str(uuid4()), 'agent_rfc': 'AGENTE1', 'promotoria': 'TAIICO',
            'data': {'client_name': 'Cliente de Prueba', 'rfc': 'AAAA901001AB1', 'product': 'Producto de prueba'}}
    body.update(overrides)
    response = client.post('/mesa-control/cases', json=body)
    return response, body


def call(client, item, action, **kwargs):
    return client.post(f"/mesa-control/cases/{item['id']}/transition", json={
        'revision': item['revision'], 'action': action, **kwargs})


def complete(factory, item):
    with factory() as db:
        case = db.get(MesaCase, item['id'])
        case.documents = [{'id': str(uuid4()), 'kind': k, 'drive_id': 'private', 'name': k,
                           'sha256': 'hash', 'at': '2026-11-09T10:00:00Z'} for k in mesa.requirements(case)]
        db.commit()


def test_create_retry_and_scope(app):
    api, client, factory = app
    response, body = create(client)
    assert response.status_code == 200, response.text
    item = response.json()
    assert client.post('/mesa-control/cases', json=body).json()['id'] == item['id']
    with factory() as db:
        assert db.query(MesaCase).count() == 1
    api.dependency_overrides[current_access_profile] = lambda: profile(rfc='AGENTE2')
    assert client.get('/mesa-control/cases').json()['cases'] == []
    for path in ['', '/documents/random']:
        assert client.get(f"/mesa-control/cases/{item['id']}{path}").status_code == 404
    assert client.post(f"/mesa-control/cases/{item['id']}/guide", json={'message': 'Dame los datos'}).status_code == 404
    assert client.post('/mesa-control/cases', json=body).status_code == 409
    api.dependency_overrides[current_access_profile] = lambda: profile(role='admin', scope=('EKILIBRA',))
    assert client.get('/mesa-control/cases').json()['cases'] == []


def test_read_only_and_unknown_roles_fail_closed(app):
    api, client, _ = app
    response, _ = create(client)
    item = response.json()
    api.dependency_overrides[current_access_profile] = lambda: profile(permission='lectura')
    assert client.get('/mesa-control/cases').status_code == 200
    assert call(client, item, 'submit').status_code == 403
    assert create(client)[0].status_code == 403
    api.dependency_overrides[current_access_profile] = lambda: profile(role='auxiliar')
    assert client.get('/mesa-control/cases').status_code == 403


def test_required_human_review_and_revision_conflicts(app):
    api, client, factory = app
    item = create(client)[0].json()
    assert call(client, item, 'submit').status_code == 422
    assert call(client, item, 'validate', comment='sí').status_code == 403
    complete(factory, item)
    item = call(client, item, 'submit').json()
    assert item['status'] == 'submitted'
    assert all('drive_id' not in d for d in item['documents'])
    assert call(client, item, 'claim').status_code == 403
    api.dependency_overrides[current_access_profile] = lambda: profile(role='admin', username='reviewer')
    assert call(client, item, 'validate', comment='Revisado').status_code == 409
    item = call(client, item, 'claim').json()
    assert item['status'] == 'reviewing'
    api.dependency_overrides[current_access_profile] = lambda: profile(role='admin', username='other')
    assert call(client, item, 'validate', comment='Revisado').status_code == 409
    api.dependency_overrides[current_access_profile] = lambda: profile(role='admin', username='reviewer')
    assert call(client, item, 'correct', comment='Incompleto').status_code == 422
    item = call(client, item, 'correct', reason='firma', target='Solicitud', comment='Falta firma del contratante').json()
    assert item['status'] == 'correction'
    assert item['history'][-1]['target'] == 'Solicitud'
    item = call(client, item, 'submit').json()
    item = call(client, item, 'claim').json()
    previous = item
    item = call(client, item, 'validate', comment='Firma y contenido revisados').json()
    assert item['status'] == 'validated'
    assert next(e for e in reversed(item['history']) if e['action'] == 'validate')['reviewed_revision'] == previous['revision']
    assert item['pending_registration']['status'] == 'failed'  # Fixture has no Drive folder.
    api.dependency_overrides[current_access_profile] = lambda: profile()
    assert client.patch(f"/mesa-control/cases/{item['id']}", json={'revision': previous['revision'], 'data': item['data']}).status_code == 409
    updated = {**item['data'], 'product': 'Otro producto'}
    response = client.patch(f"/mesa-control/cases/{item['id']}", json={'revision': item['revision'], 'data': updated})
    assert response.status_code == 200
    assert response.json()['status'] == 'draft'
    assert response.json()['history'][-1]['before']['product'] != updated['product']


def test_conditional_requirements_and_guide(app):
    _, client, _ = app
    item = create(client, data={'client_name': 'Persona Prueba', 'recognition': True})[0].json()
    assert len(item['requirements']) == 7
    assert 'RFC del contratante' in item['missing']
    response = client.post(f"/mesa-control/cases/{item['id']}/guide", json={'message': 'Qué falta'})
    assert response.status_code == 200
    assert response.json()['mode'] == 'checklist'
    assert 'RFC' in response.json()['answer']


class Drive:
    def __init__(self):
        self.files_saved = []
        self.folders = []
    def files(self):
        return self
    def list(self, **kw):
        self.result = {'files': self.folders}
        return self
    def get(self, **kw):
        self.result = {'id': 'folder', 'parents': ['rfc-parent']}
        return self
    def create(self, body, **kw):
        if body.get('mimeType') == 'application/vnd.google-apps.folder':
            self.folders.append({'id': 'folder'})
            self.result = {'id': 'folder'}
        else:
            self.files_saved.append(body)
            self.result = {'id': str(len(self.files_saved))}
        return self
    def execute(self):
        return self.result


def test_upload_versions_reuse_folder_and_reject_wrong_type(app, monkeypatch):
    _, client, _ = app
    drive = Drive()
    monkeypatch.setattr(mesa.pendientes, '_client_folder_for_row', lambda service, row, create: {'id': 'rfc-parent'})
    monkeypatch.setattr(mesa.pendientes, 'build_pending_drive_service', lambda: drive)
    item = create(client)[0].json()
    path = f"/mesa-control/cases/{item['id']}/documents"
    def upload(content, rev):
        return client.post(path, data={'revision': rev, 'kind': mesa.BASE_DOCS[0]},
                           files={'document': ('solicitud.pdf', io.BytesIO(content), 'application/pdf')})
    assert upload(b'<html>not a pdf', item['revision']).status_code == 422
    item = upload(b'%PDF-1.4 test', item['revision']).json()
    assert item['status'] == 'draft'
    first_revision = item['revision']
    duplicate = upload(b'%PDF-1.4 test', first_revision).json()
    assert duplicate['revision'] == first_revision
    assert len(drive.files_saved) == 1
    item = upload(b'%PDF-1.4 corrected', first_revision).json()
    assert len(item['documents']) == 2
    assert len(drive.folders) == 1
    assert upload(b'%PDF-1.4 stale', first_revision).status_code == 409
    assert len(drive.files_saved) == 2


def test_assignment_and_invalid_data(app):
    _, client, _ = app
    assert create(client, agent_rfc='AGENTE2')[0].status_code == 422
    assert create(client, data={'client_name': 'Cliente', 'rfc': 'invalid'})[0].status_code == 422
    assert create(client, data={'client_name': '   '})[0].status_code == 422


def test_plauto_proposal_requires_explicit_save_and_preserves_revision(app, monkeypatch):
    _, client, factory = app
    item = create(client)[0].json()
    proposed = {**item['data'], 'product': 'Producto confirmado por mensaje'}
    class Model:
        def __init__(self, **kwargs): pass
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def post(self, url, **kwargs):
            assert kwargs['json']['store'] is False
            assert kwargs['json']['tools'][0]['name'] == 'propose_case_data'
            return self
        def raise_for_status(self): pass
        def json(self):
            import json
            return {'output': [{'type': 'function_call', 'name': 'propose_case_data', 'arguments': json.dumps(proposed)}]}
    monkeypatch.setattr(mesa, 'httpx', SimpleNamespace(Client=Model, HTTPError=Exception))
    monkeypatch.setenv('PLAUTO_ENABLED', 'true')
    monkeypatch.setenv('PLAUTO_MODEL', 'test-model')
    monkeypatch.setenv('OPENAI_API_KEY', 'test-key-not-real')
    response = client.post(f"/mesa-control/cases/{item['id']}/guide", json={'message': 'Actualiza el producto'})
    assert response.status_code == 200, response.text
    proposal = response.json()['proposal']
    with factory() as db:
        assert db.get(MesaCase, item['id']).data['product'] == item['data']['product']
    assert proposal['revision'] == item['revision']
    saved = client.patch(f"/mesa-control/cases/{item['id']}", json=proposal)
    assert saved.status_code == 200
    assert saved.json()['data'] == proposed
    assert client.patch(f"/mesa-control/cases/{item['id']}", json=proposal).status_code == 409


def test_private_pilot_denies_all_routes_to_other_admins(app, monkeypatch):
    api, client, _ = app
    from services.mesa_access import mesa_available
    monkeypatch.setattr(mesa, 'mesa_available', mesa_available)
    monkeypatch.setenv('MESA_OWNER_USERNAME', 'owner@example.test')
    api.dependency_overrides[current_access_profile] = lambda: profile(role='admin', username='other@example.test')
    assert client.get('/mesa-control/config').status_code == 403
    assert client.get('/mesa-control/cases').status_code == 403
    assert create(client)[0].status_code == 403
    assert client.get('/mesa-control/cases/nonexistent').status_code == 403
    assert client.post('/mesa-control/cases/nonexistent/generate-form', json={'revision': 1}).status_code == 403
    api.dependency_overrides[current_access_profile] = lambda: profile(role='admin', username='OWNER@example.test')
    assert client.get('/mesa-control/config').status_code == 200
    monkeypatch.delenv('MESA_OWNER_USERNAME')
    assert client.get('/mesa-control/config').status_code == 403


def test_folder_parent_uses_existing_rfc_resolver_and_identity_is_immutable(app, monkeypatch):
    _, client, _ = app
    calls = []
    def parent(service, row, create):
        calls.append(row['summary'])
        assert create is True
        return {'id': 'rfc-parent'}
    monkeypatch.setattr(mesa.pendientes, '_client_folder_for_row', parent)
    drive = Drive()
    monkeypatch.setattr(mesa.pendientes, 'build_pending_drive_service', lambda: drive)
    item = create(client)[0].json()
    item = client.post(f"/mesa-control/cases/{item['id']}/documents", data={'revision': item['revision'], 'kind': mesa.BASE_DOCS[0]}, files={'document': ('solicitud.pdf', b'%PDF-1.4 test', 'application/pdf')}).json()
    assert calls == [{'RFC': 'AAAA901001AB1', 'Contratante': 'Cliente de Prueba'}]
    assert drive.files_saved[0]['parents'] == ['folder']
    response = client.patch(f"/mesa-control/cases/{item['id']}", json={'revision': item['revision'], 'data': {**item['data'], 'rfc': 'BBBB900101AB1'}})
    assert response.status_code == 409


def test_extracted_value_must_match_document_and_is_audited(app, monkeypatch):
    _, client, factory = app
    from reportlab.pdfgen.canvas import Canvas
    import hashlib
    stream = io.BytesIO(); canvas = Canvas(stream)
    canvas.drawString(40, 700, 'Correo del contratante: prueba@example.com')
    canvas.save(); content = stream.getvalue()
    item = create(client)[0].json()
    doc_id = str(uuid4())
    doc = {'id': doc_id, 'sha256': hashlib.sha256(content).hexdigest(), 'name': 'contacto.pdf', 'kind': 'Documentos adicionales'}
    monkeypatch.setattr(mesa, 'read_case_document', lambda item, key: (doc, content))
    path = f"/mesa-control/cases/{item['id']}/documents/{doc_id}"
    extracted = client.post(path + '/extract').json()
    assert extracted['candidates'][0]['page'] == 1
    payload = {'revision': item['revision'], 'field': 'email', 'value': 'inventado@example.com', 'page': 1}
    assert client.post(path + '/confirm-extraction', json=payload).status_code == 422
    payload['value'] = 'prueba@example.com'
    confirmed = client.post(path + '/confirm-extraction', json=payload)
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()['data']['email'] == payload['value']
    with factory() as db:
        event = db.get(MesaCase, item['id']).history[-1]
        assert event['action'] == 'extraction_confirmed'
        assert event['evidence']['page'] == 1 and event['sha256'] == doc['sha256']
    assert client.post(path + '/confirm-extraction', json=payload).status_code == 409


def test_scanned_document_access_stays_owner_only(app, monkeypatch):
    api, client, _ = app
    item = create(client)[0].json()
    from services.mesa_access import mesa_available
    monkeypatch.setattr(mesa, 'mesa_available', mesa_available)
    monkeypatch.setenv('MESA_OWNER_USERNAME', 'AGENTE1')
    api.dependency_overrides[current_access_profile] = lambda: profile(role='admin', username='other')
    assert client.post(f"/mesa-control/cases/{item['id']}/documents/fake/extract").status_code == 403
    assert client.post(f"/mesa-control/cases/{item['id']}/guide", json={'message': 'Lee el documento', 'document_id': 'fake'}).status_code == 403


def test_guidance_progress_and_explicit_no_maternal_surname(app):
    _, client, _ = app
    item = create(client, data={'client_name': 'Ana Prueba', 'product': 'MédicaLife Familiar'})[0].json()
    assert item['form_progress']['next_field'] == 'paternal_surname'
    response = client.patch(f"/mesa-control/cases/{item['id']}", json={'revision': item['revision'], 'data': {**item['data'], 'paternal_surname': 'Prueba', 'maternal_surname_not_applicable': True}})
    assert response.status_code == 200
    assert response.json()['form_progress']['next_field'] == 'given_names'


def test_plauto_can_read_later_pages_without_unbounded_context(app, monkeypatch):
    _, client, _ = app
    item = create(client)[0].json()
    monkeypatch.setattr(mesa, 'read_case_document', lambda item, key: ({'id': key, 'name': 'scan.pdf', 'sha256': 'verified'}, b'scan'))
    monkeypatch.setattr(mesa.mesa_documents, 'extract_candidates', lambda content: {'pages': [
        {'page': n, 'text': f'CONTENIDO-PAGINA-{n}', 'partial': False, 'method': 'ocr'} for n in range(1, 9)]})
    monkeypatch.setattr(mesa.plauto, 'enabled', lambda: True)
    monkeypatch.setattr(mesa.plauto, 'configured', lambda: True)
    monkeypatch.setenv('OPENAI_API_KEY', 'test-key')
    monkeypatch.setenv('PLAUTO_MODEL', 'test-model')
    import json
    class Model:
        def __init__(self, **kwargs): pass
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def post(self, url, **kwargs):
            snapshot = json.loads(kwargs['json']['input'][0]['content'])['expediente']['selected_document']
            assert [p['page'] for p in snapshot['pages']] == [6, 7, 8]
            assert snapshot['partial'] is True
            return self
        def raise_for_status(self): pass
        def json(self): return {'output': [{'type': 'message', 'content': [{'type': 'output_text', 'text': 'Revisemos estas páginas.'}]}]}
    monkeypatch.setattr(mesa, 'httpx', SimpleNamespace(Client=Model, HTTPError=Exception))
    endpoint = f"/mesa-control/cases/{item['id']}/guide"
    result = client.post(endpoint, json={'message': 'Ayúdame con estas páginas', 'document_id': 'doc', 'page_start': 6})
    assert result.status_code == 200, result.text
    assert client.post(endpoint, json={'message': 'Ayúdame', 'document_id': 'doc', 'page_start': 30}).status_code == 422


def test_reimbursement_requires_conditions_and_explicit_admin_checks(app):
    from test_mesa_claims import claim_data
    from services import mesa_claims
    api, client, factory = app
    item = create(client, data=claim_data(claim_stage='complement', bank_changed=False, claim_number='SIN123'))[0].json()
    assert item['form_progress']['form_id'] == 'reclamacion_gmm'
    assert 'Cotización' not in item['requirements']
    assert call(client, item, 'submit').status_code == 422
    complete(factory, item)
    item = call(client, item, 'submit').json()
    api.dependency_overrides[current_access_profile] = lambda: profile(role='admin', username='reviewer')
    item = call(client, item, 'claim').json()
    assert call(client, item, 'validate', comment='Revisado').status_code == 422
    item = call(client, item, 'validate', comment='Cada factura y documento revisado', review_checks=list(mesa_claims.REVIEW_CHECKS)).json()
    assert item['status'] == 'validated'
    assert next(e for e in reversed(item['history']) if e['action'] == 'validate')['review_checks'] == list(mesa_claims.REVIEW_CHECKS)
    changed = {**item['data'], 'bank_changed': True, 'bank_statement_date': ''}
    response = client.patch(f"/mesa-control/cases/{item['id']}", json={'revision': item['revision'], 'data': changed})
    assert response.status_code == 200
    item = response.json()
    assert item['status'] == 'draft' and 'Estado de cuenta bancario' in item['missing']
    assert call(client, item, 'submit').status_code == 422
    assert client.patch(f"/mesa-control/cases/{item['id']}", json={'revision': item['revision'], 'data': {**item['data'], 'workflow':'emision_gmm'}}).status_code == 409


def test_cfdi_xml_stored_only_in_claim_category_and_dtd_rejected(app, monkeypatch):
    from test_mesa_claims import claim_data
    _, client, _ = app
    drive = Drive()
    monkeypatch.setattr(mesa.pendientes, '_client_folder_for_row', lambda service, row, create: {'id':'rfc-parent'})
    monkeypatch.setattr(mesa.pendientes, 'build_pending_drive_service', lambda: drive)
    item = create(client, data=claim_data())[0].json()
    path = f"/mesa-control/cases/{item['id']}/documents"
    def upload(content, kind='Facturas XML'):
        return client.post(path, data={'revision':item['revision'],'kind':kind},files={'document':('factura.xml',content,'application/xml')})
    assert upload(b'<!DOCTYPE a [<!ENTITY x SYSTEM "file:///etc/passwd">]><a>&x;</a>').status_code == 422
    assert upload(b'<not-a-cfdi/>').status_code == 422
    xml=b'<cfdi:Comprobante xmlns:cfdi="http://www.sat.gob.mx/cfd/4" Version="4.0"/>'
    assert upload(xml, 'Facturas PDF').status_code == 422
    response=upload(xml)
    assert response.status_code == 200
    assert response.json()['documents'][0]['mime'] == 'application/xml'
    assert len(drive.files_saved) == 1


def test_extraction_can_assign_patient_without_overwriting_holder(app, monkeypatch):
    from test_mesa_claims import claim_data
    _, client, factory = app
    item = create(client, data=claim_data())[0].json()
    monkeypatch.setattr(mesa, 'read_case_document', lambda *args: ({'id':'scan', 'sha256':'fake'}, b'scan'))
    monkeypatch.setattr(mesa.mesa_documents, 'extract_candidates', lambda _: {'candidates':[{'field':'given_names','value':'LUIS ENRIQUE','page':1,'method':'ocr'}]})
    result=client.post(f"/mesa-control/cases/{item['id']}/documents/scan/confirm-extraction",json={
        'revision':item['revision'],'field':'given_names','target':'patient','value':'LUIS ENRIQUE','page':1})
    assert result.status_code == 200
    data=result.json()['data']
    assert data['given_names'] == 'ANA' and data['patient_given_names'] == 'LUIS ENRIQUE'
    assert result.json()['history'][-1]['evidence']['target_field'] == 'patient_given_names'


def test_claim_plauto_proposal_preserves_workflow_and_conditions(app, monkeypatch):
    from test_mesa_claims import claim_data
    import json
    _, client, factory = app
    item = create(client, data=claim_data(claim_stage='complement', bank_changed=None, claim_number='SIN123'))[0].json()
    proposed = {**item['data'], 'patient_given_names':'LUIS ENRIQUE', 'bank_changed':False}
    proposed.pop('workflow')  # Workflow is deliberately not a tool argument.
    class Model:
        def __init__(self, **kwargs): pass
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def post(self, url, **kwargs):
            payload = kwargs['json']
            schema = payload['tools'][0]['parameters']
            assert set(schema['required']) == set(schema['properties'])
            assert schema['properties']['bank_changed']['type'] == ['boolean', 'null']
            assert payload['max_output_tokens'] >= 1600 and payload['store'] is False
            assert 'workflow' not in schema['properties']
            return self
        def raise_for_status(self): pass
        def json(self):return {'output':[{'type':'function_call','name':'propose_case_data','arguments':json.dumps(proposed)}]}
    monkeypatch.setattr(mesa, 'httpx', SimpleNamespace(Client=Model, HTTPError=Exception))
    monkeypatch.setenv('PLAUTO_ENABLED','true');monkeypatch.setenv('PLAUTO_MODEL','test');monkeypatch.setenv('OPENAI_API_KEY','fake')
    result=client.post(f"/mesa-control/cases/{item['id']}/guide",json={'message':'El paciente se llama LUIS ENRIQUE y no cambió la cuenta.'})
    assert result.status_code == 200
    assert result.json()['proposal']['data']['workflow']=='reembolso_gmm'
    assert result.json()['proposal']['data']['bank_changed'] is False
    with factory() as db:assert db.get(MesaCase,item['id']).data['bank_changed'] is None


def test_invited_operator_access_requires_explicit_account_and_existing_permission(app, monkeypatch):
    api, client, _ = app
    from services.mesa_access import mesa_available
    monkeypatch.setattr(mesa, 'mesa_available', mesa_available)
    monkeypatch.setenv('MESA_OWNER_USERNAME', 'owner@example.test')
    monkeypatch.setenv('MESA_OPERATOR_USERNAMES', ' Pamela@example.test ')
    api.dependency_overrides[current_access_profile] = lambda: profile(role='admin', username='pamela@example.test')
    config = client.get('/mesa-control/config')
    assert config.status_code == 200
    assert config.json()['can_operate'] and config.json()['can_review']
    assert create(client)[0].status_code == 200
    api.dependency_overrides[current_access_profile] = lambda: profile(role='admin', username='other@example.test')
    assert client.get('/mesa-control/cases').status_code == 403
    assert create(client)[0].status_code == 403
    api.dependency_overrides[current_access_profile] = lambda: profile(role='admin', username='pamela@example.test', permission='lectura')
    assert client.get('/mesa-control/config').status_code == 403
    api.dependency_overrides[current_access_profile] = lambda: profile(role='admin', username='owner@example.test')
    assert client.get('/mesa-control/config').status_code == 200
    monkeypatch.delenv('MESA_OWNER_USERNAME')
    api.dependency_overrides[current_access_profile] = lambda: profile(role='admin', username='pamela@example.test')
    assert client.get('/mesa-control/config').status_code == 403


def test_validation_keeps_review_when_handoff_fails_then_retries_with_revision_check(app, monkeypatch):
    api, client, factory = app
    item = create(client)[0].json()
    path=f"/mesa-control/cases/{item['id']}/register-pending"
    assert client.post(path,json={'revision':item['revision']}).status_code==403
    complete(factory,item)
    item=call(client,item,'submit').json()
    api.dependency_overrides[current_access_profile]=lambda:profile(role='admin',username='reviewer')
    assert client.post(path,json={'revision':item['revision']}).status_code==409
    item=call(client,item,'claim').json()
    calls=[]
    def register(case, actor):
        assert case.status=='validated' and actor.username=='reviewer'
        calls.append(case.id)
        if len(calls)==1:raise TimeoutError('uncertain upload')
        return {'source':'emision-servicios','source_row':8,'case_id':case.id,'source_revision':'5','url':f'/pendientes?source=emision-servicios&mesa={case.id}'}
    monkeypatch.setattr(mesa.mesa_pending,'register',register)
    item=call(client,item,'validate',comment='Revisado').json()
    assert item['status']=='validated' and item['pending_registration']['status']=='failed'
    assert any(e['action']=='validate' for e in item['history'])
    old_revision=item['revision']
    response=client.post(path,json={'revision':old_revision})
    assert response.status_code==200
    item=response.json()
    assert item['pending_registration']['status']=='registered' and len(calls)==2
    assert client.post(path,json={'revision':old_revision}).status_code==409
    assert len(calls)==2
    changed=client.patch(f"/mesa-control/cases/{item['id']}",json={'revision':item['revision'],'data':{**item['data'],'notes':'Corrección posterior'}}).json()
    assert changed['status']=='draft' and changed['pending_registration']['changed_after_registration']
    assert client.post(path,json={'revision':changed['revision']}).status_code==409
    assert len(calls)==2


@pytest.mark.parametrize('workflow',['cirugia_programada_gmm','pago_directo_gmm'])
def test_hospital_requires_own_admin_checks_before_pending_registration(app,monkeypatch,workflow):
    from test_mesa_hospital import hospital_data
    api,client,factory=app
    item=create(client)[0].json()
    with factory() as db:
        obj=db.get(MesaCase,item['id']);obj.data=hospital_data(workflow)
        obj.documents=[{'id':str(i),'kind':kind} for i,kind in enumerate(mesa.requirements(obj))];db.commit()
    item=client.get('/mesa-control/cases').json()['cases'][0]
    assert item['notices'] and 'coverage' in item['review_checks']
    item=call(client,item,'submit').json()
    api.dependency_overrides[current_access_profile]=lambda:profile(role='admin',username='reviewer')
    item=call(client,item,'claim').json()
    assert call(client,item,'validate',comment='Revisado',review_checks=list(mesa.mesa_claims.REVIEW_CHECKS)).status_code==422
    monkeypatch.setattr(mesa.mesa_pending,'register',lambda *args:{'source':'siniestros','url':'/pendientes'})
    response=call(client,item,'validate',comment='Revisión documental y de condiciones realizada',review_checks=list(item['review_checks']))
    assert response.status_code==200 and response.json()['pending_registration']['status']=='registered'


def test_evidence_review_retains_original_and_enforces_scope_revision_and_permissions(app, monkeypatch):
    import hashlib
    from reportlab.pdfgen.canvas import Canvas
    api, client, factory = app
    item = create(client)[0].json()
    stream = io.BytesIO(); canvas = Canvas(stream)
    canvas.drawString(30, 700, 'RFC ABC110216R54'); canvas.save()
    content = stream.getvalue(); digest = hashlib.sha256(content).hexdigest()
    doc = {'id': 'document-test', 'sha256': digest, 'kind': 'Solicitud', 'name': 'test.pdf'}
    with factory() as db:
        case = db.get(MesaCase, item['id']); case.documents = [doc]; db.commit()
    monkeypatch.setattr(mesa, 'read_case_document', lambda item, document_id: (doc, content))
    reading = mesa.mesa_documents.extract_candidates(content)
    body = {'revision': item['revision'], 'document_sha256': digest,
            'candidate_id': reading['candidates'][0]['id'], 'decision': 'corrected',
            'role': 'contractor', 'person': 'Empresa de prueba',
            'corrected_value': 'ABC110216R55', 'reason': 'Verificado en imagen'}
    url = f"/mesa-control/cases/{item['id']}/documents/document-test/review-extraction"
    assert client.post(url, json=body).status_code == 403
    api.dependency_overrides[current_access_profile] = lambda: profile(role='admin', permission='consulta')
    assert client.post(url, json=body).status_code == 403
    api.dependency_overrides[current_access_profile] = lambda: profile(role='admin', scope=('EKILIBRA',))
    assert client.post(url, json=body).status_code == 404
    api.dependency_overrides[current_access_profile] = lambda: profile(role='admin')
    assert client.post(url, json={**body, 'document_sha256': '0'*64}).status_code == 409
    assert client.post(url, json={**body, 'candidate_id': '0'*64}).status_code == 409
    assert client.post(url, json={**body, 'reason': ''}).status_code == 422
    response = client.post(url, json=body)
    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated['data'] == item['data'] and updated['status'] == 'draft'
    assert client.post(url, json=body).status_code == 409
    with factory() as db:
        case = db.get(MesaCase, item['id'])
        saved = case.documents[0]
        assert saved['extraction_snapshot']['candidates'][0]['value'] == 'ABC110216R54'
        assert saved['extraction_reviews'][0]['value'] == 'ABC110216R55'
        assert case.history[-1]['action'] == 'evidence_reviewed'
        assert case.history[-1]['actor']
    assert 'extraction_snapshot' not in updated['documents'][0]


def test_evidence_preview_is_inline_private_and_hash_bound(app, monkeypatch):
    import hashlib
    from unittest.mock import Mock
    _, client, factory = app
    item = create(client)[0].json()
    content = b'%PDF-1.4 test'
    with factory() as db:
        case = db.get(MesaCase, item['id'])
        case.documents = [{'id': 'preview', 'name': 'test.pdf', 'drive_id': 'private',
                           'sha256': hashlib.sha256(content).hexdigest()}]
        db.commit()
    drive = Mock(); drive.files.return_value.get_media.return_value.execute.return_value = content
    monkeypatch.setattr(mesa.pendientes, 'build_pending_drive_service', lambda: drive)
    url = f"/mesa-control/cases/{item['id']}/documents/preview"
    assert client.get(url).headers['content-disposition'].startswith('attachment;')
    response = client.get(url + '?preview=true')
    assert response.headers['content-disposition'].startswith('inline;')
    assert response.headers['content-type'] == 'application/pdf'
    assert response.headers['cache-control'] == 'no-store'
    drive.files.return_value.get_media.return_value.execute.return_value = b'%PDF-changed'
    assert client.get(url + '?preview=true').status_code == 409


def test_claim_review_is_advisory_and_requires_operator_evidence(app, monkeypatch):
    import hashlib
    from reportlab.pdfgen.canvas import Canvas
    api, client, factory = app
    item = create(client, data={'client_name':'Prueba','workflow':'reembolso_gmm'})[0].json()
    content_io=io.BytesIO();c=Canvas(content_io);c.drawString(20,700,'Informe de prueba');c.save()
    content=content_io.getvalue();doc={'id':'report','sha256':hashlib.sha256(content).hexdigest(),'kind':'Informe médico firmado por cada médico tratante','name':'report.pdf'}
    with factory() as db:
        case=db.get(MesaCase,item['id']);case.documents=[doc];db.commit()
    monkeypatch.setattr(mesa,'read_case_document',lambda item,id:(doc,content))
    item=client.get('/mesa-control/cases/'+item['id']).json()
    body={'revision':item['revision'],'assessment_fingerprint':item['claim_assessment']['fingerprint'],
          'rule_id':'case_management','result':'consider_program','comment':'Revisado en documento',
          'document_id':'report','page':1,'patient_diagnosis_documented':True}
    url='/mesa-control/cases/'+item['id']+'/claim-review'
    assert client.post(url,json=body).status_code==403
    api.dependency_overrides[current_access_profile]=lambda:profile(role='admin')
    assert client.post(url,json={**body,'patient_diagnosis_documented':False}).status_code==422
    assert client.post(url,json={**body,'document_id':''}).status_code==422
    assert client.post(url,json={**body,'page':2}).status_code==422
    assert client.post(url,json={**body,'assessment_fingerprint':'0'*64}).status_code==409
    response=client.post(url,json=body);assert response.status_code==200,response.text
    saved=response.json();assert saved['status']=='draft' and saved['data']==item['data']
    assert saved['claim_assessment']['case_management']['review']['result']=='consider_program'
    assert saved['claim_assessment']['case_management']['review']['evidence']['sha256']==doc['sha256']
    assert client.post(url,json=body).status_code==409


def test_page_image_requires_operator_scope_and_matching_extraction_hash(app, monkeypatch):
    import hashlib
    from reportlab.pdfgen.canvas import Canvas
    api,client,factory=app
    item=create(client)[0].json();stream=io.BytesIO();c=Canvas(stream);c.drawString(20,700,'Document evidence');c.save()
    content=stream.getvalue();digest=hashlib.sha256(content).hexdigest()
    doc={'id':'page','sha256':digest,'name':'test.pdf','kind':'Solicitud'}
    monkeypatch.setattr(mesa,'read_case_document',lambda item,id:(doc,content))
    url=f"/mesa-control/cases/{item['id']}/documents/page/pages/1/image?sha256={digest}"
    assert client.get(url).status_code==403
    api.dependency_overrides[current_access_profile]=lambda:profile(role='admin',scope=('EKILIBRA',))
    assert client.get(url).status_code==404
    api.dependency_overrides[current_access_profile]=lambda:profile(role='admin')
    assert client.get(url.replace(digest,'0'*64)).status_code==409
    response=client.get(url)
    assert response.status_code==200,response.text
    assert response.content.startswith(b'\x89PNG')
    assert response.headers['cache-control']=='no-store, private'
    assert client.get(url.replace('/pages/1/','/pages/2/')).status_code==422
