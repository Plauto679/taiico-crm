import hashlib
from contextlib import nullcontext
from types import SimpleNamespace as NS
from unittest.mock import Mock
import pytest
from services import aarco_review_completion as mod


def fixture(tmp_path, monkeypatch):
    b=b'%PDF reviewed';(tmp_path/'cover.pdf').write_bytes(b)
    c=NS(id='c',status='active',full_name='Confirmed',rfc='RFC',metadata_json={},drive_folder_id='unique',drive_folder_url='unique-url')
    p=NS(id='p',client_id='old',status='in_force',document_link='original-url')
    r=NS(original_policy_id='p',insurer_response='Enviada Manual',requested_modifications={'manual':'keep'})
    db=Mock();db.get.side_effect=lambda model,id:{'c':c,'p':p,'r':r}[id]
    db.query.return_value.filter.return_value.all.return_value=[]
    case=dict(client_id='c',expected_client_name='Confirmed',rfc='RFC',policy_id='p',renewal_id='r',expected_policy_client_id='old',expected_document_link='original-url',expected_status='Enviada Manual',message_digest='digest',existing_folder_id='manual',expected_folder_parents=['unique'],existing_cover_md5=hashlib.md5(b).hexdigest(),folder_name='Renewal',attachments=[dict(path='cover.pdf',name='different-name.pdf',sha256=hashlib.sha256(b).hexdigest())])
    drive=Mock();drive.files.return_value.get.return_value.execute.return_value={'id':'manual','parents':['unique'],'mimeType':mod.FOLDER_MIME_TYPE}
    monkeypatch.setattr(mod,'children',lambda *a:[{'md5Checksum':hashlib.md5(b).hexdigest()}])
    monkeypatch.setattr(mod,'client_folder_creation_lock',lambda *a:nullcontext())
    monkeypatch.setattr(mod,'ensure_client_expediente',Mock())
    upload=Mock(return_value=[]);monkeypatch.setattr(mod,'upload_files',upload)
    return db,c,p,r,case,drive,upload


def test_preserves_manual_status_url_and_skips_renamed_identical_pdf(tmp_path,monkeypatch):
    db,c,p,r,case,drive,upload=fixture(tmp_path,monkeypatch)
    for _ in range(2):
        result=mod.complete(db,case,tmp_path,drive)
        assert result['uploaded_now']==0
        assert p.document_link=='original-url' and r.insurer_response=='Enviada Manual'
        assert r.requested_modifications['manual']=='keep'
        assert p.client is c and r.client is c
    assert all(call.args[2]==[] for call in upload.call_args_list)


@pytest.mark.parametrize('changed',['attachment','status','duplicate'])
def test_stale_or_conflicting_evidence_never_mutates(tmp_path,monkeypatch,changed):
    db,c,p,r,case,drive,upload=fixture(tmp_path,monkeypatch)
    if changed=='attachment': (tmp_path/'cover.pdf').write_bytes(b'%PDF changed')
    if changed=='status': r.insurer_response='Renovada Manual'
    if changed=='duplicate': db.query.return_value.filter.return_value.all.return_value=[NS(id='other')]
    with pytest.raises(ValueError): mod.complete(db,case,tmp_path,drive)
    db.commit.assert_not_called();upload.assert_not_called();drive.files.assert_not_called()


def test_review_marker_only_skips_completed_documents(tmp_path):
    import json
    from jobs.run_aarco_renewal_inbox import reviewed_completion
    assert reviewed_completion(tmp_path) is None
    p=tmp_path/'review-resolution.json'
    p.write_text(json.dumps({'documents_completed':False,'reason':'RFC conflict'}))
    assert reviewed_completion(tmp_path) is None
    p.write_text(json.dumps({'documents_completed':True,'status':'Enviada Manual'}))
    assert reviewed_completion(tmp_path)['status']=='Enviada Manual'
