import hashlib
import io
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import pytest
from fastapi import HTTPException, UploadFile
from database import Client, Insurer, Product, Policy
from services import renewal_expediente as svc
from test_sura_emision import sessions


def policy():
    return SimpleNamespace(policy_number='123', effective_end_date=date(2026, 12, 20), client=SimpleNamespace(drive_folder_id='parent', rfc='GODE900101ABC', status='active'))


def drive():
    service = MagicMock()
    service.files().get().execute.return_value = {'name': 'GODE900101ABC - Cliente', 'mimeType': svc.FOLDER_MIME_TYPE}
    service.files().create().execute.return_value = {'id': 'renewal', 'name': '2026-11-26 10-00 Renovacion póliza 123 2026 - 2027'}
    service.reset_mock()
    return service


def test_folder_convention_and_parent():
    service = drive()
    with patch.object(svc, 'list_folder_children', return_value=[]):
        svc.ensure_folder(service, policy())
    body = service.files().create.call_args.kwargs['body']
    assert body['parents'] == ['parent']
    assert body['name'].endswith('Renovacion póliza 123 2026 - 2027')


def test_reuse_and_ambiguity():
    service = drive()
    existing = {'id': 'old', 'name': '2025-01-01 Renovacion póliza 123 2026 - 2027', 'mimeType': svc.FOLDER_MIME_TYPE}
    with patch.object(svc, 'list_folder_children', return_value=[existing]):
        assert svc.ensure_folder(service, policy())['id'] == 'old'
    service.files().create.assert_not_called()
    with patch.object(svc, 'list_folder_children', return_value=[existing, existing]):
        with pytest.raises(HTTPException) as exc:
            svc.ensure_folder(service, policy())
        assert exc.value.status_code == 409


def test_missing_unique_folder_and_wrong_identity():
    service = drive()
    p = policy(); p.client.drive_folder_id = None
    with pytest.raises(HTTPException, match='Clientes'):
        svc.ensure_folder(service, p)
    service.files().get.assert_not_called()
    service.files().get().execute.return_value['name'] = 'OTRO900101ABC - Otro'
    with pytest.raises(HTTPException, match='RFC'):
        svc.ensure_folder(service, policy())
    service.files().create.assert_not_called()


def test_upload_retry_skips_identical_and_preserves_conflicts():
    service = drive()
    service.files().list().execute.return_value = {'files': [
        {'name': 'ok.pdf', 'md5Checksum': hashlib.md5(b'ok').hexdigest()},
        {'name': 'conflict.pdf', 'md5Checksum': 'different'}]}
    result = svc.upload_files(service, 'renewal', [('ok.pdf', b'ok', 'application/pdf'), ('conflict.pdf', b'new', 'application/pdf'), ('new.pdf', b'new', 'application/pdf')])
    assert [f['ok'] for f in result] == [True, False, True]
    assert service.files().create.call_count == 1
    assert service.files().create.call_args.kwargs['body']['parents'] == ['renewal']


def test_partial_upload_failure_visible():
    service = drive()
    service.files().list().execute.return_value = {'files': []}
    service.files().create().execute.side_effect = [RuntimeError('offline'), {'id': 'uploaded'}]
    result = svc.upload_files(service, 'renewal', [('one', b'1', 'text/plain'), ('two', b'2', 'text/plain')])
    assert [f['ok'] for f in result] == [False, True]


def test_size_and_duplicate_names_rejected_before_upload():
    with patch.object(svc, 'MAX_BYTES', 3):
        with pytest.raises(HTTPException) as exc:
            svc.read_uploads([UploadFile(filename='big', file=io.BytesIO(b'1234'))])
        assert exc.value.status_code == 413
    with pytest.raises(HTTPException):
        svc.read_uploads([UploadFile(filename='same', file=io.BytesIO(b'')), UploadFile(filename='same', file=io.BytesIO(b''))])


def test_route_saves_link_and_checks_access_and_period(sessions):
    with sessions() as db:
        db.add(Insurer(id='aarco', name='AARCO'))
        db.add(Product(id='prod', insurer_id='aarco', name='Auto', branch='AUTO'))
        c = Client(full_name='Cliente', rfc='GODE900101ABC', drive_folder_id='parent', responsible_user_id='usr_pamela')
        db.add(c); db.flush()
        db.add(Policy(id='p', policy_number='123', client_id=c.id, insurer_id='aarco', product_id='prod', effective_start_date=date(2025,12,20), effective_end_date=date(2026,12,20), premium_amount=1, payment_frequency='annual', responsible_user_id='usr_pamela'))
        db.commit()
    service = drive()
    with patch.object(svc, 'SessionLocal', sessions), patch.object(svc, 'require_renewal_policy_access') as access, patch.object(svc, 'build_client_folder_drive_service', return_value=service), patch.object(svc, 'list_folder_children', return_value=[]):
        result = svc.create('AARCO_AXA', 'ALL', '123', date(2026,12,20), [], object())
        access.assert_called_once()
        with sessions() as db:
            assert db.get(Policy, 'p').document_link == result['expediente_url']
        with pytest.raises(HTTPException):
            svc.context('AARCO_AXA', 'ALL', '123', date(2027,12,20), object())
        access.side_effect = HTTPException(403, 'Denied')
        service.reset_mock()
        with pytest.raises(HTTPException) as exc:
            svc.create('AARCO_AXA', 'ALL', '123', date(2026,12,20), [], object())
        assert exc.value.status_code == 403
        service.files.assert_not_called()

def test_http_contract_accepts_empty_file_list():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    app = FastAPI(); app.include_router(svc.router)
    # Exercise real multipart validation, overriding only the permission dependency.
    route = next(r for r in svc.router.routes if getattr(r, 'path', None) == '/renovaciones/expediente' and 'POST' in getattr(r, 'methods', set()))
    dependency = route.dependant.dependencies[0].call
    app.dependency_overrides[dependency] = lambda: object()
    db = MagicMock(); p = policy(); p.document_link = None
    db.__enter__.return_value = db
    with patch.object(svc, 'SessionLocal', return_value=db), patch.object(svc, 'resolve_policy', return_value=p), patch.object(svc, 'build_client_folder_drive_service', return_value=drive()), patch.object(svc, 'ensure_folder', return_value={'id':'renewal', 'name':'Renewal'}):
        response = TestClient(app).post('/renovaciones/expediente', data={'insurer':'AARCO_AXA', 'type':'ALL', 'policy_number':'123', 'end_date':'2026-12-20'})
        assert response.status_code == 200
        assert response.json()['files'] == []
