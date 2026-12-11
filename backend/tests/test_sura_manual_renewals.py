from dataclasses import replace
from datetime import date
import pytest
from fastapi import HTTPException
from database import SuraDocumentRecord, SuraPolicyClient, SuraRenewalStatus, Client, Policy, Insurer, Product, Prospector, PolicyProspectorAssignment
from services import renewal_mail_drafts as service, sura_emision
from test_renewal_mail_drafts import setup, PROFILE, edited
from test_sura_emision import parse, line


@pytest.fixture
def sura(setup, monkeypatch):
    factory,smtp,client,app=setup
    row=parse(line(start=date(2026,1,1),end=date(2027,1,1)))['policies'][0]
    with factory() as db:
        folder=db.get(Policy,'p').document_link
        row.update(document_folder_url=folder,source={'filename':'test.xlsx','sha256':'test','loaded_at':''})
        db.add(SuraDocumentRecord(id=row['id'],summary=row,evidence={}))
        db.add(SuraPolicyClient(policy_id=row['id'],client_id='c',source_names=row['contractors'],agent_codes=['123']))
        db.add(Insurer(id='sura',name='SURA'))
        db.add(Product(id='sura-product',insurer_id='sura',name='Test',branch='Test'))
        db.add(Policy(id='sura-policy',policy_number=row['policy_key'].replace(' / ','-'),client_id='c',insurer_id='sura',product_id='sura-product',responsible_user_id='u',effective_start_date=date(2026,1,1),effective_end_date=date(2027,1,1),premium_amount=1,payment_frequency='annual'))
        db.add(Prospector(id='prospector',name='Prospectador de prueba',normalized_name='prospectador de prueba',email='prospector@example.com',created_by='test',is_active=True))
        db.flush()
        db.add(PolicyProspectorAssignment(policy_id='sura-policy',prospector_id='prospector',created_by='test',commission_rate=10,effective_from=date(2026,1,1),is_active=True))
        db.commit()
    monkeypatch.setattr(sura_emision,'SessionLocal',factory)
    return factory,smtp,row


def request(row, **changes):
    return service.PrepareMail(**dict(dict(insurer='SURA',type='ALL',policy_number=row['policy_key'],sura_policy_id=row['id'],start_date=row['start_date'],end_date=row['end_date'],target='client'),**changes))


@pytest.mark.parametrize('target,status',[('client','Enviada Manual'),('prospector','Enviado al prospectador')])
def test_shared_composer_sends_sura_and_records_exact_term_once(sura,target,status):
    factory,smtp,row=sura
    draft=service.prepare(request(row,target=target),PROFILE)
    smtp.assert_not_called()
    assert draft['policy_number']==row['policy_key']
    assert all('Comisiones' not in a['name'] for a in draft['attachments'])
    assert draft['to']==(['client@example.com'] if target=='client' else ['prospector@example.com'])
    payload=edited(draft,prospector_id='prospector' if target=='prospector' else None)
    result=service.send(draft['id'],payload,PROFILE)
    service.send(draft['id'],payload,PROFILE)
    assert smtp.call_count==1
    assert result['actual_recipients']==['edited@example.com']
    with factory() as db:
        saved=db.get(SuraRenewalStatus,(row['id'],row['start_date'],row['end_date']))
        assert saved.status==status
        assert db.get(SuraDocumentRecord,row['id']).evidence['manual_delivery']['recipients']==['edited@example.com']


def test_sura_email_edit_checks_client_and_is_independent_of_status(sura):
    factory,_,row=sura
    update=sura_emision.RenewalStatusRequest(email='new@example.com',client_id='c',start_date=row['start_date'],end_date=row['end_date'])
    sura_emision.update_renewal_status(row['id'],update,PROFILE)
    with factory() as db:
        assert db.get(Client,'c').email=='new@example.com'
        assert db.query(SuraRenewalStatus).count()==0
    with pytest.raises(HTTPException) as error:
        sura_emision.update_renewal_status(row['id'],update.model_copy(update={'client_id':'other'}),PROFILE)
    assert error.value.status_code==409


def test_draft_rejects_changed_term_or_client_and_unassigned_insurer(sura):
    factory,smtp,row=sura
    with pytest.raises(HTTPException) as error:
        service.prepare(request(row),replace(PROFILE,aseguradoras=('METLIFE',)))
    assert error.value.status_code==403
    draft=service.prepare(request(row),PROFILE)
    with factory() as db:
        record=db.get(SuraDocumentRecord,row['id'])
        record.summary={**record.summary,'end_date':'2028-01-01'}
        db.commit()
    with pytest.raises(HTTPException) as error:service.send(draft['id'],edited(draft),PROFILE)
    assert error.value.status_code==409
    smtp.assert_not_called()
