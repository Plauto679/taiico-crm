from datetime import date
from types import SimpleNamespace
from unittest.mock import patch
import asyncio

import pytest
from fastapi import HTTPException
from database import Client, Insurer, Policy, Product, Renewal, SuraRenewalStatus
from services import renovaciones, sura_emision
from services.sura_document_registry import with_documents
from services.renewal_portfolio_report import is_closed
from test_sura_emision import sessions, parse, line

STATUS = 'Cliente no tomará renovacion'


@pytest.mark.parametrize('insurer,source,branch', [('metlife','Metlife','VIDA'),('metlife','Metlife','GMM'),('aarco','AARCO_AXA','ALL'),('sura','SURA','ALL'),('sura','Promotoria SURA','ALL')])
def test_status_saves_in_shared_renewal_endpoint(sessions, insurer, source, branch):
    with sessions() as db:
        db.add(Insurer(id=insurer,name=insurer))
        db.add(Product(id='product',insurer_id=insurer,name='Test',branch=branch))
        db.add(Client(id='client',full_name='Test',responsible_user_id='usr_pamela'))
        db.add(Policy(id='policy',policy_number='123',client_id='client',insurer_id=insurer,
                      product_id='product',responsible_user_id='usr_pamela',effective_start_date=date(2026,1,1),
                      effective_end_date=date(2027,1,1),premium_amount=1,payment_frequency='annual'))
        db.commit()
    with patch.object(renovaciones,'SessionLocal',sessions),patch.object(renovaciones,'require_renewal_policy_access'):
        asyncio.run(renovaciones.update_renewal_status(source,branch,'123',STATUS,None,None,object()))
    with sessions() as db:
        assert db.query(Renewal).one().insurer_response == STATUS
        assert db.query(Policy).one().status == 'in_force'


def test_sura_status_persists_only_for_exact_term_and_checks_scope(sessions):
    policy = parse(line())['policies'][0]
    profile = SimpleNamespace(username='test@example.com')
    request = sura_emision.RenewalStatusRequest(status=STATUS,start_date=policy['start_date'],end_date=policy['end_date'])
    with patch.object(sura_emision,'SessionLocal',sessions),patch.object(sura_emision,'require_insurer_access'),patch.object(sura_emision,'allowed',return_value=True),patch.object(sura_emision,'applied_loads',return_value=[]),patch.object(sura_emision,'policies_from',return_value={policy['id']:policy}):
        assert sura_emision.update_renewal_status(policy['id'],request,profile)['status']==STATUS
        sura_emision.update_renewal_status(policy['id'],request,profile)
        with sessions() as db:
            assert db.query(SuraRenewalStatus).count()==1
            assert with_documents(db,{policy['id']:policy})[policy['id']]['statuses']==[STATUS]
            next_term={**policy,'start_date':'2027-01-01','end_date':'2028-01-01'}
            assert with_documents(db,{policy['id']:next_term})[policy['id']]['statuses']==policy['statuses']
        with patch.object(sura_emision,'allowed',return_value=False):
            with pytest.raises(HTTPException) as error:sura_emision.update_renewal_status(policy['id'],request,profile)
            assert error.value.status_code==404
        with pytest.raises(HTTPException) as error:
            sura_emision.update_renewal_status(policy['id'],request.model_copy(update={'end_date':date(2030,1,1)}),profile)
        assert error.value.status_code==409
        with pytest.raises(HTTPException) as error:
            sura_emision.update_renewal_status(policy['id'],request.model_copy(update={'status':'invalid'}),profile)
        assert error.value.status_code==422


def test_declined_not_pending_delivery():
    assert is_closed({'renewal_status':STATUS})


def test_sura_declined_blocks_delivery(sessions):
    from services.sura_delivery_eligibility import delivery_eligibility
    policy=parse(line())['policies'][0]
    with sessions() as db:
        db.add(SuraRenewalStatus(policy_id=policy['id'],start_date=policy['start_date'],end_date=policy['end_date'],status=STATUS,updated_by='test'))
        db.flush()
        with pytest.raises(ValueError,match='Cliente no tomará'):
            delivery_eligibility(db,SimpleNamespace(id=policy['id'],summary={**policy,'agent_codes':['007531'],'statuses':['Documentación de renovación recibida']},evidence={'sha256':'test','renewal_confirmation':{'kind':'renewal','sha256':'test','source':'test'}}))
