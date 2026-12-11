"""Offline reimbursement extraction from local OCR geometry; no HTTP/AI clients."""
from __future__ import annotations
import io
import re
import unicodedata
from decimal import Decimal, InvalidOperation
from fastapi import HTTPException
from pypdf import PdfReader
from services import mesa_ocr, mesa_documents


def norm(text):
    return ' '.join(''.join(c for c in unicodedata.normalize('NFKD',text.casefold()) if not unicodedata.combining(c)).split())


def number(text):
    clean=text.strip().replace('$','').replace(' ','')
    if not re.fullmatch(r'-?(?:\d[\d,.]*|\.\d{2})',clean):return None
    if ',' in clean and '.' in clean:
        clean=clean.replace(',','') if clean.rfind('.')>clean.rfind(',') else clean.replace('.','').replace(',','.')
    elif ',' in clean:
        clean=clean.replace(',','.') if len(clean.rsplit(',',1)[1])==2 else clean.replace(',','')
    try:return str(Decimal(clean).quantize(Decimal('.01')))
    except InvalidOperation:return None


def cy(line):return line['y']+line['height']/2

def ev(page,line,label=None):
    return {'amount':number(line['text']),'page':page['page'],'quote': (label['text']+'\n' if label else '')+line['text']}


def right_value(page,label):
    candidates=[l for l in page['lines'] if l['x']>label['x']+label['width']*.75 and abs(cy(l)-cy(label))<.012 and number(l['text']) is not None]
    return ev(page,min(candidates,key=lambda l:abs(cy(l)-cy(label))),label) if candidates else None


def total(page,kind):
    target='total reclamado' if kind=='solicitud' else 'importe del pago'
    for line in page['lines']:
        if target not in norm(line['text']):continue
        embedded=re.search(r'(?:\$|:)\s*(-?[\d][\d,.]*)\s*$',line['text'])
        if embedded and number(embedded.group(1)) is not None:
            return {'amount':number(embedded.group(1)),'page':page['page'],'quote':line['text']}
        found=right_value(page,line)
        if found:return found
    return None


def settlement_rows(page):
    lines=page['lines']
    labels={}
    for key,label in [('claimed','reclamado'),('not_covered','no cubierto'),('paid','pagado')]:
        matches=[l for l in lines if norm(l['text']).strip(' :')==label]
        if len(matches)!=1:return []
        labels[key]=matches[0]
    if max(cy(l) for l in labels.values())-min(cy(l) for l in labels.values())>.035:return []
    ordered=[labels[k] for k in ('claimed','not_covered','paid')]
    if not ordered[0]['x']<ordered[1]['x']<ordered[2]['x']:return []
    start=max(cy(l) for l in ordered)
    endings=[l['y'] for l in lines if l['y']>start and norm(l['text']).strip(' :') in ('subtotales','observaciones')]
    if not endings:return []
    end=min(endings)
    centers=[l['x']+l['width']/2 for l in ordered]
    concept_end=ordered[0]['x']-.02
    bounds=[concept_end,(centers[0]+centers[1])/2,(centers[1]+centers[2])/2,1.0]
    body=[l for l in lines if start+.005<cy(l)<end and l.get('confidence',1)>=.4]
    concepts=sorted([l for l in body if l['x']<concept_end and number(l['text']) is None],key=cy)
    result=[]
    for line in concepts:
        values={}
        for i,key in enumerate(('claimed','not_covered','paid')):
            matches=[l for l in body if bounds[i]<=l['x']+l['width']/2<bounds[i+1] and abs(cy(l)-cy(line))<.011 and number(l['text']) is not None]
            values[key]=ev(page,matches[0],line) if len(matches)==1 else None
        if not any(values.values()):continue
        result.append({'concept':line['text'],'invoice':'','amount':None,'page':page['page'],'quote':line['text'],
                       'note':'Columnas del Desglose de Gastos. No representan una distribución del neto final.','breakdown':values})
    return result


def request_rows(page):
    text=norm(page['text'])
    if 'total reclamado' not in text or 'factura' not in text:return []
    result=[]
    for line in page['lines']:
        invoice=line['text'].strip()
        # Only isolated invoice-like values. Do not infer concepts from diagnoses.
        if not re.fullmatch(r'[A-Za-z0-9-]{4,60}',invoice) or not any(c.isdigit() for c in invoice):continue
        if invoice=='12345' and 'ejemplo' in text:continue
        candidates=[l for l in page['lines'] if l['x']>line['x']+line['width'] and 0<l['x']-line['x']<.22 and abs(cy(l)-cy(line))<.012 and ('$' in l['text'] or re.search(r'[.,]\d{2}$',l['text'])) and number(l['text']) is not None]
        if len(candidates)!=1:continue
        value=ev(page,candidates[0],line)
        if Decimal(value['amount'])<=0:continue
        result.append({**value,'concept':invoice,'invoice':invoice,'note':'Factura e importe leídos localmente. Concepto no identificado con certeza.'})
    return result


def extract(content,kind):
    if len(content)>25*1024*1024:raise HTTPException(413,'El documento supera 25 MB.')
    if content.startswith(b'%PDF-'):
        try:reader=PdfReader(io.BytesIO(content))
        except Exception:raise HTTPException(422,'No se pudo abrir el PDF.') from None
        if reader.is_encrypted or not 0<len(reader.pages)<=20:raise HTTPException(422,'Usa un PDF sin contraseña de hasta 20 páginas.')
        pages=mesa_documents._read_in_batches(content,reader)
    else:pages=mesa_ocr.read_pages(content)
    if any(p.get('error') for p in pages) or any('x' not in l for p in pages for l in p.get('lines',[])):
        raise HTTPException(422,'La lectura local no pudo completar las páginas y posiciones del documento.')
    full=norm('\n'.join(p['text'] for p in pages))
    if kind=='finiquito' and not ('finiquito' in full or 'importe del pago' in full):raise HTTPException(422,'No se reconoce un finiquito. Revisa el documento seleccionado.')
    if kind=='solicitud' and not ('solicitud' in full and ('reclamacion' in full or 'reembolso' in full)):
        raise HTTPException(422,'No se reconoce una solicitud de reembolso.')
    rows=[];totals=[]
    for page in pages:
        rows.extend(settlement_rows(page) if kind=='finiquito' else request_rows(page))
        value=total(page,kind)
        if value:totals.append(value)
    if len(totals)>1:raise HTTPException(422,'Hay varios totales. Separa los documentos de cada trámite para evitar mezclarlos.')
    warnings=['Extracción local por posición y etiquetas. Revisa cada evidencia contra el documento original.']
    if not rows:warnings.append('No se pudo identificar el detalle por concepto con certeza. No se inventaron renglones.')
    if not totals:warnings.append('No se pudo identificar el total con certeza.')
    # Identity is not guessed from nearby labels; show unresolved rather than infer.
    identity={'patient':'','policy':'','claim':''}
    if not rows and not totals:raise HTTPException(422,'El formato no pudo extraerse con certeza usando el lector local. Revisa la calidad o estructura del documento.')
    return {'kind':kind,'currency':'MXN' if re.search(r'\bmxn\b|\bm\.n\.',full) else None,'identity':identity,
            'items':rows,'total':totals[0] if totals else None,'warnings':warnings,'pages':pages}
