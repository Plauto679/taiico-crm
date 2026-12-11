import pytest
from services.mesa_claim_payload import parse_cfdi, invoice_links


def test_cfdi_keeps_concepts_and_exact_amounts_with_source():
    content=b'''<cfdi:Comprobante xmlns:cfdi="http://www.sat.gob.mx/cfd/4" Total="116.00" SubTotal="100.00" Moneda="MXN"><cfdi:Emisor Rfc="ABC010101AA1"/><cfdi:Receptor Rfc="AAAA010101AA1"/><cfdi:Conceptos><cfdi:Concepto Descripcion="Consulta" Cantidad="1" ValorUnitario="100.00" Importe="100.00"/></cfdi:Conceptos></cfdi:Comprobante>'''
    item=parse_cfdi(content,'xml-one')
    assert item['total']=='116.00'
    assert item['concepts'][0]['attributes']['Descripcion']=='Consulta'
    assert item['document_id']=='xml-one' and item['review_status']=='unconfirmed'
    assert item['sat_validation']=='not_performed'
    with pytest.raises(ValueError):parse_cfdi(b'<!DOCTYPE x><x/>','x')


def test_pairing_needs_uuid_not_equal_amounts():
    invoice={'document_id':'xml','uuid':'A1111111-1111-1111-1111-111111111111'}
    docs=[{'id':'pdf','extraction':{'pages':[{'page':2,'text':'116.00'}]}}]
    assert invoice_links([invoice],docs)[0]['status']=='pdf_match_not_established'
    docs[0]['extraction']['pages'][0]['text']=invoice['uuid']
    linked=invoice_links([invoice],docs)[0]
    assert linked['status']=='uuid_match_unverified' and linked['pdf_matches'][0]['page']==2
    assert not linked['amounts_reconciled']
