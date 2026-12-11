"""Evidence-backed reimbursement comparison; never changes claim/payment status."""
from __future__ import annotations
import hashlib
import json
import os
import re
import threading
import uuid
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from services import pendientes, mesa_ocr
from services.authorization import current_access_profile, require_module_access

router = APIRouter(prefix='/pendientes', tags=['pending-payments'])
_slots = threading.BoundedSemaphore(2)
ROOT = Path(__file__).resolve().parents[2] / '.runtime/pending-payments'

class Selection(BaseModel):
    solicitud_id: str = Field(min_length=1, max_length=200)
    finiquito_id: str = Field(min_length=1, max_length=200)
    folder_id: str = Field(min_length=1, max_length=200)


def context(source, source_row, profile, operation=False):
    service = pendientes.build_pending_drive_service()
    _, row = pendientes._get_pending_row(source, source_row, service)
    pendientes._ensure_row_access(row, profile, operation=operation)
    if source != 'siniestros' or row['summary'].get('Tipo de Trámite', '').strip().casefold() != 'reembolso':
        raise HTTPException(404, 'La relación de pagos solo está disponible para reembolsos.')
    return service, row


def documents(service, folder_id):
    if not folder_id:
        return []
    # Include nested files, but only inside the verified pending folder.
    queue = [folder_id]; seen = set(); result = []
    while queue:
        parent = queue.pop()
        if parent in seen: continue
        seen.add(parent)
        if len(seen) > 100:
            raise HTTPException(422, 'La carpeta contiene demasiadas subcarpetas para esta lectura.')
        token = None
        while True:
            response = service.files().list(q=f"'{parent}' in parents and trashed=false",
                fields='nextPageToken,files(id,name,mimeType,modifiedTime,version,size,webViewLink,parents)',
                pageSize=1000, pageToken=token, supportsAllDrives=True, includeItemsFromAllDrives=True).execute()
            for item in response.get('files', []):
                if item['mimeType'] == 'application/vnd.google-apps.folder': queue.append(item['id'])
                elif item['mimeType'] in {'application/pdf','image/jpeg','image/png'}: result.append(item)
            if len(result) > 500:
                raise HTTPException(422, 'La carpeta contiene demasiados archivos. Organiza los documentos del trámite.')
            token = response.get('nextPageToken')
            if not token: break
    return result


def state_path(folder_id):
    return ROOT / (hashlib.sha256(folder_id.encode()).hexdigest() + '.json')


def load_state(folder_id):
    if not folder_id: return None
    try: return json.loads(state_path(folder_id).read_text())
    except FileNotFoundError: return None


def save_state(folder_id, state):
    ROOT.mkdir(parents=True, exist_ok=True)
    temp = ROOT / (uuid.uuid4().hex + '.tmp')
    try:
        with temp.open('x') as stream:
            os.chmod(temp, 0o600)
            json.dump(state, stream, ensure_ascii=False, indent=2)
        previous=state_path(folder_id)
        if previous.exists():
            history=ROOT/'history'/previous.stem
            history.mkdir(parents=True,exist_ok=True)
            archived=history/(datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')+'-'+uuid.uuid4().hex+'.json')
            with archived.open('xb') as stream:
                os.chmod(archived,0o600)
                stream.write(previous.read_bytes())
        temp.replace(previous)
    finally:
        temp.unlink(missing_ok=True)


def fingerprint(doc):
    return [doc['id'], doc.get('modifiedTime'), doc.get('version'), doc.get('size')]


def normalized(value):
    return ' '.join(str(value or '').split()).casefold()


def amount(value):
    if value is None: return None
    if not isinstance(value, str) or not re.fullmatch(r'-?\d{1,12}(?:\.\d{1,2})?',value):
        raise ValueError('Importe no válido')
    return Decimal(value).quantize(Decimal('0.01'))


def has_amount(quote, value):
    if value is None: return True
    for token in re.findall(r'(?<!\w)-?\d[\d.,]*(?!\w)',quote):
        token=token.rstrip('.,')
        if ',' in token and '.' in token:
            token=token.replace(',','') if token.rfind('.')>token.rfind(',') else token.replace('.','').replace(',','.')
        elif ',' in token:
            token=token.replace(',','.') if len(token.rsplit(',',1)[1])==2 else token.replace(',','')
        try:
            if Decimal(token)==value:return True
        except InvalidOperation:pass
    return False


def validate_extraction(data, pages, expected):
    if not isinstance(data, dict) or data.get('kind') != expected:
        raise HTTPException(422, 'El documento no se reconoce como '+expected+'. Revisa la selección.')
    by_page={p['page']:p['text'] for p in pages}
    warnings=[str(w)[:500] for w in data.get('warnings',[]) if isinstance(w,str)][:20]
    def evidence(entry):
        if not isinstance(entry,dict): raise ValueError('Evidencia no válida')
        page=entry.get('page');quote=entry.get('quote','')
        if not isinstance(page,int) or not isinstance(quote,str) or len(quote.strip())<3:
            raise ValueError('La evidencia no coincide con el documento')
        source=normalized(by_page.get(page,''))
        if normalized(quote) not in source:
            fragments=[line.strip() for line in quote.splitlines() if line.strip()]
            if not fragments or any(normalized(line) not in source for line in fragments):
                raise ValueError('La evidencia no coincide con el documento')
            quote='\n[…]\n'.join(fragments)
        value=amount(entry.get('amount'))
        if not has_amount(quote,value):raise ValueError('Importe sin evidencia')
        return {'amount': str(value) if value is not None else None,'page':page,'quote':quote}
    rows=[]
    if not isinstance(data.get('items'),list) or len(data['items'])>200:raise ValueError('Detalle no válido')
    for item in data['items']:
        ev=evidence(item)
        concept=str(item.get('concept') or '').strip()[:500]
        invoice=str(item.get('invoice') or '').strip()[:150]
        if not concept or normalized(concept) not in normalized(by_page[ev['page']]):
            if invoice and normalized(invoice) in normalized(ev['quote']):
                concept=invoice
                warnings.append('Concepto no identificado con evidencia; se conserva únicamente la factura '+invoice+'.')
            else:raise ValueError('Concepto sin evidencia')
        if invoice and normalized(invoice) not in normalized(by_page[ev['page']]):raise ValueError('Factura sin evidencia')
        breakdown={}
        if expected == 'finiquito':
            for key in ('claimed','not_covered','paid'):
                entry=(item.get('breakdown') or {}).get(key)
                breakdown[key]=evidence(entry) if entry is not None else None
        if ev['amount'] is None and not invoice and not any(breakdown.values()):
            continue
        rows.append({**ev,'concept':concept,'invoice':invoice,'breakdown':breakdown,'note':str(item.get('note') or '')[:500]})
    total=evidence(data['total']) if data.get('total') is not None else None
    if expected == 'finiquito' and total and total['amount'] is not None:
        identified=sum((amount(r['amount']) or Decimal('0') for r in rows),Decimal('0'))
        if identified > amount(total['amount']):
            warnings.append('El desglose identificado supera el pago neto total: no se asignan importes netos por concepto ni se reparten deducciones globales.')
            for r in rows:
                r['note']='Importe del desglose: '+str(r['amount'])+'. No validado como neto por concepto.'
                r['amount']=None
    if not rows and not total:raise HTTPException(422,'No se identificaron importes con evidencia. Revisa la calidad y el contenido del documento.')
    currency=data.get('currency')
    if currency not in ('MXN','USD','EUR',None):currency=None
    return {'kind':expected,'currency':currency,'items':rows,'total':total,'warnings':warnings,
            'identity':{k:str(data.get('identity',{}).get(k) or '')[:200] for k in ('patient','policy','claim')}}


def extract(content, kind):
    from services import pending_payment_local
    result=pending_payment_local.extract(content,kind)
    validated=validate_extraction(result,result['pages'],kind)
    return {**validated,'used_ocr':True,'pages_read':len(result['pages']),'engine':'local-ocr-v1'}


def compare(request, settlement):
    warnings=list(request['warnings'])+list(settlement['warnings'])
    currencies_match=bool(request['currency'] and request['currency']==settlement['currency'])
    if not currencies_match:warnings.append('Moneda no identificada o diferente: no se calculan diferencias.')
    identity_conflict = False
    for k,label in [('policy','póliza'),('claim','folio'),('patient','nombre del asegurado')]:
        a=request['identity'][k];b=settlement['identity'][k]
        if a and b and (sorted(normalized(a).split())!=sorted(normalized(b).split()) if k=='patient' else normalized(a)!=normalized(b)):
            identity_conflict = True
            warnings.append('Los documentos muestran distinto '+label+': '+a+' / '+b+'. Verifica la identidad del trámite; no se calculan diferencias.')
        if not a or not b:warnings.append('Confirma que ambos documentos corresponden al mismo trámite: falta '+label+' en una lectura.')
    def breakdown(item):
        values=(item or {}).get('breakdown',{})
        return {f'settlement_{key}': (values.get(key) or {}).get('amount') for key in ('claimed','not_covered','paid')}
    def key(item):return ('factura',normalized(item['invoice'])) if item['invoice'] else ('concepto',normalized(item['concept']))
    left=Counter(key(i) for i in request['items']);right=Counter(key(i) for i in settlement['items'])
    index={key(i):i for i in settlement['items']};used=set();rows=[]
    for item in request['items']:
        k=key(item);match=index.get(k) if left[k]==1 and right[k]==1 else None
        if match:used.add(k)
        requested=amount(item['amount']);paid=amount(breakdown(match)['settlement_paid']) if match and match.get('breakdown') else amount(match['amount']) if match else None
        diff=requested-paid if requested is not None and paid is not None and currencies_match and not identity_conflict else None
        rows.append({**breakdown(match),'concept':match['concept'] if match else item['concept'],'request_concept':item['concept'],'invoice':item['invoice'],'claimed':item['amount'],'paid':match['amount'] if match else None,
            'difference':str(diff) if diff is not None else None,'status':'Comparar y revisar' if match else 'Sin correspondencia inequívoca en finiquito',
            'request_evidence':item,'settlement_evidence':match})
    for item in settlement['items']:
        if key(item) not in used:rows.append({**breakdown(item),'concept':item['concept'],'invoice':item['invoice'],'claimed':None,'paid':item['amount'],'difference':None,
            'status':'Sin correspondencia inequívoca en solicitud','request_evidence':None,'settlement_evidence':item})
    def total(doc):
        if doc['total'] and doc['total']['amount'] is not None:return doc['total']['amount']
        return None
    a=total(request);b=total(settlement)
    if a is None or b is None:warnings.append('Falta un total explícito verificable; no se sustituye por una suma parcial.')
    return {'rows':rows,'claimed_total':a,'paid_total':b,'difference_total':str(amount(a)-amount(b)) if a is not None and b is not None and currencies_match and not identity_conflict else None,
        'currency':request['currency'] if currencies_match else None,'warnings':list(dict.fromkeys(warnings)),
        'notice':'Borrador para revisión. Los importes pagados son los declarados en el finiquito; no acreditan el depósito bancario.'}


@router.get('/{source}/{source_row}/payment-relation')
def get_relation(source:str,source_row:int,profile=Depends(require_module_access('pendientes'))):
    service,row=context(source,source_row,profile)
    docs=documents(service,row.get('folder_id'));state=load_state(row.get('folder_id'))
    if state:
        current={d['id']:fingerprint(d) for d in docs}
        state['stale']=state.get('version') != 3 or any(current.get(d['id'])!=d['fingerprint'] for d in state['documents'].values())
    return {'folder_id':row.get('folder_id'),'documents':docs,'analysis':state,'ocr_ready':mesa_ocr.available(),
            'analysis_ready':mesa_ocr.available()}


@router.post('/{source}/{source_row}/payment-relation')
def analyze_relation(source:str,source_row:int,selection:Selection,profile=Depends(require_module_access('pendientes',operation=True))):
    if not _slots.acquire(blocking=False):raise HTTPException(429,'Hay análisis en curso. Intenta en un momento.')
    try:
        service,row=context(source,source_row,profile,True)
        if not row.get('folder_id') or row['folder_id']!=selection.folder_id:raise HTTPException(409,'El pendiente cambió. Recarga su detalle.')
        if selection.solicitud_id==selection.finiquito_id:raise HTTPException(422,'Selecciona dos documentos distintos.')
        docs={d['id']:d for d in documents(service,row['folder_id'])};extracted={};snapshots={}
        for kind,file_id in [('solicitud',selection.solicitud_id),('finiquito',selection.finiquito_id)]:
            if file_id not in docs:raise HTTPException(404,'El documento no pertenece al expediente de este pendiente.')
            meta=docs[file_id]
            if int(meta.get('size',0))>pendientes.MAX_DOCUMENT_BYTES:raise HTTPException(413,'El documento supera 25 MB.')
            content=service.files().get_media(fileId=file_id,supportsAllDrives=True).execute()
            if len(content)>pendientes.MAX_DOCUMENT_BYTES:raise HTTPException(413,'El documento supera 25 MB.')
            extracted[kind]=extract(content,kind)
            snapshots[kind]={'id':file_id,'name':meta['name'],'url':meta.get('webViewLink'),'fingerprint':fingerprint(meta),'sha256':hashlib.sha256(content).hexdigest()}
        comparison=compare(extracted['solicitud'],extracted['finiquito'])
        current={d['id']:fingerprint(d) for d in documents(service,row['folder_id'])}
        if any(current.get(d['id'])!=d['fingerprint'] for d in snapshots.values()):raise HTTPException(409,'Los documentos cambiaron durante la lectura. Repite el análisis.')
        # Recheck row identity/access after potentially slow OCR; row numbers can shift.
        _,latest=context(source,source_row,profile,True)
        if latest.get('folder_id')!=row['folder_id']:raise HTTPException(409,'El pendiente cambió durante la lectura. Recarga su detalle.')
        state={'version':3,'engine':'local-ocr-v1','generated_at':datetime.now(timezone.utc).isoformat(),'generated_by':profile.username,'documents':snapshots,'extractions':extracted,'comparison':comparison,'stale':False}
        save_state(row['folder_id'],state)
        return state
    finally:_slots.release()
