from copy import deepcopy
from unittest.mock import Mock, patch
import pytest
from fastapi import HTTPException
from services import pending_payments as p


def doc(kind, items=None, total='100.00'):
    return dict(kind=kind,currency='MXN',identity=dict(patient='Cliente',policy='123',claim='abc'),warnings=[],items=items or [],total={'amount':total,'page':1,'quote':'Total '+str(total)})


def item(invoice='A1', value='100.00', concept='Consulta'):
    return dict(invoice=invoice,amount=value,concept=concept,page=1,quote=f'{concept} {invoice} {value}',note='')


def test_exact_invoice_comparison_and_missing_is_not_zero():
    result=p.compare(doc('solicitud',[item(),item('A2')], '200.00'), doc('finiquito',[item(value='80.00')],'80.00'))
    assert result['rows'][0]['difference']=='20.00'
    assert result['rows'][1]['paid'] is None
    assert result['rows'][1]['difference'] is None
    assert result['difference_total']=='120.00'


def test_duplicate_invoices_are_not_guessed():
    result=p.compare(doc('solicitud',[item(),item()]),doc('finiquito',[item()]))
    assert all(r['difference'] is None for r in result['rows'])


def test_currency_and_identity_conflicts_suppress_differences():
    a=doc('solicitud',[item()]);b=doc('finiquito',[item(value='80.00')])
    b['identity']['policy']='999'
    result=p.compare(a,b)
    assert result['difference_total'] is None
    assert 'distinto póliza' in ' '.join(result['warnings'])
    b['identity']=a['identity'];b['currency']='USD'
    assert p.compare(a,b)['difference_total'] is None


def test_missing_total_never_becomes_partial_sum():
    a=doc('solicitud',[item()]);a['total']=None
    assert p.compare(a,doc('finiquito'))['claimed_total'] is None


def test_extracted_amount_requires_literal_page_evidence():
    data=doc('solicitud',[item()]);pages=[{'page':1,'text':'Consulta A1 100.00 Total 100.00'}]
    assert p.validate_extraction(data,pages,'solicitud')['items'][0]['amount']=='100.00'
    data['items'][0]['amount']='999.00'
    with pytest.raises(ValueError):p.validate_extraction(data,pages,'solicitud')
    data['items'][0]=item();data['items'][0]['quote']='Inventado A1 100.00'
    with pytest.raises(ValueError):p.validate_extraction(data,pages,'solicitud')


def test_wrong_document_type_rejected():
    with pytest.raises(HTTPException):p.validate_extraction(doc('finiquito'),[],'solicitud')


def test_state_is_folder_bound_and_atomic(tmp_path,monkeypatch):
    monkeypatch.setattr(p,'ROOT',tmp_path)
    p.save_state('folderA',{'test':1})
    assert p.load_state('folderA')=={'test':1}
    assert p.load_state('folderB') is None
    assert p.state_path('../outside').parent==tmp_path


def test_document_outside_case_and_changed_row_rejected():
    profile=Mock(username='operator')
    selection=p.Selection(solicitud_id='a',finiquito_id='b',folder_id='f')
    with patch.object(p,'context',return_value=(Mock(),{'folder_id':'other'})):
        with pytest.raises(HTTPException) as e:p.analyze_relation('siniestros',1,selection,profile)
        assert e.value.status_code==409
    with patch.object(p,'context',return_value=(Mock(),{'folder_id':'f'})),patch.object(p,'documents',return_value=[]),patch.object(p,'extract') as extract:
        with pytest.raises(HTTPException) as e:p.analyze_relation('siniestros',1,selection,profile)
        assert e.value.status_code==404;extract.assert_not_called()


def test_non_reimbursement_and_unauthorized_scope():
    row={'summary':{'Tipo de Trámite':'Cirugía Programada'}}
    with patch.object(p.pendientes,'build_pending_drive_service'),patch.object(p.pendientes,'_get_pending_row',return_value=(None,row)),patch.object(p.pendientes,'_ensure_row_access') as access:
        with pytest.raises(HTTPException) as e:p.context('siniestros',1,Mock())
        assert e.value.status_code==404;access.assert_called_once()
    with patch.object(p.pendientes,'build_pending_drive_service'),patch.object(p.pendientes,'_get_pending_row',return_value=(None,row)),patch.object(p.pendientes,'_ensure_row_access',side_effect=HTTPException(404,'scope')):
        with pytest.raises(HTTPException):p.context('siniestros',1,Mock())


def test_local_extraction_has_no_http_fallback():
    from services import pending_payment_local
    with patch.object(pending_payment_local,'extract',side_effect=HTTPException(422,'Formato no reconocido')), patch('httpx.Client.post',side_effect=AssertionError('No network')):
        with pytest.raises(HTTPException) as e:p.extract(b'doc','solicitud')
        assert e.value.status_code==422



def test_saved_result_flags_replaced_documents(monkeypatch):
    row={'folder_id':'f'}
    docs=[{'id':'a','modifiedTime':'new','version':'2','size':'100'}]
    state={'documents':{'solicitud':{'id':'a','fingerprint':['a','old','1','100']}}}
    with patch.object(p,'context',return_value=(Mock(),row)),patch.object(p,'documents',return_value=docs),patch.object(p,'load_state',return_value=state):
        assert p.get_relation('siniestros',1,Mock())['analysis']['stale'] is True


def test_same_document_cannot_be_used_for_both_roles():
    with patch.object(p,'context',return_value=(Mock(),{'folder_id':'f'})):
        with pytest.raises(HTTPException) as e:
            p.analyze_relation('siniestros',1,p.Selection(folder_id='f',solicitud_id='a',finiquito_id='a'),Mock())
        assert e.value.status_code==422


def test_operating_permission_enforced_before_analysis():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from services.authorization import current_access_profile
    app=FastAPI();app.include_router(p.router)
    user=Mock();user.can_read.return_value=True;user.can_operate.return_value=False
    app.dependency_overrides[current_access_profile]=lambda:user
    with patch.object(p,'context') as context:
        response=TestClient(app).post('/pendientes/siniestros/1/payment-relation',json={'folder_id':'f','solicitud_id':'a','finiquito_id':'b'})
        assert response.status_code==403
        context.assert_not_called()


def test_global_deductions_not_reported_as_net_per_line():
    data=doc('finiquito',[item(value='100.00')],'90.00')
    result=p.validate_extraction(data,[{'page':1,'text':'Consulta A1 100.00 Total 90.00'}],'finiquito')
    assert result['total']['amount']=='90.00'
    assert result['items'][0]['amount'] is None
    assert result['warnings']


def test_fragmented_ocr_evidence_and_reordered_name():
    data=doc('finiquito',[], '90.00');data['total']['quote']='Total\n90.00'
    result=p.validate_extraction(data,[{'page':1,'text':'Total\nOtros campos\n90.00'}],'finiquito')
    assert '[…]' in result['total']['quote']
    a=doc('solicitud');b=doc('finiquito')
    a['identity']['patient']='Nombre Apellido';b['identity']['patient']='Apellido Nombre'
    assert p.compare(a,b)['difference_total']=='0.00'


def test_expense_breakdown_survives_global_deductions():
    raw=doc('finiquito',[dict(item(value='100.00'),breakdown={'claimed':{'amount':'120.00','page':1,'quote':'120.00'},'not_covered':{'amount':'20.00','page':1,'quote':'20.00'},'paid':{'amount':'100.00','page':1,'quote':'100.00'}})],'90.00')
    result=p.validate_extraction(raw,[{'page':1,'text':'Consulta A1 100.00 120.00 20.00 Total 90.00'}],'finiquito')
    assert result['items'][0]['amount'] is None
    assert result['items'][0]['breakdown']['paid']['amount']=='100.00'
    comparison=p.compare(doc('solicitud'),result)
    assert comparison['rows'][0]['settlement_claimed']=='120.00'
    assert comparison['rows'][0]['settlement_not_covered']=='20.00'
    assert comparison['rows'][0]['settlement_paid']=='100.00'
