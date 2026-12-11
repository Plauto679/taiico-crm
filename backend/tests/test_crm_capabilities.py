"""Authorization boundaries shared by Plauto and the future MCP adapter."""
from unittest.mock import patch

import pytest
from fastapi import HTTPException, BackgroundTasks

from services import crm_capabilities as caps, plauto, plauto_drive
from services.auth import AccessProfile, PROMOTORIAS
from services.crm_capabilities import operations
from test_plauto import db, profile


def external(user=None, scopes=()):
    return caps.CapabilityContext(profile=user or profile(), channel='mcp', scopes=frozenset(scopes))


def test_external_context_denies_by_default(db):
    with pytest.raises(HTTPException) as error:
        caps.execute('search_clients', {'query': 'Perez'}, external())
    assert error.value.status_code == 403
    assert caps.available(external()) == []


def test_delegation_cannot_expand_module_permissions(db):
    with pytest.raises(HTTPException) as error:
        caps.execute('search_clients', {'query': 'Perez'}, external(profile(permission='ninguno'), ['clients:read']))
    assert error.value.status_code == 403


def test_channels_share_scoped_results_and_direct_id_denial(db):
    context = external(scopes=['clients:read'])
    assert caps.execute('search_clients', {'query': 'Perez'}, context) == plauto.search_clients('Perez', profile())
    with pytest.raises(HTTPException) as error:
        caps.execute('get_client_overview', {'client_id': 'b'}, context)
    assert error.value.status_code == 404


@pytest.mark.parametrize('arguments', [
    {'query': 'Ana', 'username': 'someone'},
    {'query': 'Ana', 'scopes': ['clients:read']},
    {'query': 'Ana', 'profile': {'role': 'admin'}},
    {'query': 'Ana', 'password': 'sensitive'},
    {'query': 123}, {}, [], {'query': 'a' * 4001},
])
def test_contract_rejects_untrusted_identity_and_invalid_arguments(db, arguments):
    with patch.object(operations, 'search_clients') as search:
        with pytest.raises(HTTPException) as error:
            caps.execute('search_clients', arguments, caps.CapabilityContext(profile()))
        assert error.value.status_code == 422
        assert 'sensitive' not in error.value.detail
        search.assert_not_called()


def test_overview_requires_scopes_for_each_section(db):
    user = profile()
    user.module_permissions.update(cartera='lectura', renovaciones='lectura')
    restricted = caps.execute('get_client_overview', {'client_id': 'a'}, external(user, ['clients:read']))
    assert restricted['section_access'] == {'policies': 'forbidden', 'renewals': 'forbidden'}
    assert restricted['policies'] == restricted['renewals'] == []
    allowed = caps.execute('get_client_overview', {'client_id': 'a'}, external(user, ['clients:read', 'policies:read']))
    assert allowed['section_access'] == {'policies': 'allowed', 'renewals': 'forbidden'}


@pytest.mark.parametrize('name,args', [
    ('search_documents', {'client_id': 'a', 'query': ''}),
    ('read_document', {'client_id': 'a', 'file_id': 'file'}),
    ('search_legacy_folders', {'query': 'Ana'}),
    ('legacy_documents', {'folder_id': 'folder'}),
    ('read_legacy_document', {'folder_id': 'folder', 'file_id': 'file'}),
])
def test_external_documents_stay_disabled_even_for_central_admin(db, name, args):
    context = external(profile(scope=PROMOTORIAS), ['clients:read', 'documents:read', 'legacy:read'])
    with pytest.raises(HTTPException) as error:
        caps.execute(name, args, context)
    assert error.value.status_code == 403
    assert name not in [c.name for c in caps.available(context)]


def test_agent_document_tools_are_neither_advertised_nor_callable(db):
    user = AccessProfile('agent', 'agente', ('TAIICO',), 'rfc', ('METLIFE',), {'clientes': 'lectura'})
    context = caps.CapabilityContext(user)
    assert not any(c.documents or c.central_only for c in caps.available(context))
    with pytest.raises(HTTPException) as error:
        caps.execute('search_documents', {'client_id': 'a', 'query': ''}, context)
    assert error.value.status_code == 403


def test_shared_operations_do_not_depend_on_plauto_flag(db, monkeypatch):
    monkeypatch.setenv('PLAUTO_ENABLED', 'false')
    assert caps.execute('search_clients', {'query': 'Ana'}, external(scopes=['clients:read']))['clients']
    with pytest.raises(HTTPException) as error:
        plauto.search_clients('Ana', profile())
    assert error.value.status_code == 404


def test_external_proposals_require_scope_and_use_existing_human_confirmation(db):
    args = {'client_id': 'a', 'correo': 'new@example.test', 'telefono': None}
    with pytest.raises(HTTPException) as error:
        caps.execute('propose_contact_update', args, external(scopes=['clients:read']))
    assert error.value.status_code == 403
    result = caps.execute('propose_contact_update', args, external(scopes=['clients:propose']))
    assert result['proposal']['status'] == 'pending'
    background = BackgroundTasks()
    assert plauto.confirm_action(result['proposal']['id'], plauto.ConfirmRequest(confirm=True), background, profile()) == {'status': 'completed'}
    assert len(background.tasks) == 1
    assert not any('confirm' in c.name for c in caps.CATALOG)


def test_access_contract_lists_effective_capabilities_only(db):
    result = caps.execute('get_my_access', {}, external(scopes=['profile:read', 'clients:read']))
    assert result['tools'] == ['get_my_access', 'search_clients', 'get_client_overview']
    assert 'password' not in result
    assert result['contract_version'] == '1.0'


def test_search_only_legacy_branch_uses_shared_dispatcher(db):
    with patch.object(plauto_drive, 'legacy_root', return_value='root'), patch.object(plauto_drive, 'search_legacy_folders', return_value={'folders': []}), patch.object(caps, 'execute', wraps=caps.execute) as execute:
        plauto.chat(plauto.ChatRequest(message='Ana', search_only=True), profile(scope=PROMOTORIAS))
    assert [call.args[0] for call in execute.call_args_list] == ['search_clients', 'search_legacy_folders']


def test_plauto_tool_schemas_have_explicit_strict_object_requirements():
    for tool in caps.tool_schemas(caps.CapabilityContext(profile(scope=PROMOTORIAS))):
        schema = tool['parameters']
        assert schema['additionalProperties'] is False
        assert set(schema['required']) == set(schema['properties'])
        assert tool['strict'] is True


def test_authenticated_http_search_and_confirmation_preserve_ui_contract(db):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from services.authorization import current_access_profile

    app = FastAPI()
    app.include_router(plauto.router)
    app.dependency_overrides[current_access_profile] = profile
    with patch.object(plauto, 'sync_client_registry_mirror_best_effort') as sync, TestClient(app) as http:
        response = http.post('/plauto/chat', json={'message': 'Ana', 'search_only': True})
        assert response.status_code == 200
        assert response.json()['clients'][0]['id'] == 'a'
        proposal = plauto.propose_contact('a', 'new@example.test', None, profile())['proposal']
        path = '/plauto/actions/' + proposal['id']
        assert http.post(path, json={'confirm': True}).json() == {'status': 'completed'}
        assert http.post(path, json={'confirm': True}).json() == {'status': 'completed'}
        sync.assert_called_once()
