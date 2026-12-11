from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import pytest
from fastapi import BackgroundTasks, HTTPException
from database import Client, SuraPolicyClient
from services import client_expediente as folders, clientes
from services.sura_clients import sync_policy_clients, decorate_policy_clients
from test_sura_emision import sessions, parse, line
from test_client_delete import CENTRAL_PROFILE

RFC = 'GODE900101ABC'

def folder():
    return {'id': 'folder123456', 'name': RFC + ' - CLIENTE', 'mimeType': folders.FOLDER_MIME_TYPE}

def test_create_and_retry_reuses_folder():
    client = SimpleNamespace(rfc=RFC, full_name='Cliente', drive_folder_id=None)
    service = MagicMock()
    service.files().create().execute.return_value = folder()
    service.files().get().execute.return_value = folder()
    service.reset_mock()
    with patch.object(folders, 'list_folder_children', return_value=[]):
        folders.ensure_client_expediente(client, service)
        folders.ensure_client_expediente(client, service)
    assert service.files().create.call_count == 1
    assert client.drive_folder_url.endswith('/folder123456')

@pytest.mark.parametrize('count', [1, 2])
def test_existing_folder_lookup_and_ambiguity(count):
    client = SimpleNamespace(rfc=RFC, full_name='Cliente', drive_folder_id=None)
    service = MagicMock()
    with patch.object(folders, 'list_folder_children', return_value=[folder()] * count):
        if count == 2:
            with pytest.raises(HTTPException) as error:
                folders.ensure_client_expediente(client, service)
            assert error.value.status_code == 409
        else:
            folders.ensure_client_expediente(client, service)
            assert client.drive_folder_id == 'folder123456'
    service.files().create.assert_not_called()

@pytest.mark.parametrize('rfc', [None, '', 'INVALID', 'XAXX010101000'])
def test_no_folder_without_individual_valid_rfc(rfc):
    with pytest.raises(HTTPException) as error:
        folders.ensure_client_expediente(SimpleNamespace(rfc=rfc), MagicMock())
    assert error.value.status_code == 422

def test_linked_wrong_identity_not_replaced():
    service = MagicMock()
    service.files().get().execute.return_value = {**folder(), 'name': 'OTRO900101ABC - OTRO'}
    with pytest.raises(HTTPException) as error:
        folders.ensure_client_expediente(SimpleNamespace(rfc=RFC, drive_folder_id='folder123456'), service)
    assert error.value.status_code == 409
    service.files().create.assert_not_called()

def test_policy_reload_and_homonyms_and_changed_contractor(sessions):
    policies = parse(line(), line(policy='other'))['policies']
    with sessions() as db:
        assert sync_policy_clients(db, policies)['created'] == 2
        assert sync_policy_clients(db, policies)['created'] == 0
        assert db.query(Client).count() == 2
        policies[0]['contractors'] = ['OTRA PERSONA']
        assert sync_policy_clients(db, policies)['review_required'] == 1
        assert sync_policy_clients(db, policies)['review_required'] == 1
        assert decorate_policy_clients(db, policies)[0]['client_id'] is None

def test_rfc_reuses_client_and_folder_propagates(sessions):
    policies = parse(line(), line(policy='other'))['policies']
    for policy in policies:
        policy['common']['RFC'] = RFC
    with sessions() as db:
        assert sync_policy_clients(db, policies)['created'] == 1
        client = db.query(Client).one()
        client.drive_folder_url = 'https://drive.google.com/drive/folders/one'
        assert all(p['expediente_url'].endswith('/one') for p in decorate_policy_clients(db, policies))

def test_update_persists_generated_url_and_rolls_back_on_drive_failure(sessions):
    with sessions() as db:
        c = Client(full_name='Cliente', responsible_user_id='usr_pamela')
        db.add(c); db.commit(); cid = c.id
    request = clientes.UpdateClientRequest(client_id=cid, client=clientes.ClientModel(nombre='Cliente', rfc=RFC), generate_expediente=True)
    service = MagicMock()
    service.files().create().execute.side_effect = RuntimeError('offline')
    with patch.object(clientes, 'SessionLocal', sessions), patch.object(clientes, 'build_client_folder_drive_service', return_value=service), patch.object(folders, 'list_folder_children', return_value=[]):
        with pytest.raises(HTTPException) as error:
            clientes.update_client(request, BackgroundTasks(), CENTRAL_PROFILE)
        assert error.value.status_code == 502
        with sessions() as db:
            assert db.get(Client, cid).rfc is None
        service.files().create().execute.side_effect = None
        service.files().create().execute.return_value = folder()
        result = clientes.update_client(request, BackgroundTasks(), CENTRAL_PROFILE)
        assert result['client'].expediente_url.endswith('/folder123456')
        request.generate_expediente = False
        request.client.rfc = 'GODE910101ABC'
        request.client.expediente_url = result['client'].expediente_url
        result = clientes.update_client(request, BackgroundTasks(), CENTRAL_PROFILE)
        assert result['client'].expediente_url is None

def test_sura_client_visibility_respects_agent_codes(sessions):
    from services import client_promotorias as access
    policies = parse(line(agent='002015'), line(policy='mixed', agent='002015'), line(policy='mixed', agent='999'))['policies']
    profile = SimpleNamespace(is_central_admin=False, is_agent=True)
    with sessions() as db:
        sync_policy_clients(db, policies)
        with patch.object(access, 'profile_allows_insurer', return_value=True), patch.object(access, 'resolve_agent_scope', return_value=SimpleNamespace(allows_key=lambda k: k == '002015')), patch.object(access, 'profile_policy_numbers', return_value=[]):
            assert access.scope_client_query(db.query(Client), profile).count() == 1
        with patch.object(access, 'profile_allows_insurer', return_value=False), patch.object(access, 'profile_policy_numbers', return_value=[]):
            assert access.scope_client_query(db.query(Client), profile).count() == 0
