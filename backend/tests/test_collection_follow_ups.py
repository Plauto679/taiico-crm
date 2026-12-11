from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database import AuditLog
from services import collection_follow_ups as service
from services.authorization import current_access_profile


@pytest.fixture
def api():
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    AuditLog.__table__.create(engine)
    factory = sessionmaker(bind=engine)
    profile = SimpleNamespace(username='administrativo@taiico.mx', is_agent=False,
                              can_read=lambda module: True, can_operate=lambda module: True)
    app = FastAPI()
    app.include_router(service.router, prefix='/cobranza')
    app.dependency_overrides[current_access_profile] = lambda: profile
    with (patch.object(service, 'SessionLocal', factory),
          patch.object(service, 'visible_policies', return_value={'000123'}) as visible,
          TestClient(app) as client):
        yield client, profile, factory, visible
    engine.dispose()


def payload(**values):
    return dict(insurer='Metlife', branch='VIDA', policy_number='000123', channel='WhatsApp',
                outcome='Aviso de cancelación', comment='Se avisó al cliente.', **values)


def test_persistence_history_summary_and_isolation(api):
    client, profile, factory, _ = api
    data = payload()
    data['comment'] = 'a' * 5000
    first = client.post('/cobranza/follow-ups', json=data)
    assert first.status_code == 201
    assert first.json()['username'] == profile.username
    assert first.json()['occurred_at'].endswith('+00:00')
    assert client.post('/cobranza/follow-ups', json=payload()).status_code == 201
    query = {'insurer': 'Metlife', 'branch': 'VIDA'}
    history = client.get('/cobranza/follow-ups', params={**query, 'policy_number': '000123'}).json()
    assert len(history['entries']) == 2
    assert history['entries'][1]['comment'] == data['comment']
    assert history['entries'][0]['comment'] == 'Se avisó al cliente.'
    summary = client.get('/cobranza/follow-ups', params=query).json()['summaries']['000123']
    assert summary['count'] == 2
    assert summary['latest'] == history['entries'][0]
    for insurer, branch in [('Metlife', 'GMM'), ('SURA', 'GENERAL')]:
        assert client.get('/cobranza/follow-ups', params={'insurer': insurer, 'branch': branch}).json()['summaries'] == {}
    with factory() as db:
        assert db.query(AuditLog).count() == 2


def test_read_only_and_module_permissions(api):
    client, profile, _, _ = api
    profile.can_operate = lambda module: False
    assert client.post('/cobranza/follow-ups', json=payload()).status_code == 403
    response = client.get('/cobranza/follow-ups', params={'insurer': 'Metlife', 'branch': 'VIDA', 'policy_number': '000123'})
    assert response.status_code == 200
    assert response.json()['can_operate'] is False
    profile.can_read = lambda module: False
    assert client.get('/cobranza/follow-ups', params={'insurer': 'Metlife', 'branch': 'VIDA'}).status_code == 403


def test_policy_scope_enforced_for_read_and_write(api):
    client, _, _, visible = api
    visible.return_value = set()
    assert client.post('/cobranza/follow-ups', json=payload()).status_code == 404
    assert client.get('/cobranza/follow-ups', params={'insurer': 'Metlife', 'branch': 'VIDA', 'policy_number': '000123'}).status_code == 404


@pytest.mark.parametrize('field,value', [('comment', '  '), ('comment', 'x' * 5001), ('channel', 'SMS'), ('username', 'spoofed'), ('policy_number', '')])
def test_validates_input_and_rejects_spoofed_author(api, field, value):
    data = payload()
    data[field] = value
    assert api[0].post('/cobranza/follow-ups', json=data).status_code == 422


def test_metlife_visibility_uses_scoped_base():
    profile = object()
    with (patch.object(service, 'profile_allows_insurer', return_value=True),
          patch.object(service, 'collection_base', return_value=[{'# de Póliza': '000123'}]) as base):
        assert service.visible_policies('Metlife', 'GMM', profile) == {'000123'}
        base.assert_called_once_with('GMM', None, None, profile, include_portal=False)
    with patch.object(service, 'profile_allows_insurer', return_value=False):
        with pytest.raises(service.HTTPException) as error:
            service.visible_policies('Metlife', 'VIDA', profile)
        assert error.value.status_code == 403
    with pytest.raises(service.HTTPException) as error:
        service.visible_policies('SURA', 'VIDA', profile)
    assert error.value.status_code == 422
