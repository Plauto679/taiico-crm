"""Verified copies only. No links or destinations supplied by a caller."""
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import re
import unicodedata
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
import httpx
from pydantic import BaseModel, ConfigDict, StrictBool
from pypdf import PdfReader

from database import AIRun, ContactCase, ContactEvent, Policy, SessionLocal
from services import contact_cases as cases, contact_scope as scope, contact_whatsapp as wa
from services import ai_observation as obs, renewal_mail_drafts as drafts
from services.authorization import current_access_profile
from services.renewal_documents import customer_renewal_attachments

router=APIRouter(prefix='/contact-cases',tags=['Autoservicio de pólizas'])
MX=ZoneInfo('America/Mexico_City')


def enabled(c):
    return bool(c['enabled'] and wa.channel.enabled('WHATSAPP_POLICY_SELF_SERVICE') and not wa.missing(c))


def check(ok,reason):
    if not ok:
        raise HTTPException(409,reason)


def normalized(text):
    return ' '.join(re.findall('[A-Z0-9]+',unicodedata.normalize('NFKD',str(text)).encode('ascii','ignore').decode().upper()))


def holder(policy,branch):
    rows,issues=scope.PARSERS[branch](scope.METLIFE_PATHS['RENOVACIONES_'+branch])
    found=[r.normalized_payload for r in rows if r.normalized_payload.get('policy_number')==policy.policy_number]
    check(len(found)==1 and not any(i.get('severity')=='critical' for i in issues),
          'La base de la aseguradora no identifica una póliza única.')
    src=found[0]
    rfc=scope.normalize_rfc(policy.client.rfc)
    check(re.fullmatch(r'[A-ZÑ&]{3,4}[0-9]{6}[A-Z0-9]{3}',rfc) and rfc not in ('XAXX010101000','XEXX010101000')
          and rfc==scope.normalize_rfc(src.get('rfc')) and normalized(policy.client.full_name)
          and normalized(src.get('client_name') or '')==normalized(policy.client.full_name),
          'Revisar el nombre y RFC del contratante en la aseguradora.')
    check(str(src.get('effective_start_date'))==str(policy.effective_start_date)
          and str(src.get('renewal_deadline'))==str(policy.effective_end_date),
          'La vigencia difiere de la registrada por la aseguradora.')
    status=str(src.get('policy_status_source') or '').strip().upper()
    check(status in ('I: INFORCE','VIGENTE','INFORCE','IN FORCE'),
          'La aseguradora no confirma la vigencia con un estado reconocido.')
    return rfc


def document(policy,rfc):
    link=str(policy.document_link or '').strip()
    check(link.startswith('https://') and drafts.renewal.drive_file_id_from_url(link),
          'Falta un expediente de Drive verificable.')
    files,_=drafts.documents(link)
    candidates=[]
    for f in customer_renewal_attachments(files):
        name=normalized(f['name'])
        if not f['name'].lower().endswith('.pdf') or not re.search(r'\b(?:POLIZA|CARATULA)\b',name):
            continue
        if re.search(r'\b(?:AGENTE|COMISION|RECIBO|FACTURA|COTIZACION|ENDOSO|BORRADOR|INTERNO)\b',name):
            continue
        pdf=f['content']
        if not pdf.startswith(b'%PDF-'):
            continue
        reader=PdfReader(io.BytesIO(pdf))
        if reader.is_encrypted or not 1<=len(reader.pages)<=200:
            continue
        text=normalized(reader.pages[0].extract_text())
        if (re.search(r'\b'+re.escape(policy.policy_number)+r'\b',text) and 'CONTRATANTE' in text
                and (rfc in text or normalized(policy.client.full_name) in text)):
            candidates.append(pdf)
    check(len(candidates)==1,'Se requiere un solo PDF de póliza con número y contratante verificables.')
    return candidates[0]


def inspect_case(db,profile,case,c):
    cases.guard(profile,True)
    check(profile.username==c['scope_user'] and profile.can_operate('renovaciones') and obs.permitted(profile),
          'Se requiere el responsable autorizado de la línea y acceso a Renovaciones.')
    task=case.task
    meta=task.metadata_json
    check(case.intent=='enviar_poliza' and case.active_key and task.status=='pending'
          and meta['owner']==profile.username and not meta.get('reference'),
          'Este pendiente requiere atención manual.')
    check(not any(h.get('policy_attempt') for h in meta['history']),
          'Este pendiente ya tiene un intento de entrega. Revisar en Meta antes de continuar.')
    last=meta['history'][-1]
    event=db.get(ContactEvent,meta['events'][-1])
    check(event and event.source=='WhatsApp' and event.username==profile.username
          and event.client_id==case.client_id and event.policy_number==case.policy_number
          and event.branch==meta['branch'],'Se necesita la solicitud de WhatsApp original.')
    data=wa.decode(event)
    number=data['sender'].lstrip('+')
    check(data['direction']=='Entrante' and data.get('kind')=='text' and data.get('line')==c['phone_id']
          and wa.allowed_test(c,number),'Revisar la línea de origen y el remitente.')
    item=wa.resolve(db,profile,number,data['notes'])
    check(item and item['client_id']==case.client_id and item['policy']==case.policy_number
          and item['branch']==event.branch,'El teléfono o la póliza ya no coinciden con el expediente.')
    policy=cases.term(db,item)
    today=datetime.now(MX).date()
    check(policy.status=='in_force' and policy.effective_start_date and policy.effective_end_date
          and policy.effective_start_date<=today<policy.effective_end_date,
          'La póliza está fuera de vigencia. Se conserva el pendiente para atención manual.')
    check(timedelta(0)<=datetime.utcnow()-event.occurred_at<timedelta(hours=24),
          'La ventana de WhatsApp ha vencido.')
    check(last.get('automatic') and last.get('event_id')==event.id and last.get('run_id'),
          'El pendiente cambió o no proviene de una solicitud automática.')
    run=db.get(AIRun,last['run_id'])
    cfg=obs.latest(db)
    check(cfg and cfg.username==profile.username and cfg.settings.get('mode')=='acciones'
          and 'enviar_poliza' in cfg.settings.get('automatic_intents',[]) and run and run.state=='listo'
          and not run.historical and not run.feedback and run.source_ids==[event.id]
          and not run.result.get('review') and len(run.result['suggestions'])==1
          and run.result['suggestions'][0]['intent']=='enviar_poliza'
          and run.result['suggestions'][0]['operation'] in ('crear','actualizar'),
          'La solicitud precisa revisión humana.')
    check(re.fullmatch(r'(?:HOLA )?(?:POR FAVOR )?(?:SOLICITO|ENVIAME|MANDAME|ME PUEDES (?:ENVIAR|MANDAR)) (?:UNA |LA )?(?:COPIA DE )?MI POLIZA (?:GMM |VIDA )?'
          +re.escape(case.policy_number)+r'(?: POR WHATSAPP)?(?: POR FAVOR)?',normalized(data['notes'])),
          'La petición de la copia debe ser directa y sin otras instrucciones.')
    drafts.renewal.require_renewal_policy_access(profile,policy,event.branch)
    rfc=holder(policy,event.branch)
    pdf=document(policy,rfc)
    binding=wa.digest(json.dumps([c['phone_id'],case.client_id,policy.id,case.policy_number,event.branch,
        str(policy.effective_start_date),str(policy.effective_end_date),rfc,policy.client.full_name,
        wa.identity(number),hashlib.sha256(pdf).hexdigest(),profile.username]))
    return event,number,binding,pdf


class Approval(BaseModel):
    model_config=ConfigDict(extra='forbid')
    revision:int
    binding:str
    verified:StrictBool


def inspect_safe(db,profile,case,c):
    try:
        return inspect_case(db,profile,case,c)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(409,'No se pudo validar el expediente. Revisión manual requerida.')


@router.get('/{task_id}/self-service')
def preview(task_id:str,revision:int,download:str='',profile=Depends(current_access_profile)):
    with SessionLocal() as db:
        case,_=cases.require_case(db,profile,task_id,revision)
        c=wa.config()
        event,number,binding,pdf=inspect_safe(db,profile,case,c)
        if download:
            check(download==binding,'El documento cambió. Repite la revisión.')
            return Response(pdf,media_type='application/pdf',headers={'Cache-Control':'no-store',
                'Content-Disposition':'attachment; filename="poliza.pdf"'})
        return dict(binding=binding,enabled=enabled(c),ending=number[-4:])


@router.post('/{task_id}/self-service')
def approve(task_id:str,payload:Approval,profile=Depends(current_access_profile)):
    with cases.LOCK, SessionLocal() as db:
        case,_=cases.require_case(db,profile,task_id,payload.revision)
        c=wa.config()
        check(enabled(c) and payload.verified,'Envíos desactivados o verificación incompleta.')
        event,number,binding,pdf=inspect_safe(db,profile,case,c)
        check(binding==payload.binding,'Cambió el destinatario o el documento. Repite la validación.')
        grant=dict(binding=binding,until=(datetime.utcnow()+timedelta(hours=24)).isoformat())
        cases.record(db,case,cases.action(profile.username,'Contratante validado por vía independiente y PDF revisado',
                     verification=True,event_id=event.id,automatic=True,run_id=case.task.metadata_json['history'][-1]['run_id']),
                     policy_grant=grant)
        cases.commit(db)
    return {'ok':True}


class Revoke(BaseModel):
    revision:int


@router.post('/{task_id}/self-service/revoke')
def revoke(task_id:str,payload:Revoke,profile=Depends(current_access_profile)):
    with cases.LOCK,SessionLocal() as db:
        case,_=cases.require_case(db,profile,task_id,payload.revision)
        check(case.task.metadata_json.get('policy_grant') and case.task.metadata_json['owner']==profile.username,
              'No hay una validación propia.')
        cases.record(db,case,cases.action(profile.username,'Validación de autoservicio revocada.'),policy_grant={})
        cases.commit(db)
    return {'ok':True}


def grants(db,case):
    for old in db.query(ContactCase).filter_by(client_id=case.client_id,policy_number=case.policy_number,intent='enviar_poliza'):
        grant=old.task.metadata_json.get('policy_grant')
        if (grant and (old.task_id==case.task_id or old.task.status=='completed')
                and datetime.fromisoformat(grant['until'])>datetime.utcnow()):
            yield grant['binding']


def send_document(c,number,pdf,policy):
    check(enabled(c) and wa.allowed_test(c,number),'Canal no disponible.')
    base=f"https://graph.facebook.com/{c['version']}/{c['phone_id']}"
    headers={'Authorization':'Bearer '+c['token']}
    name=f'Poliza_{policy}.pdf'
    media=httpx.post(base+'/media',headers=headers,timeout=25,data={'messaging_product':'whatsapp','type':'application/pdf'},
                     files={'file':(name,pdf,'application/pdf')})
    media.raise_for_status()
    media_id=media.json()['id']
    live=wa.config()
    check(bool(media_id) and enabled(live) and live['phone_id']==c['phone_id'] and wa.allowed_test(live,number),
          'Se detuvo el envío.')
    response=httpx.post(base+'/messages',headers=headers,timeout=15,
        json={'messaging_product':'whatsapp','to':number,'type':'document',
              'document':{'id':media_id,'filename':name}})
    response.raise_for_status()
    mid=response.json()['messages'][0]['id']
    check(bool(mid),'Falta confirmación de Meta.')
    return mid


def dispatch(task_id):
    # Serialize with incoming receipts and manual changes. A durable reservation
    # prevents a timeout or restart from duplicating a sensitive delivery.
    with wa.LOCK,cases.LOCK,SessionLocal() as db:
        c=wa.config()
        if not enabled(c):
            return
        case=db.get(ContactCase,task_id)
        if not case or not case.active_key or not case.task.metadata_json['history'][-1].get('run_id'):
            return
        profile=wa.get_access_profile(c['scope_user'])
        available=set(grants(db,case))
        if not available:
            return
        try:
            event,number,binding,pdf=inspect_safe(db,profile,case,c)
            if binding not in available:
                raise HTTPException(409)
        except HTTPException:
            cases.record(db,case,cases.action(profile.username,'Autoservicio detenido. Revisar identidad, vigencia y documento.',automatic=True))
            cases.commit(db)
            return
        original=wa.decode(event)
        key=event.id
        cases.record(db,case,cases.action(profile.username,'Envío reservado. Si no hay confirmación, verificar en Meta antes de reenviar.',
                     automatic=True,event_id=key,policy_attempt=True))
        cases.commit(db)
        try:
            mid=send_document(c,number,pdf,case.policy_number)
        except Exception:
            cases.record(db,case,cases.action(profile.username,'Envío sin confirmar. Requiere revisión manual.',automatic=True))
            cases.commit(db)
            return
        out='wa:'+wa.digest(c['phone_id']+'|'+mid)
        details=dict(channel='WhatsApp',area='Atención',direction='Saliente',reason='Copia de póliza',
                     outcome='Aceptado por proveedor',notes='PDF de póliza · entrega pendiente de confirmación',
                     sender=c['sender'],recipient='+'+number,line=c['phone_id'],thread_id=original['thread_id'],
                     reply_to=key,kind='document',attachments=[f'Poliza_{case.policy_number}.pdf'],
                     service_task=task_id,service_revision=case.revision+1)
        db.add(ContactEvent(id=out,source='WhatsApp',username=profile.username,client_id=case.client_id,
                            policy_number=case.policy_number,branch=event.branch,occurred_at=datetime.utcnow(),
                            fingerprint=wa.digest(mid),details=wa.encrypt(details)))
        cases.record(db,case,cases.action(profile.username,'Meta aceptó la copia. Esperando entrega.',event_id=out,automatic=True),
                     events=[*case.task.metadata_json['events'],out])
        cases.commit(db)


def receipt(db,event,details,state):
    if not details.get('service_task') or state not in ('delivered','read','failed'):
        return
    case=db.get(ContactCase,details['service_task'])
    details['notes']='PDF de póliza · '+wa.STATES[state]
    if (not case or case.intent!='enviar_poliza' or not case.active_key or case.task.status!='pending'
            or case.revision!=details['service_revision'] or case.client_id!=event.client_id
            or case.policy_number!=event.policy_number or case.task.metadata_json['owner']!=event.username
            or case.task.metadata_json['events'][-2:]!=[details['reply_to'],event.id]):
        return
    if state=='failed':
        cases.record(db,case,cases.action(event.username,'Meta informó que falló la entrega. Revisar manualmente.',
                                         event_id=event.id,automatic=True))
        return
    last_run=next((h['run_id'] for h in reversed(case.task.metadata_json['history']) if h.get('run_id')),None)
    run=db.get(AIRun,last_run) if last_run else None
    if run and run.result and details['reply_to'] in run.source_ids:
        run.result={**run.result,'closed_task_id':case.task_id}
    case.task.status='completed'
    case.task.completed_at=datetime.utcnow()
    case.active_key=None
    cases.record(db,case,cases.action(event.username,'Meta confirmó la entrega de la póliza por WhatsApp.',
                  status='completed',event_id=event.id,automatic=True))


def start_worker():
    import logging
    from threading import Event,Thread
    stop=Event()
    def work():
        while not stop.wait(5):
            try:
                if not enabled(wa.config()):
                    continue
                with SessionLocal() as db:
                    ids=[r.task_id for r in db.query(ContactCase).filter_by(intent='enviar_poliza')
                         .filter(ContactCase.active_key.isnot(None)) if r.task.status=='pending'
                         and r.task.metadata_json['history'][-1].get('run_id')]
                for key in ids:
                    if stop.is_set():
                        return
                    dispatch(key)
            except Exception as exc:
                logging.getLogger(__name__).warning('Autoservicio suspendido (%s)',type(exc).__name__)
                stop.wait(30)
    Thread(target=work,name='policy-self-service',daemon=True).start()
    return stop
