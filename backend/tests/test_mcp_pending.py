from dataclasses import replace
from unittest.mock import patch
from uuid import uuid4

import pytest
from services.crm_capabilities import pending
from services.external_mcp import identity
from test_external_mcp import client, USER, tokens, rpc

TASK = 'Cambio de conducto de cobro (Conducto Agente)'
ADMIN = 'admin@example.org'
OPERATOR = replace(USER, module_permissions={**USER.module_permissions, 'pendientes':'operacion'})


def test_create_pending(client, monkeypatch):
    monkeypatch.setattr(identity, 'directory', lambda: ({'user@test':'pass-test'}, {'user@test':OPERATOR}))
    token = tokens(client,'profile:read pending:write policies:read')['access_token']
    catalog = {t['name']: t for t in rpc(client, token).json()['result']['tools']}
    assert catalog['get_pending_options']['annotations']['readOnlyHint']
    assert not catalog['create_pending_item']['annotations']['readOnlyHint']
    def call(name, **args):
        return rpc(client, token, 'tools/call', dict(name=name, arguments=args)).json()['result']
    monkeypatch.setattr(pending, 'policy_data', lambda n,p: dict(client_id='client', asegurado='Example',
        casificacion='GMM', poliza=n, promotoria='TAIICO', rfc_agente='TEST'))
    monkeypatch.setattr(pending.pending, '_admin_responsible_options', lambda: [{'email':ADMIN}])
    opts = call('get_pending_options', policy_number='001', responsible_query='admin')['structuredContent']
    assert opts['responsible_emails'] == [ADMIN] and TASK in opts['request_types']
    args = dict(policy_number='001', responsible_email=ADMIN, request_type=TASK, request_id=str(uuid4()))
    name = 'create_pending_item'
    with patch.object(pending.pending, 'register_service_pending') as writer:
        writer.return_value = {'row':{'source_row':5,'summary':{'Póliza':'001','Responsable':ADMIN,'Solicitud de':TASK}}}
        for bad in [dict(responsible_email='other'),dict(request_type='=evil'),dict(created_by='someone')]:
            assert call(name, **{**args, **bad})['isError']
        writer.assert_not_called()
        first = call(name, **args)
        assert first['structuredContent']['source_row'] == 5
        assert call(name, **args) == first
        assert call(name, **{**args,'policy_number':'002'})['isError']
        writer.assert_called_once()
        assert writer.call_args.kwargs['notify'] is False
        writer.side_effect = RuntimeError('unknown upload state')
        args['request_id'] = str(uuid4())
        assert call(name, **args)['isError'] and call(name, **args)['isError']
        assert writer.call_count == 2


def test_no_write_with_read_grant(client):
    assert 'pending:write' not in identity.allowed_scopes(USER)
    token = tokens(client,'profile:read pending:read policies:read')['access_token']
    assert not any(t['name']=='create_pending_item' for t in rpc(client, token).json()['result']['tools'])
    assert rpc(client,token,'tools/call',dict(name='create_pending_item',arguments={})).json()['result']['isError']


def test_assignment_workbook(client, monkeypatch):
    from test_pendientes import workbook_bytes
    from services import crm_capabilities as caps
    from types import SimpleNamespace
    p = pending.pending
    source = p.SOURCES['emision-servicios']
    headers = ['Contratante','Asegurado','RFC','Póliza','Casificacion','Tipo de Trámite','Solicitud de',
               'Promotoria','RFC Agente','Responsable','Recordatorio Futuro','Monto',
               p.AUTOMATIC_START_DATE_HEADERS[source.key]] + [f'Field{i}' for i in range(9)] + ['Historial']
    files = {'test': workbook_bytes(source.sheet_name, headers, [])}
    monkeypatch.setattr(p, '_source_file_id', lambda source:'test')
    monkeypatch.setattr(p, 'build_pending_drive_service', object)
    monkeypatch.setattr(p, '_download_workbook', lambda key,service: files[key])
    monkeypatch.setattr(p, '_upload_workbook', lambda key,b,service: files.update({key:b}))
    monkeypatch.setattr(p, '_clear_source_cache', lambda key: None)
    monkeypatch.setattr(p, 'load_pending_source', lambda source,service: p.parse_pending_workbook(files['test'],source))
    monkeypatch.setattr(p, '_resolve_pending_master_client', lambda **kw: dict(id='example',nombre='Example',rfc=''))
    monkeypatch.setattr(p, '_agent_options_for_profile', lambda *a: [dict(rfc='TEST',promotoria='TAIICO')])
    monkeypatch.setattr(p, '_admin_responsible_options', lambda: [{'email':ADMIN}])
    monkeypatch.setattr(p, '_notify_assigned_responsible', lambda *a,**kw: pytest.fail('Email'))
    monkeypatch.setattr(pending, 'load_agent_directory', lambda:[dict(rfc='TEST',promotoria='TAIICO',definitive_key='55')])
    policy = SimpleNamespace(client_id='example', client=SimpleNamespace(full_name='Example', status='active'),
                             product=SimpleNamespace(branch='GMM'))
    ctx = caps.CapabilityContext(OPERATOR,'mcp',frozenset({'pending:write','policies:read'}))
    args = dict(policy_number='001', responsible_email=ADMIN, request_type=TASK, request_id=str(uuid4()))
    with patch.object(pending.operations,'SessionLocal'), patch('services.polizas.scoped') as scoped, patch(
            'services.renovaciones.metlife_policy_agent_key',return_value='55'):
        scoped.return_value.filter.return_value.first.return_value = None
        with pytest.raises(p.HTTPException) as denied:
            caps.execute('create_pending_item',args,ctx)
        assert denied.value.status_code == 403
        scoped.return_value.filter.return_value.first.return_value = policy
        assert caps.execute('create_pending_item',args,ctx)['source_row'] == 2
    rows = p.parse_pending_workbook(files['test'],source)['rows']
    assert len(rows) == 1 and rows[0]['summary']['Responsable'] == ADMIN
