import json
import smtplib
import time
from types import SimpleNamespace
from unittest.mock import patch, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database import AuditLog
from services import collection_mail as mail
from services.authorization import current_access_profile


@pytest.fixture
def api(tmp_path):
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    AuditLog.__table__.create(engine)
    factory = sessionmaker(bind=engine)
    profile = SimpleNamespace(username='admin@example.com', can_operate=lambda module: True)
    app = FastAPI(); app.include_router(mail.router)
    app.dependency_overrides[current_access_profile] = lambda: profile
    token = 'a' * 32
    directory = tmp_path / token; directory.mkdir()
    draft = dict(id=token, username=profile.username, insurer='Metlife', branch='VIDA', policy_number='000123',
                 sender='admin@example.com', expires_at=time.time()+3600)
    mail.write_json(directory/'draft.json', draft)
    with (patch.object(mail, 'ROOT', tmp_path), patch.object(mail, 'SessionLocal', factory),
          patch.object(mail.history, 'visible_policies', return_value={'000123'}) as visible,
          patch.object(mail, 'manual_renewal_smtp_settings', return_value={'sender':'admin@example.com'}),
          patch.object(mail, 'filter_recipients', side_effect=lambda values: values),
          patch.object(mail, 'send_email_smtp') as smtp,
          TestClient(app, raise_server_exceptions=False) as client):
        yield SimpleNamespace(client=client, profile=profile, factory=factory, smtp=smtp, directory=directory,
                              url=f'/cancellation-mail/{token}/send', visible=visible)
    engine.dispose()


def payload():
    return dict(to='client@example.com', subject='Aviso de cancelación', body='Favor de regularizar su pago.')


def test_send_records_author_date_content_and_retries_without_resending(api):
    response = api.client.post(api.url, json=payload())
    assert response.status_code == 200
    entry = response.json()
    assert entry['username'] == 'admin@example.com'
    assert entry['email']['to'] == 'client@example.com'
    assert entry['email']['status'] == 'accepted'
    assert entry['occurred_at'].endswith('+00:00')
    assert payload()['body'] in entry['comment']
    assert api.client.post(api.url, json=payload()).json() == entry
    assert api.smtp.call_count == 1
    assert api.smtp.call_args.kwargs['cc_recipients'] == []
    with api.factory() as db: assert db.query(AuditLog).count() == 1
    assert api.client.post(api.url, json={**payload(), 'body':'Changed'}).status_code == 409


def test_database_failure_after_acceptance_recovers_without_resend(api):
    with patch.object(mail, 'record_delivery', side_effect=RuntimeError('db unavailable')):
        response = api.client.post(api.url, json=payload())
        assert response.status_code == 503
        assert 'aceptado' in response.json()['detail']
    assert api.client.post(api.url, json=payload()).status_code == 200
    assert api.smtp.call_count == 1


@pytest.mark.parametrize('error,retry_status,calls', [(smtplib.SMTPAuthenticationError(535,b'no'),200,2), (TimeoutError(),409,1)])
def test_failed_or_uncertain_delivery_does_not_claim_sent(api,error,retry_status,calls):
    api.smtp.side_effect=error
    assert api.client.post(api.url,json=payload()).status_code in (422,503)
    with api.factory() as db: assert db.query(AuditLog).count() == 0
    api.smtp.side_effect=None
    assert api.client.post(api.url,json=payload()).status_code == retry_status
    assert api.smtp.call_count == calls


def test_claim_blocks_concurrent_send(api):
    (api.directory/'sending').touch()
    assert api.client.post(api.url,json=payload()).status_code == 409
    api.smtp.assert_not_called()


def test_owner_scope_and_operation_permissions(api):
    api.profile.username='other@example.com'
    assert api.client.post(api.url,json=payload()).status_code == 403
    api.profile.username='admin@example.com'; api.visible.return_value=set()
    assert api.client.post(api.url,json=payload()).status_code == 404
    api.profile.can_operate=lambda module: False
    assert api.client.post(api.url,json=payload()).status_code == 403
    api.smtp.assert_not_called()


@pytest.mark.parametrize('changes',[{'to':'invalid'}, {'subject':'Hi\nBcc: a@b.com'}, {'body':' '}, {'username':'spoof'}])
def test_invalid_input_never_sends(api,changes):
    assert api.client.post(api.url,json={**payload(),**changes}).status_code == 422
    api.smtp.assert_not_called()


def test_expired_or_changed_sender_and_opt_out(api):
    with patch.object(mail,'filter_recipients',return_value=[]):
        assert api.client.post(api.url,json=payload()).status_code == 422
    with patch.object(mail,'manual_renewal_smtp_settings',return_value={'sender':'other@example.com'}):
        assert api.client.post(api.url,json=payload()).status_code == 409
    draft=json.loads((api.directory/'draft.json').read_text());draft['expires_at']=0
    mail.write_json(api.directory/'draft.json',draft)
    assert api.client.post(api.url,json=payload()).status_code == 409
    api.smtp.assert_not_called()


def test_prepare_prefills_client_without_sending(api):
    db=MagicMock()
    db.query.return_value.filter.return_value.all.return_value=[SimpleNamespace(
        product=SimpleNamespace(branch='VIDA'),client=SimpleNamespace(full_name='Cliente',email='client@example.com'))]
    with patch.object(mail,'SessionLocal') as session:
        session.return_value.__enter__.return_value=db
        response=api.client.post('/cancellation-mail',json={'insurer':'Metlife','branch':'VIDA','policy_number':'000123'})
    assert response.status_code == 200
    assert response.json()['to']=='client@example.com'
    assert response.json()['sender']=='admin@example.com'
    assert '000123' in response.json()['body']
    assert 'password' not in response.json()
    api.smtp.assert_not_called()


def test_receipt_write_failure_blocks_duplicate_delivery(api):
    with patch.object(mail, 'write_json', side_effect=OSError('disk full')):
        response = api.client.post(api.url, json=payload())
    assert response.status_code == 503
    assert 'aceptado' in response.json()['detail']
    assert api.client.post(api.url, json=payload()).status_code == 409
    assert api.smtp.call_count == 1
