import os
from types import SimpleNamespace
from unittest.mock import patch, MagicMock

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from database import AuditLog
from services import whatsapp_channel as channel, collection_whatsapp as wa, collection_follow_ups as history
from services.authorization import current_access_profile


@pytest.fixture
def api(tmp_path):
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    AuditLog.__table__.create(engine); factory = sessionmaker(bind=engine)
    profile = SimpleNamespace(username='admin@example.com', can_operate=lambda m: True, can_read=lambda m: True)
    app = FastAPI(); app.include_router(wa.router); app.include_router(history.router)
    app.dependency_overrides[current_access_profile] = lambda: profile
    env = dict(WHATSAPP_SEND_ENABLED='true', WHATSAPP_ACCESS_TOKEN='secret-test', WHATSAPP_PHONE_NUMBER_ID='123',
        WHATSAPP_API_VERSION='v23.0', WHATSAPP_SENDER_NUMBER='+525555555555', WHATSAPP_TEMPLATE_LANGUAGE='es_MX',
        WHATSAPP_CANCELLATION_TEMPLATE_NAME='taiico_aviso_cancelacion', WHATSAPP_CANCELLATION_TEMPLATE_APPROVED='true',
        WHATSAPP_TEST_MODE='true', WHATSAPP_TEST_ALLOWLIST='525512345678')
    with (patch.dict(os.environ, env, clear=True), patch.object(channel, 'ROOT', tmp_path),
          patch.object(wa, 'SessionLocal', factory), patch.object(history, 'SessionLocal', factory),
          patch.object(history, 'visible_policies', return_value={'000123'}) as visible,
          patch.object(channel.httpx, 'post', return_value=httpx.Response(200, json={'messages':[{'id':'wamid.test'}]})) as post,
          TestClient(app, raise_server_exceptions=False) as client):
        draft = channel.prepare_draft(module='cobranza', context={'insurer':'Metlife','branch':'VIDA','policy_number':'000123'},
            username=profile.username, recipient='+525512345678', parameters=['Cliente','000123','Metlife'], template_key='cancellation')
        yield SimpleNamespace(client=client, profile=profile, factory=factory, post=post, draft=draft, visible=visible,
            url=f"/cancellation-whatsapp/{draft['id']}/send")
    engine.dispose()


def payload(): return {'to':'+52 55 1234 5678', 'consent':True}


def accepted_response():
    return httpx.Response(200, json={'messages':[{'id':'wamid.test'}]}, request=httpx.Request('POST','https://graph.facebook.com/test'))


def test_unconfigured_channel_never_sends_or_records(api):
    with patch.dict(os.environ, {'WHATSAPP_SEND_ENABLED':'false', 'WHATSAPP_ACCESS_TOKEN':''}):
        status = api.client.get('/whatsapp/status').json()
        assert status['ready'] is False and status['pending']
        assert 'secret-test' not in str(status)
        assert api.client.post(api.url,json=payload()).status_code == 409
    api.post.assert_not_called()
    with api.factory() as db: assert db.query(AuditLog).count() == 0


def test_acceptance_records_user_time_id_and_history_without_duplicate(api):
    api.post.return_value = accepted_response()
    response = api.client.post(api.url,json=payload())
    assert response.status_code == 200, response.text
    entry=response.json()
    assert entry['username']=='admin@example.com'
    assert entry['channel']=='WhatsApp'
    assert entry['whatsapp']['message_id']=='wamid.test'
    assert entry['whatsapp']['status']=='accepted'
    assert entry['occurred_at'].endswith('+00:00')
    assert 'pendientes de confirmar' in entry['comment']
    assert api.client.post(api.url,json=payload()).json()==entry
    assert api.post.call_count==1
    body=api.post.call_args.kwargs['json']
    assert body['to']=='525512345678' and body['type']=='template'
    assert body['template']['components'][0]['parameters'][1]['text']=='000123'
    result=api.client.get('/follow-ups',params={'insurer':'Metlife','branch':'VIDA','policy_number':'000123'}).json()
    assert result['entries']==[entry]


def test_db_failure_recovers_without_resending(api):
    api.post.return_value=accepted_response()
    with patch.object(wa,'record_delivery',side_effect=RuntimeError()):
        assert api.client.post(api.url,json=payload()).status_code==503
    assert api.client.post(api.url,json=payload()).status_code==200
    assert api.post.call_count==1


@pytest.mark.parametrize('changes',[{'to':'5512345678'}, {'to':'+52abc5512345678'}, {'consent':False}, {'username':'spoof'}])
def test_validation(api,changes):
    assert api.client.post(api.url,json={**payload(),**changes}).status_code==422
    api.post.assert_not_called()


def test_test_allowlist_and_template_configuration(api):
    assert api.client.post(api.url,json={'to':'+525599999999','consent':True}).status_code==422
    with patch.dict(os.environ,{'WHATSAPP_CANCELLATION_TEMPLATE_APPROVED':'false'}):
        assert api.client.post(api.url,json=payload()).status_code==409
    with patch.dict(os.environ,{'WHATSAPP_CANCELLATION_TEMPLATE_NAME':'changed'}):
        assert api.client.post(api.url,json=payload()).status_code==409
    api.post.assert_not_called()


def test_owner_module_scope_and_permission(api):
    api.profile.username='someone@example.com'
    assert api.client.post(api.url,json=payload()).status_code==403
    api.profile.username='admin@example.com';api.visible.return_value=set()
    assert api.client.post(api.url,json=payload()).status_code==404
    api.visible.return_value={'000123'};api.profile.can_operate=lambda m:False
    assert api.client.post(api.url,json=payload()).status_code==403
    api.post.assert_not_called()


def test_timeout_or_missing_id_is_not_recorded_and_blocks_resend(api):
    api.post.side_effect=httpx.ReadTimeout('timeout')
    assert api.client.post(api.url,json=payload()).status_code==503
    assert api.client.post(api.url,json=payload()).status_code==409
    assert api.post.call_count==1
    with api.factory() as db: assert db.query(AuditLog).count()==0


def test_provider_rejection_is_retryable_without_success_record(api):
    api.post.return_value=httpx.Response(400,json={'error':{'message':'private provider data'}})
    response=api.client.post(api.url,json=payload())
    assert response.status_code==422 and 'private provider data' not in response.text
    with api.factory() as db: assert db.query(AuditLog).count()==0
    api.post.return_value=accepted_response()
    assert api.client.post(api.url,json=payload()).status_code==200


def test_prepare_without_configuration_returns_preview_but_never_sends(api):
    db=MagicMock();db.query.return_value.filter.return_value.all.return_value=[SimpleNamespace(
        product=SimpleNamespace(branch='VIDA'),client=SimpleNamespace(full_name='Cliente',phone='5512345678'))]
    with patch.object(wa,'SessionLocal') as session, patch.dict(os.environ,{'WHATSAPP_SEND_ENABLED':'false'}):
        session.return_value.__enter__.return_value=db
        response=api.client.post('/cancellation-whatsapp',json=api.draft['context'])
    assert response.status_code==200
    assert response.json()['recipient']=='5512345678'
    assert response.json()['channel']['ready'] is False
    assert '000123' in response.json()['message']
    api.post.assert_not_called()


def test_claim_and_receipt_failure_block_duplicate(api):
    api.post.return_value=accepted_response()
    with patch.object(channel,'write_json',side_effect=OSError()):
        assert api.client.post(api.url,json=payload()).status_code==503
    assert api.client.post(api.url,json=payload()).status_code==409
    assert api.post.call_count==1


def test_shared_outbox_draft_cannot_cross_modules(api):
    with pytest.raises(wa.HTTPException) as error:
        channel.load_draft(api.draft['id'],api.profile.username,'renovaciones')
    assert error.value.status_code==403


def test_missing_provider_id_never_claims_acceptance(api):
    api.post.return_value=httpx.Response(200,json={'messages':[]},request=httpx.Request('POST','https://graph.facebook.com/test'))
    assert api.client.post(api.url,json=payload()).status_code==503
    assert api.client.post(api.url,json=payload()).status_code==409
    with api.factory() as db: assert db.query(AuditLog).count()==0


def test_expired_draft_cannot_send(api):
    draft={**api.draft,'expires_at':0}
    channel.write_json(channel.ROOT/draft['id']/'draft.json',draft)
    assert api.client.post(api.url,json=payload()).status_code==409
    api.post.assert_not_called()
