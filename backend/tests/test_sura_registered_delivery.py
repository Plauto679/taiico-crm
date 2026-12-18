from types import SimpleNamespace as NS
from unittest.mock import Mock
import json
import pytest
from jobs import send_sura_registered_renewals as job


def test_cancellation_never_prepared():
 with pytest.raises(ValueError,match='no habilitado'):
  job.prepare(Mock(),NS(summary={'statuses':['Cancelada']},evidence={}))


def test_durable_claim_and_status(monkeypatch,tmp_path):
 record=NS(summary={'statuses':[job.READY],'policy_key':'1 / 211 / 123'},evidence={'sha256':'hash'})
 class DB:
  def __enter__(self):return self
  def __exit__(self,*args):pass
  def query(self,*args):return NS(all=lambda:[record])
  def commit(self):pass
  def rollback(self):pass
 monkeypatch.setattr(job,'ROOT',tmp_path);monkeypatch.setattr(job,'SessionLocal',DB)
 monkeypatch.setattr(job,'renewal_smtp_settings',lambda:{})
 monkeypatch.setattr(job,'prepare',lambda db,r:{'key':'1-211-123|2026-11-27','policy':'1-211-123','recipients':['test@example.com'],'cc':['gilberto.gonzalez@taiico.com'],'target':'client','subject':'subject','body':'body','attachment':{}})
 def send(**kwargs):
  data=json.loads((tmp_path/'deliveries.json').read_text());assert next(iter(data.values()))['status']=='sending'
 sender=Mock(side_effect=send);monkeypatch.setattr(job,'send_email_smtp',sender)
 job.run(False);sender.assert_not_called()
 job.run(True);assert record.summary['statuses']==['Enviado al cliente']
 # Simulate DB status not committed after SMTP success: journal still prevents retry.
 record.summary['statuses']=[job.READY]
 job.run(True);assert sender.call_count==1


def test_uncertain_delivery_never_retries(monkeypatch,tmp_path):
 record=NS(summary={'statuses':[job.READY],'policy_key':'1 / 211 / 123'},evidence={'sha256':'hash'})
 class DB:
  def __enter__(self):return self
  def __exit__(self,*args):pass
  def query(self,*args):return NS(all=lambda:[record])
  def commit(self):pass
  def rollback(self):pass
 monkeypatch.setattr(job,'ROOT',tmp_path);monkeypatch.setattr(job,'SessionLocal',DB);monkeypatch.setattr(job,'renewal_smtp_settings',lambda:{})
 monkeypatch.setattr(job,'prepare',lambda db,r:{'key':'x','recipients':['test@example.com'],'cc':[],'target':'client','subject':'x','body':'x','attachment':{}})
 sender=Mock(side_effect=TimeoutError('timeout'));monkeypatch.setattr(job,'send_email_smtp',sender)
 job.run(True);job.run(True);assert sender.call_count==1
 assert json.loads((tmp_path/'deliveries.json').read_text())['x']['status']=='delivery_uncertain'


@pytest.mark.parametrize('confirmation',[{}, {'kind':'new_business','sha256':'hash','source':'manual'}, {'kind':'renewal','sha256':'other','source':'manual'}, {'kind':'renewal','sha256':'hash'}])
def test_unconfirmed_or_new_business_cannot_be_sent(confirmation):
 from services.sura_delivery_eligibility import delivery_eligibility,READY
 record=NS(summary={'statuses':[READY]},evidence={'sha256':'hash','renewal_confirmation':confirmation})
 db=Mock()
 with pytest.raises(ValueError,match='Confirmar que es renovación'):
  delivery_eligibility(db,record)
 db.get.assert_not_called()


def test_previous_term_must_start_last_year_and_end_at_renewal():
 from services.sura_delivery_eligibility import validate_previous_term
 from datetime import date
 today=date(2026,11,30)
 validate_previous_term({'previous_start_date':'2025-11-27','previous_end_date':'2026-11-27'},'2026-11-27',today)
 for previous in ({}, {'previous_start_date':'2026-11-27','previous_end_date':'2027-11-27'}, {'previous_start_date':'2025-11-26','previous_end_date':'2026-11-26'}):
  with pytest.raises(ValueError):validate_previous_term(previous,'2026-11-27',today)
 validate_previous_term({'previous_start_date':'2026-01-01','previous_end_date':'2027-01-01'},'2027-01-01',date(2027,1,1))


@pytest.mark.parametrize('codes', [[], ['009915'], ['007531', '009915'], ['']])
def test_registered_delivery_requires_exclusive_taiico_agent(codes):
    from services.sura_delivery_eligibility import delivery_eligibility, READY
    record = NS(summary={'statuses': [READY], 'agent_codes': codes},
                evidence={'sha256': 'hash', 'renewal_confirmation': {
                    'kind': 'renewal', 'sha256': 'hash', 'source': 'verified'}})
    db = Mock()
    with pytest.raises(ValueError, match='007531'):
        delivery_eligibility(db, record)
    db.get.assert_not_called()
