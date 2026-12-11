from datetime import date
from types import SimpleNamespace as NS
from unittest.mock import Mock
from email.message import EmailMessage
import pytest
from services.aarco_renewal_inbox import parse, process, WAITING, READY, name_key


def test_ignores_other_sender_and_quotes():
    m=EmailMessage();m['From']='someone@example.com';m['Subject']='RE - ENVDIGITAL - AXA'
    m.set_content('Solicitud de Renovación Recibida en AARCO en ENVÍO DIGITAL')
    assert parse(m.as_bytes()) is None
    m.replace_header('From','notificaciones@aarco3030.net')
    m.replace_header('Subject','COTIZACION - AXA')
    assert parse(m.as_bytes()) is None


def setup():
    c=NS(id='client',status='active',rfc=None,drive_folder_id=None,full_name='MARIA GUADALUPE ORTEGA PIERRES')
    p=NS(id='p',client=c,status='in_force',effective_end_date=date(2026,12,20))
    r=NS(insurer_response=None,requested_modifications={})
    db=Mock();db.query.return_value.filter_by.return_value.all.side_effect=[[p],[r]]
    db.query.return_value.all.return_value=[c]
    item={'old_policy':'150249110402','start':'2026-12-20','end':'2027-12-20','new_policy':'150249110403','name':'ORTEGA PIERRES MARIA GUADALUPE','rfc':'OEPG520101940'}
    return db,p,r,item


def prepare_files(tmp_path,item,monkeypatch):
    import hashlib
    import services.aarco_renewal_inbox as mod
    (tmp_path/'00.pdf').write_bytes(b'%PDF document')
    item['attachments']=[{'file':'00.pdf','name':'policy.pdf','sha256':hashlib.sha256(b'%PDF document').hexdigest()}]
    monkeypatch.setattr(mod,'corroborated_covers',lambda *args:[item['new_policy']])
    monkeypatch.setattr(mod,'ensure_client_expediente',Mock())
    monkeypatch.setattr(mod,'ensure_folder',lambda *args:{'id':'renewal'})
    monkeypatch.setattr(mod,'upload_files',Mock(return_value=[{'ok':True}]))
    return mod


def test_creates_missing_folder_from_confirmed_rfc(tmp_path,monkeypatch):
    db,p,r,item=setup();drive=Mock();mod=prepare_files(tmp_path,item,monkeypatch)
    assert process(db,item,tmp_path,drive)==READY
    assert p.client.rfc==item['rfc']
    mod.ensure_client_expediente.assert_called_once_with(p.client,drive.return_value)
    assert r.requested_modifications['aarco_identity_evidence']['previous_rfc'] is None


def test_changed_attachment_never_creates_folder(tmp_path,monkeypatch):
    db,p,r,item=setup();mod=prepare_files(tmp_path,item,monkeypatch)
    (tmp_path/'00.pdf').write_bytes(b'%PDF altered')
    with pytest.raises(ValueError,match='cambió'):process(db,item,tmp_path,Mock())
    mod.ensure_client_expediente.assert_not_called()
    assert p.client.rfc is None


def test_duplicate_rfc_never_creates_folder(tmp_path,monkeypatch):
    db,p,r,item=setup();mod=prepare_files(tmp_path,item,monkeypatch)
    db.query.return_value.all.return_value=[p.client,NS(id='other',rfc=item['rfc'],full_name='Other')]
    assert 'duplicados' in process(db,item,tmp_path,Mock())
    mod.ensure_client_expediente.assert_not_called()


def test_unconfirmed_pdf_never_creates_folder(tmp_path,monkeypatch):
    db,p,r,item=setup();mod=prepare_files(tmp_path,item,monkeypatch)
    monkeypatch.setattr(mod,'corroborated_covers',lambda *args:[])
    assert 'carátula' in process(db,item,tmp_path,Mock())
    mod.ensure_client_expediente.assert_not_called()



@pytest.mark.parametrize('field,value',[('rfc','OTHER900101ABC'),('full_name','Otro Cliente')])
def test_identity_conflicts_never_upload(tmp_path,field,value):
    db,p,r,item=setup();setattr(p.client,field,value);drive=Mock()
    assert 'identidad' in process(db,item,tmp_path,drive)
    drive.assert_not_called();db.commit.assert_not_called()


def test_wrong_period_never_attaches(tmp_path):
    db,p,r,item=setup();p.effective_end_date=date(2025,12,20);drive=Mock()
    assert 'vigencia' in process(db,item,tmp_path,drive)
    drive.assert_not_called()


def test_does_not_override_sent(tmp_path):
    db,p,r,item=setup();r.insurer_response='Enviada Manual';drive=Mock()
    assert 'estatus previo' in process(db,item,tmp_path,drive)
    drive.assert_not_called();db.commit.assert_not_called()


def test_retries_after_folder_creation(tmp_path,monkeypatch):
    import hashlib
    import services.aarco_renewal_inbox as mod
    from contextlib import nullcontext
    db,p,r,item=setup();prepare_files(tmp_path,item,monkeypatch);r.insurer_response=WAITING;p.client.drive_folder_id='unique';p.client.rfc=item['rfc']
    (tmp_path/'00.pdf').write_bytes(b'%PDF document')
    item['attachments']=[{'file':'00.pdf','name':'policy.pdf','sha256':hashlib.sha256(b'%PDF document').hexdigest()}]
    monkeypatch.setattr(mod,'client_folder_creation_lock',lambda _:nullcontext())
    monkeypatch.setattr(mod,'ensure_folder',lambda s,p:{'id':'renewal'})
    upload=Mock(return_value=[{'ok':True}]);monkeypatch.setattr(mod,'upload_files',upload)
    assert process(db,item,tmp_path,Mock())==READY
    assert r.insurer_response==READY
    assert p.document_link.endswith('/renewal');upload.assert_called_once()


def test_parse_new_number_and_pdf_identity(monkeypatch):
    import services.aarco_renewal_inbox as mod
    m=EmailMessage();m['From']='AARCO <notificaciones@aarco3030.net>';m['Subject']='RE - ENVDIGITAL - AXA - AUI'
    m.set_content('Solicitud de Renovación Recibida en AARCO en ENVÍO DIGITAL Contratante: ORTEGA PIERRES MARIA GUADALUPE - OEPG520101940 No. Póliza Anterior: 150249110402 Vigencia del: 20/12/2026 al: 20/12/2027')
    m.add_attachment(b'%PDF fixture',maintype='application',subtype='pdf',filename='150249110403.pdf')
    monkeypatch.setattr(mod,'PdfReader',lambda _: NS(pages=[NS(extract_text=lambda:'OEPG520101940 150249110403 Desde 20/Dec/2026 Hasta 20/Dec/2027')]))
    item,files=parse(m.as_bytes())
    assert item['old_policy']=='150249110402' and item['new_policy']=='150249110403'
    assert len(files)==1
    monkeypatch.setattr(mod,'PdfReader',lambda _: NS(pages=[NS(extract_text=lambda:'150249110403 20/Dec/2026 20/Dec/2027')]))
    with pytest.raises(ValueError,match='carátula'):
        parse(m.as_bytes())


def test_legacy_policy_status_is_not_a_delivery(tmp_path,monkeypatch):
    db,p,r,item=setup();prepare_files(tmp_path,item,monkeypatch);r.insurer_response='VIGENTE'
    assert process(db,item,tmp_path,Mock())==READY
    assert r.requested_modifications['aarco_previous_status']=='VIGENTE'
