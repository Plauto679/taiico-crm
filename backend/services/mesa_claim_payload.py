"""Structured reimbursement evidence for one explicit submission, never a whole folder."""
import hashlib
import re
import xml.etree.ElementTree as ET


def parse_cfdi(content, document_id):
    if len(content) > 1024 * 1024 or b'<!' in content or b'\x00' in content:
        raise ValueError('XML no permitido')
    root = ET.fromstring(content)
    if root.tag not in {'{http://www.sat.gob.mx/cfd/4}Comprobante', '{http://www.sat.gob.mx/cfd/3}Comprobante'}:
        raise ValueError('Se requiere CFDI')
    ns=root.tag.split('}')[0]+'}'
    def attributes(tag):
        node=root.find(ns+tag)
        return dict(node.attrib) if node is not None else None
    stamp=root.find('.//{http://www.sat.gob.mx/TimbreFiscalDigital}TimbreFiscalDigital')
    # Preserve tax nodes and exact decimals as strings, including per-concept taxes.
    def tree(node):
        return {'element':node.tag,'attributes':dict(node.attrib),'children':[tree(c) for c in node]}
    concepts=root.find(ns+'Conceptos')
    return {'document_id':document_id,'sha256':hashlib.sha256(content).hexdigest(),
            'provenance':{'method':'xml_parser','path':root.tag},'review_status':'unconfirmed',
            'uuid':stamp.get('UUID') if stamp is not None else None,
            'issued_at':root.get('Fecha'),'currency':root.get('Moneda'),
            'subtotal':root.get('SubTotal'),'discount':root.get('Descuento'),'total':root.get('Total'),
            'payment_method':root.get('MetodoPago'),'payment_form':root.get('FormaPago'),
            'issuer':attributes('Emisor'),'recipient':attributes('Receptor'),
            'concepts':[tree(c) for c in concepts] if concepts is not None else [],
            'taxes':tree(root.find(ns+'Impuestos')) if root.find(ns+'Impuestos') is not None else None,
            'attributes':dict(root.attrib),'sat_validation':'not_performed'}


def invoice_links(invoices, pdf_documents):
    """Match UUID evidence only; no filename or amount-only joins."""
    result=[]
    for invoice in invoices:
        matches=[]
        if invoice.get('uuid'):
            uuid=invoice['uuid'].upper()
            for doc in pdf_documents:
                for page in doc.get('extraction',{}).get('pages',[]):
                    if re.search(r'(?<![A-Z0-9])'+re.escape(uuid)+r'(?![A-Z0-9])',page['text'].upper()):
                        matches.append({'document_id':doc['id'],'page':page['page'],'uuid':uuid})
        ids={m['document_id'] for m in matches}
        result.append({'xml_document_id':invoice['document_id'],'uuid':invoice['uuid'],
                       'pdf_matches':matches,'status':'uuid_match_unverified' if len(ids)==1 else 'ambiguous' if len(ids)>1 else 'pdf_match_not_established',
                       'amounts_reconciled':False})
    return result
