import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dataclasses import replace
from datetime import date
from unittest.mock import Mock
import json
import smtplib
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database import Base, User, Insurer, Product, Client, Policy, Renewal
from services import renewal_mail_drafts as service
from services.renovaciones import manual_renewal_smtp_settings
from services.auth import AccessProfile, PROMOTORIAS
from services.authorization import current_access_profile

PROFILE = AccessProfile('operator@example.com', 'admin', PROMOTORIAS, '', (), {'renovaciones': 'operacion'})

@pytest.fixture
def setup(monkeypatch, tmp_path):
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(service, 'SessionLocal', factory)
    monkeypatch.setattr(service, 'DRAFT_ROOT', tmp_path/'drafts')
    monkeypatch.setenv('RENEWAL_EMAIL_INTERNAL_ONLY', 'false')
    folder = tmp_path/'documents';folder.mkdir()
    (folder/'Caratula.pdf').write_bytes(b'%PDF-test-policy')
    (folder/'Recibo.pdf').write_bytes(b'%PDF-test-receipt')
    (folder/'Comisiones.pdf').write_bytes(b'private commissions')
    with factory() as db:
        db.add_all([User(id='u', name='Operator', email='operator@example.com', role='admin'), Insurer(id='metlife', name='MetLife')]);db.flush()
        db.add(Product(id='gmm', name='GMM', branch='GMM', insurer_id='metlife'));db.flush()
        db.add(Client(id='c', full_name='Cliente Ejemplo', email='client@example.com', responsible_user_id='u'));db.flush()
        db.add(Policy(id='p', policy_number='000123.45', insurer_id='metlife', product_id='gmm', client_id='c', responsible_user_id='u', effective_start_date=date(2026,1,1), effective_end_date=date(2027,1,1), premium_amount=100, payment_frequency='annual', document_link=str(folder)));db.commit()
    monkeypatch.setattr(service.renewal, 'metlife_policy_promotoria', lambda *args:'TAIICO')
    monkeypatch.setattr(service.renewal, 'manual_renewal_smtp_settings', lambda username: {'sender':'sender@example.com'})
    monkeypatch.setattr(service.renewal, 'renewal_email_cc_recipients', lambda to: ['copy@example.com'])
    monkeypatch.setattr(service.renewal, 'renewal_agent_email_cc_recipients', lambda to: ['agentcopy@example.com'])
    monkeypatch.setattr(service.renewal, 'metlife_gmm_agents', lambda: {('000123.45','2027-01-01'):{'AGENTE':'321'}})
    from test_agentes import workbook_bytes
    from services import agentes
    raw = agentes.mutate_agent_workbook(workbook_bytes(), agentes.AgentFields(
        nombres='Agente Ejemplo', promotoria='TAIICO', clave_definitiva='321', correo_personal='agent@example.com'))
    monkeypatch.setattr(agentes, '_download_workbook', lambda _: raw)
    monkeypatch.setattr(agentes, 'apply_preferences', lambda d: {
        'agents': [{**a, 'recibir_comunicaciones': True} for a in d['agents']]})
    monkeypatch.setattr(agentes, '_replace_unchanged_directory', Mock(side_effect=AssertionError('Unexpected write')))
    monkeypatch.setattr('services.agent_communications.filter_recipients', lambda values: values)
    smtp = Mock();monkeypatch.setattr(service.renewal, 'send_email_smtp', smtp)
    app = FastAPI();app.include_router(service.router)
    app.dependency_overrides[current_access_profile] = lambda: PROFILE
    yield factory, smtp, TestClient(app), app
    engine.dispose()


def request(**changes):
    return service.PrepareMail(**dict(dict(insurer='Metlife',type='GMM',policy_number='000123.45',target='client',end_date='2027-01-01'),**changes))


def edited(draft, **changes):
    return service.SendMail(**dict(dict(to=['edited@example.com'],cc=[],subject='Asunto editado',body='Mensaje editado\nCon dos líneas.',attachment_ids=[draft['attachments'][0]['id']]),**changes))


def test_preview_is_read_only_and_filters_documents(setup):
    dbfactory,smtp,client,app=setup
    draft=service.prepare(request(),PROFILE)
    assert draft['to']==['client@example.com']
    assert draft['cc']==['copy@example.com']
    assert {x['name'] for x in draft['attachments']}=={'Caratula.pdf','Recibo.pdf','Guia_Taiico_Pago_MetLife.pdf'}
    assert all('content' not in x for x in draft['attachments'])
    smtp.assert_not_called()
    with dbfactory() as db: assert db.query(Renewal).count()==0


@pytest.mark.parametrize('target,status', [('client','Enviada Manual'),('agent','Enviado al agente')])
def test_sends_exact_edited_fields_and_selected_documents(setup,target,status):
    factory,smtp,_,_=setup
    draft=service.prepare(request(target=target),PROFILE)
    assert draft['to']==[('agent' if target=='agent' else 'client')+'@example.com']
    payload=edited(draft,cc=['review@example.com'])
    result=service.send(draft['id'],payload,PROFILE)
    args,kwargs=smtp.call_args
    assert args[:3]==(payload.subject,payload.body,['edited@example.com'])
    assert [x['name'] for x in args[3]]==['Caratula.pdf']
    assert kwargs['cc_recipients']==['review@example.com']
    assert result['attachment_count']==1
    with factory() as db:
        assert db.query(Renewal).one().insurer_response==status
        assert db.get(Client,'c').email=='client@example.com'


def test_retry_never_resends_or_overwrites_a_later_status(setup):
    factory,smtp,_,_=setup;draft=service.prepare(request(),PROFILE);payload=edited(draft)
    service.send(draft['id'],payload,PROFILE)
    with factory() as db:
        db.query(Renewal).one().insurer_response='Renovada Manual';db.commit()
    service.send(draft['id'],payload,PROFILE)
    assert smtp.call_count==1
    with factory() as db:assert db.query(Renewal).one().insurer_response=='Renovada Manual'
    with pytest.raises(HTTPException) as error:service.send(draft['id'],edited(draft,subject='Different'),PROFILE)
    assert error.value.status_code==409


def test_uncertain_delivery_blocks_retry_and_does_not_mark_sent(setup):
    factory,smtp,_,_=setup;draft=service.prepare(request(),PROFILE)
    smtp.side_effect=service.renewal.SmtpDeliveryUncertainError('Lost connection')
    with pytest.raises(HTTPException) as error:service.send(draft['id'],edited(draft),PROFILE)
    assert error.value.status_code==503
    with pytest.raises(HTTPException) as error:service.send(draft['id'],edited(draft),PROFILE)
    assert error.value.status_code==409
    assert smtp.call_count==1
    with factory() as db:assert db.query(Renewal).count()==0


def test_prepare_denies_wrong_insurer_and_unsaved_document_path(setup):
    _,smtp,_,_=setup
    for payload,profile in [(request(),replace(PROFILE,promotorias=('TAIICO',),aseguradoras=('AARCO',))),
                            (request(expediente='/etc/passwd'),PROFILE)]:
        with pytest.raises(HTTPException):service.prepare(payload,profile)
    smtp.assert_not_called()


def test_ownership_expiry_and_attachment_scope(setup,monkeypatch):
    _,smtp,client,app=setup;draft=service.prepare(request(),PROFILE)
    url=f"/renovaciones/mail-drafts/{draft['id']}/attachments/0"
    assert client.get(url).content==b'%PDF-test-policy'
    other=replace(PROFILE,username='other@example.com')
    app.dependency_overrides[current_access_profile]=lambda:other
    assert client.get(url).status_code==404
    with pytest.raises(HTTPException):service.send(draft['id'],edited(draft),other)
    with pytest.raises(HTTPException):service.send(draft['id'],edited(draft,attachment_ids=['../draft']),PROFILE)
    monkeypatch.setattr(service.time,'time',lambda:draft['expires_at']+1)
    with pytest.raises(HTTPException) as error:service.send(draft['id'],edited(draft),PROFILE)
    assert error.value.status_code==410
    smtp.assert_not_called()


def test_send_rechecks_revoked_insurer_assignment(setup):
    _,smtp,_,_=setup;draft=service.prepare(request(),PROFILE)
    with pytest.raises(HTTPException) as error:service.send(draft['id'],edited(draft),replace(PROFILE,promotorias=('TAIICO',),aseguradoras=('AARCO',)))
    assert error.value.status_code==403;smtp.assert_not_called()


def test_rejects_changed_attachment(setup):
    _,smtp,_,_=setup;draft=service.prepare(request(),PROFILE)
    (service.DRAFT_ROOT/draft['id']/'0.bin').write_bytes(b'changed')
    with pytest.raises(HTTPException) as error:service.send(draft['id'],edited(draft),PROFILE)
    assert error.value.status_code==409;smtp.assert_not_called()


def test_module_read_permission_cannot_prepare_or_send(setup):
    _,smtp,client,app=setup
    app.dependency_overrides[current_access_profile]=lambda:replace(PROFILE,module_permissions={'renovaciones':'lectura'})
    assert client.post('/renovaciones/mail-drafts',json=request().model_dump()).status_code==403
    assert client.post('/renovaciones/mail-drafts/'+'a'*32+'/send',json={'to':['a@example.com'],'cc':[],'subject':'Hello','body':'Body','attachment_ids':[]}).status_code==403
    smtp.assert_not_called()


def test_empty_attachments_is_respected(setup):
    _,smtp,_,_=setup;draft=service.prepare(request(),PROFILE)
    service.send(draft['id'],edited(draft,attachment_ids=[]),PROFILE)
    assert smtp.call_args.args[3]==[]


def test_internal_mode_cannot_be_bypassed(setup,monkeypatch):
    _,smtp,_,_=setup
    monkeypatch.setenv('RENEWAL_EMAIL_INTERNAL_ONLY','true');monkeypatch.setenv('RENEWAL_EMAIL_INTERNAL_RECIPIENTS','internal@example.com')
    draft=service.prepare(request(),PROFILE)
    assert draft['to']==['internal@example.com'] and draft['internal_only']
    with pytest.raises(HTTPException):service.send(draft['id'],edited(draft),PROFILE)
    with pytest.raises(HTTPException):service.send(draft['id'],edited(draft,to=draft['to'],cc=['external@example.com']),PROFILE)
    smtp.assert_not_called()


def test_missing_client_email_can_be_completed_in_editor(setup):
    factory,smtp,_,_=setup
    with factory() as db:db.get(Client,'c').email=None;db.commit()
    draft=service.prepare(request(),PROFILE)
    assert draft['to']==[]
    service.send(draft['id'],edited(draft),PROFILE)
    assert smtp.call_args.args[2]==['edited@example.com']


def test_header_injection_is_rejected(setup):
    from pydantic import ValidationError
    _,smtp,_,_=setup;draft=service.prepare(request(),PROFILE)
    with pytest.raises(ValidationError):edited(draft,subject='Subject\r\nBcc: secret@example.com')
    with pytest.raises(ValidationError):edited(draft,to=['ok@example.com\nBcc:bad@example.com'])
    smtp.assert_not_called()


def test_retry_after_status_failure_does_not_send_twice(setup,monkeypatch):
    _,smtp,_,_=setup;draft=service.prepare(request(),PROFILE);payload=edited(draft)
    original=service.mark_sent
    monkeypatch.setattr(service,'mark_sent',Mock(side_effect=RuntimeError('Database unavailable')))
    with pytest.raises(RuntimeError):service.send(draft['id'],payload,PROFILE)
    monkeypatch.setattr(service,'mark_sent',original)
    assert service.send(draft['id'],payload,PROFILE)['status_saved']
    assert smtp.call_count==1


def test_selected_renewal_period_is_updated_only(setup):
    factory,_,_,_=setup
    with factory() as db:
        db.add(Renewal(original_policy_id='p',client_id='c',renewal_deadline=date(2026,1,1),status='in_progress',insurer_response='Anterior'));db.commit()
    draft=service.prepare(request(),PROFILE)
    service.send(draft['id'],edited(draft),PROFILE)
    with factory() as db:
        statuses={r.renewal_deadline:r.insurer_response for r in db.query(Renewal)}
        assert statuses=={date(2026,1,1):'Anterior',date(2027,1,1):'Enviada Manual'}


def test_agent_contact_error_does_not_change_renewal(setup,monkeypatch):
    factory,smtp,_,_=setup
    monkeypatch.setattr('services.agentes.load_agents_directory', lambda: {'agents': []})
    with pytest.raises(HTTPException) as error:service.prepare(request(target='agent'),PROFILE)
    assert error.value.status_code==422;smtp.assert_not_called()
    with factory() as db:assert db.query(Renewal).count()==0


def add_prospector(factory, identifier='pro', email='prospector@example.com', *, active=True, ends=None):
    from database import Prospector, PolicyProspectorAssignment
    with factory() as db:
        db.add(Prospector(id=identifier,name='Prospectador '+identifier,normalized_name=identifier,email=email,is_active=active,created_by='test'));db.flush()
        db.add(PolicyProspectorAssignment(id='assignment-'+identifier,policy_id='p',prospector_id=identifier,commission_rate=.1,effective_from=date(2020,1,1),effective_to=ends,created_by='test'));db.commit()


def test_prospector_preview_and_send_use_assigned_contact(setup):
    factory,smtp,_,_=setup;add_prospector(factory)
    draft=service.prepare(request(target='prospector'),PROFILE)
    assert draft['to']==['prospector@example.com']
    assert draft['prospector_id']=='pro'
    assert draft['prospector_options']==[{'id':'pro','name':'Prospectador pro','email':'prospector@example.com'}]
    service.send(draft['id'],edited(draft,to=draft['to'],prospector_id='pro'),PROFILE)
    assert smtp.call_args.args[2]==['prospector@example.com']
    with factory() as db:assert db.query(Renewal).one().insurer_response=='Enviado al prospectador'


def test_multiple_prospectors_require_explicit_choice(setup):
    factory,smtp,_,_=setup;add_prospector(factory);add_prospector(factory,'second','second@example.com')
    draft=service.prepare(request(target='prospector'),PROFILE)
    assert draft['to']==[] and draft['prospector_id'] is None
    with pytest.raises(HTTPException):service.send(draft['id'],edited(draft),PROFILE)
    with pytest.raises(HTTPException):service.send(draft['id'],edited(draft,prospector_id='foreign'),PROFILE)
    smtp.assert_not_called()
    service.send(draft['id'],edited(draft,to=['second@example.com'],prospector_id='second'),PROFILE)
    assert smtp.call_count==1


def test_unassigned_or_inactive_prospector_cannot_be_used(setup):
    factory,smtp,_,_=setup
    with pytest.raises(HTTPException):service.prepare(request(target='prospector'),PROFILE)
    add_prospector(factory,active=False)
    with pytest.raises(HTTPException):service.prepare(request(target='prospector'),PROFILE)
    smtp.assert_not_called()


def test_prospector_assignment_rechecked_on_send(setup):
    from database import PolicyProspectorAssignment
    factory,smtp,_,_=setup;add_prospector(factory)
    draft=service.prepare(request(target='prospector'),PROFILE)
    with factory() as db:db.get(PolicyProspectorAssignment,'assignment-pro').is_active=False;db.commit()
    with pytest.raises(HTTPException) as error:service.send(draft['id'],edited(draft),PROFILE)
    assert error.value.status_code==409;smtp.assert_not_called()


def test_prospector_missing_email_can_be_completed(setup):
    factory,smtp,_,_=setup;add_prospector(factory,email=None)
    draft=service.prepare(request(target='prospector'),PROFILE)
    assert draft['prospector_id']=='pro' and draft['to']==[]
    service.send(draft['id'],edited(draft,to=['confirmed@example.com']),PROFILE)
    assert smtp.call_args.args[2]==['confirmed@example.com']


def test_manual_sender_is_the_authenticated_users_account(setup,monkeypatch):
    _,smtp,_,_=setup
    personal={'sender':PROFILE.username,'user':PROFILE.username,'host':'smtp.example.com','password':'fake-test-password'}
    resolver=Mock(return_value=personal)
    monkeypatch.setattr(service.renewal,'manual_renewal_smtp_settings',resolver)
    generic=Mock(side_effect=AssertionError('Generic sender must never be used'))
    monkeypatch.setattr(service.renewal,'renewal_smtp_settings',generic)
    draft=service.prepare(request(),PROFILE)
    assert draft['sender']==PROFILE.username and draft['sender_source']=='user_configuration'
    service.send(draft['id'],edited(draft),PROFILE)
    assert smtp.call_args.kwargs['settings']==personal
    assert resolver.call_count==2
    assert all(call.args==(PROFILE.username,) for call in resolver.call_args_list)
    generic.assert_not_called()


def test_old_draft_cannot_send_from_previous_generic_sender(setup,monkeypatch):
    _,smtp,_,_=setup;draft=service.prepare(request(),PROFILE)
    monkeypatch.setattr(service.renewal,'manual_renewal_smtp_settings',lambda username:{'sender':username})
    with pytest.raises(HTTPException) as error:service.send(draft['id'],edited(draft),PROFILE)
    assert error.value.status_code==409;smtp.assert_not_called()


@pytest.mark.parametrize('target', ['client', 'agent', 'prospector'])
def test_unconfigured_user_prepares_and_sends_with_default_account(setup, monkeypatch, target):
    factory, smtp, _, _ = setup
    if target == 'prospector':
        add_prospector(factory)
    default = {'sender': 'clientes@taiico.com', 'user': 'clientes@taiico.com',
               'password': 'test-only', 'host': 'smtp.gmail.com'}
    monkeypatch.setattr(service.renewal, 'manual_renewal_smtp_settings', manual_renewal_smtp_settings)
    monkeypatch.setattr(service.renewal, 'smtp_settings_for', lambda username: None)
    lookup = Mock(return_value=default)
    monkeypatch.setattr(service.renewal, 'smtp_settings_for_email_address', lookup)

    draft = service.prepare(request(target=target), PROFILE)
    assert draft['sender'] == 'clientes@taiico.com'
    assert draft['sender_source'] == 'default_configuration'
    service.send(draft['id'], edited(draft), PROFILE)
    assert smtp.call_args.kwargs['settings'] == {**default, 'sender_source': 'default_configuration'}
    assert lookup.call_count == 2
    assert all(call.args == ('clientes@taiico.com',) for call in lookup.call_args_list)


@pytest.mark.parametrize('branch,insurer', [('VIDA','metlife'),('GMM','metlife'),('ALL','aarco'),('ALL','axa')])
def test_manual_agent_email_saved_and_reused_for_each_carrier(setup, monkeypatch, branch, insurer):
    from services import agentes, aarco_base_loads
    from test_agentes import workbook_bytes
    factory, smtp, _, _ = setup
    profile = replace(PROFILE, module_permissions={'renovaciones':'operacion', 'agentes':'operacion'})
    with factory() as db:
        if insurer != 'metlife':
            db.add(Insurer(id=insurer, name=insurer))
            db.flush()
        db.add(Product(id='new', branch=branch, name='P', insurer_id=insurer))
        db.flush()
        p = db.get(Policy,'p')
        p.product_id = 'new'
        p.insurer_id = insurer
        db.commit()
    store = [agentes.mutate_agent_workbook(workbook_bytes(), agentes.AgentFields(
        nombres='Prueba', promotoria='TAIICO', clave_arranque='302', clave_definitiva='321'))]
    monkeypatch.setattr(agentes, '_download_workbook', lambda _: store[-1])
    def upload(_, original, updated):
        assert original == store[-1]
        store.append(updated)
    monkeypatch.setattr(agentes, '_replace_unchanged_directory', upload)
    monkeypatch.setattr(agentes, 'sync_identity', Mock())
    monkeypatch.setattr(agentes, 'clear_agent_directory_cache', Mock())
    monkeypatch.setattr(agentes.data_cache, 'invalidate', Mock())
    monkeypatch.setattr(service.renewal,'metlife_vida_agents',lambda: {('000123.45','2027-01-01'):{'AGENTE':'00302'}})
    monkeypatch.setattr(aarco_base_loads,'read_rows',lambda _: ([],{1:{
        'POLIZA':'000123.45','FIN VIGENCIA':'2027-01-01','AGENTE':'Prueba'}}))
    req = request(insurer='Metlife' if insurer=='metlife' else 'AARCO_AXA',type=branch,target='agent')
    draft = service.prepare(req,profile)
    assert draft['save_agent_email'] and not draft['to']
    assert draft['create_agent_on_send'] == (insurer != 'metlife')
    smtp.assert_not_called()
    assert len(store)==1
    payload = edited(draft,to=['first@example.com'],cc=['copy@example.com'])
    assert service.send(draft['id'],payload,profile)['agent_email_saved']
    service.send(draft['id'],payload,profile)
    smtp.assert_called_once()
    assert len(store)==2
    contacts=agentes.build_agent_directory(store[-1])['agents']
    saved=[r for r in contacts if r['correo_personal']=='first@example.com']
    assert len(saved)==1 and saved[0]['promotoria']==('TAIICO' if insurer=='metlife' else 'AARCO & AXA')
    assert contacts[0]['correo_personal']=='ana.lopez@example.com'
    second=service.prepare(req,profile)
    assert second['to']==['first@example.com'] and not second.get('save_agent_email')
    service.send(second['id'],edited(second),profile)
    assert len(store)==2
    with factory() as db:
        assert db.query(Renewal).one().insurer_response=='Enviado al agente'


def test_agent_changed_or_missing_never_sends(setup, monkeypatch):
    _,smtp,_,_=setup
    draft=service.prepare(request(target='agent'),PROFILE)
    monkeypatch.setattr(service.renewal,'metlife_gmm_agents',lambda: {('000123.45','2027-01-01'):{'AGENTE':'456'}})
    with pytest.raises(HTTPException,match='cambió'):
        service.send(draft['id'],edited(draft),PROFILE)
    monkeypatch.setattr(service.renewal,'metlife_gmm_agents',lambda: {('000123.45',''):{'AGENTE':'321'}})
    with pytest.raises(HTTPException,match='identificado'):
        service.prepare(request(target='agent'),PROFILE)
    smtp.assert_not_called()
