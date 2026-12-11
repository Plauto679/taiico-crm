from types import SimpleNamespace as NS
from database import SuraRenewalStatus
from services.sura_document_registry import with_documents
from jobs.register_sura_documents import inspect_document
import pytest


def test_cancellation_exact_record_only():
    class DB:
        def query(self,_):return NS(all=lambda:[] if _ is SuraRenewalStatus else [NS(id='cancel',summary={'statuses':['Cancelada'],'policy_key':'1 / 211 / 123'})])
    original={'other':{'statuses':['VIGENTE']},'cancel':{'statuses':['VIGENTE']}}
    result=with_documents(DB(),original)
    assert result['cancel']['statuses']==['Cancelada']
    assert result['other']['statuses']==['VIGENTE']
    assert original['cancel']['statuses']==['VIGENTE']

@pytest.mark.parametrize('phrase,expected',[('SE CANCELA LA PÓLIZA A SOLICITUD DEL CLIENTE','Cancelada'),('SE MODIFICA DOMICILIO','Endoso')])
def test_endorsement_type(monkeypatch,phrase,expected):
    text='Este endoso debe adherirse\n1 211 123 / 0\nCLIENTE PRUEBA\n01/01/2026\n01/01/2027\n'+phrase
    monkeypatch.setattr('jobs.register_sura_documents.PdfReader',lambda _:NS(pages=[NS(extract_text=lambda:text)]))
    row={'poliza_sura':'1-211-123','contratante_sura':'CLIENTE PRUEBA','inicio_sura':'2026-01-01','fin_sura':'2027-01-01'}
    assert inspect_document('fake',row)==(expected,None)
    with pytest.raises(ValueError):inspect_document('fake',{**row,'poliza_sura':'1-211-124'})


def test_delivery_history_preserves_cancellation_and_exposes_audit():
    delivery={'status':'sent','sent_at':'2026-11-27T09:25:00+00:00','recipients':['client@example.com'],'target':'client'}
    class DB:
        def query(self,_):
            return NS(all=lambda:[] if _ is SuraRenewalStatus else [NS(id='sent',summary={'statuses':['Enviado al cliente']},evidence={'delivery':delivery}),
                                  NS(id='cancelled',summary={'statuses':['Cancelada']},evidence={'delivery':delivery})])
    rows=with_documents(DB(),{})
    assert rows['sent']['statuses']==['Enviada automáticamente al cliente']
    assert rows['sent']['sent_to']==['client@example.com']
    assert rows['cancelled']['statuses']==['Cancelada']
    assert rows['cancelled']['sent_at']==delivery['sent_at']


def test_pdf_redownload_requires_same_nonempty_text_on_every_page(monkeypatch):
    from jobs import register_sura_documents as job
    documents={'original':['Policy 123\nAmount 100'], 'redownload':['Policy 123 Amount 100'], 'changed':['Policy 123 Amount 200'], 'blank':[''], 'extra':['Policy 123 Amount 100','extra']}
    monkeypatch.setattr(job,'PdfReader',lambda p:NS(pages=[NS(extract_text=lambda t=t:t) for t in documents[p]]))
    assert job.same_document_text('original','redownload')
    assert not job.same_document_text('original','changed')
    assert not job.same_document_text('original','extra')
    assert not job.same_document_text('blank','blank')


def test_pending_reason_is_recomputed_and_does_not_change_stored_status(monkeypatch):
    from services import sura_delivery_eligibility as eligibility
    record=NS(id='pending',summary={'statuses':[eligibility.READY]},evidence={})
    class DB:
        def query(self,_):return NS(all=lambda:[] if _ is SuraRenewalStatus else [record])
    def missing(db,record):raise ValueError('Falta correo del cliente o el registrado no es válido')
    monkeypatch.setattr(eligibility,'delivery_eligibility',missing)
    row=with_documents(DB(),{})['pending']
    assert row['statuses']==['Pendiente de envío']
    assert row['pending_reason'].startswith('Falta correo del cliente')
    assert record.summary['statuses']==[eligibility.READY]
    monkeypatch.setattr(eligibility,'delivery_eligibility',lambda db,r:None)
    assert with_documents(DB(),{})['pending']['pending_reason']=='Programada para el próximo envío diario'


def test_new_business_keeps_send_audit_without_becoming_renewal():
 record=NS(id='new',summary={'statuses':['Enviado al cliente']},evidence={'renewal_confirmation':{'kind':'new_business'},'delivery':{'status':'sent','sent_at':'2026-11-30T14:00:00+00:00','recipients':['test@example.com']}})
 class DB:
  def query(self,_):return NS(all=lambda:[] if _ is SuraRenewalStatus else [record])
 row=with_documents(DB(),{})['new']
 assert row['statuses']==['Emisión nueva — gestión manual']
 assert row['sent_to']==['test@example.com']
 assert row['operation_type']=='new_business'
