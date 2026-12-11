from unittest.mock import patch
from datetime import datetime

import pytest
from services import collection_follow_ups as service, collection_observations as notes
from database import AuditLog
from test_collection_follow_ups import api, payload


def request(**changes):
    return {'insurer':'Metlife','branch':'VIDA','policy_number':'000123','text':'Observación persistente','revision':None,**changes}


def test_observations_independent_persistent_and_listed(api):
    client, _, factory, _ = api
    saved = client.patch('/cobranza/observations', json=request())
    assert saved.status_code == 200
    note = saved.json()
    assert note['revision'] and note['text'] == 'Observación persistente'
    assert client.post('/cobranza/follow-ups',json={**payload(),'outcome':'Pagado','comment':''}).status_code == 201
    params = {'insurer':'Metlife','branch':'VIDA','policy_number':'000123'}
    detail = client.get('/cobranza/follow-ups',params=params).json()
    assert detail['observations'] == note
    assert len(detail['entries']) == 1
    summary = client.get('/cobranza/follow-ups',params={'insurer':'Metlife','branch':'VIDA'}).json()
    assert summary['observations']['000123'] == note
    assert summary['summaries']['000123']['follow_up']['outcome'] == 'Pagado'
    with factory() as db:
        assert notes.serialize(notes.current(db,'Metlife','VIDA','123')) == note
    for insurer,branch in [('Metlife','GMM'),('SURA','GENERAL'),('AARCO_AXA','GENERAL')]:
        assert client.get('/cobranza/follow-ups',params={'insurer':insurer,'branch':branch}).json()['observations'] == {}


def test_observations_stale_update_retry_and_clear(api):
    client, _, factory, _ = api
    first = client.patch('/cobranza/observations',json=request()).json()
    assert client.patch('/cobranza/observations',json=request()).json() == first
    assert client.patch('/cobranza/observations',json=request(text='Stale')).status_code == 409
    second = client.patch('/cobranza/observations',json=request(text='Actualizada',revision=first['revision'])).json()
    assert second['text'] == 'Actualizada'
    cleared = client.patch('/cobranza/observations',json=request(text='',revision=second['revision'])).json()
    assert cleared['text'] == '' and cleared['revision']
    with factory() as db: assert notes.query(db).count() == 3


def test_observations_require_operation_and_policy_visibility(api):
    client, profile, _, visible = api
    profile.can_operate=lambda module:False
    assert client.patch('/cobranza/observations',json=request()).status_code == 403
    profile.can_operate=lambda module:True
    visible.return_value=set()
    assert client.patch('/cobranza/observations',json=request()).status_code == 404


@pytest.mark.parametrize('changes',[{'text':'x'*10001},{'username':'spoof'},{'revision':'x'*37}])
def test_invalid_observation_updates_rejected(api,changes):
    assert api[0].patch('/cobranza/observations',json=request(**changes)).status_code == 422
