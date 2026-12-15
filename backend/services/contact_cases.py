"""Contact-originated tasks. External transactions require an explicit operator action."""
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from threading import RLock
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload
from sqlalchemy.orm.exc import StaleDataError

from database import (ContactCase, Task, Policy, User, Payment, Renewal, SessionLocal,
                      CommercialOpportunity, AIRun)
from services.ai_analysis import Intent
from services.auth import list_access_profiles
from services.authorization import current_access_profile
from services.contact_scope import authorize, eligible
from services.contact_history import timeline, MX

router = APIRouter(prefix='/contact-cases', tags=['Seguimiento de clientes'])
LOCK = RLock()
ROUTES = {
    'enviar_poliza': ('Enviar copia de póliza', 'pendientes'),
    'enviar_factura': ('Enviar factura', 'pendientes'),
    'devolver_llamada': ('Devolver llamada', 'pendientes'),
    'responder': ('Responder al cliente', 'pendientes'),
    'verificar_pago': ('Verificar pago', 'cobranza'),
    'renovar': ('Enviar renovación', 'renovaciones'),
    'cotizar': ('Solicitud de cotización', 'cotizaciones'),
    'tramitar_siniestro': ('Dar seguimiento al siniestro', 'pendientes'),
    'modificar_poliza': ('Gestionar movimiento de póliza', 'pendientes'),
}
STATES = {'pending':'Abierto', 'in_progress':'En curso', 'waiting':'Esperando al cliente',
          'completed':'Resuelto', 'cancelled':'Cancelado'}


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class Create(Input):
    event_id: str = Field(min_length=1, max_length=100)
    client_id: str = Field(min_length=1, max_length=36)
    policy: str = Field(min_length=1, max_length=100)
    intent: Intent
    note: str = Field(default='', max_length=600)
    reference: str = Field(default='', max_length=100)
    due: date | None = None
    waiting: bool = False
    run_id: str | None = None


class Change(Input):
    revision: int
    status: Literal['pending','in_progress','waiting','completed','cancelled']
    note: str = Field(min_length=1, max_length=600)
    due: date | None = None
    owner: str | None = None


class Convert(Input):
    revision: int
    ramo: str
    producto: str
    agent_rfc: str
    agent_promotoria: str


def guard(profile, write=False):
    authorize(profile, write=write)
    check = profile.can_operate if write else profile.can_read
    if not check('pendientes'):
        raise HTTPException(403,'Necesitas acceso a Pendientes.')


def can(profile, intent, write=False):
    check = profile.can_operate if write else profile.can_read
    return check('pendientes') and check('contacto') and check(ROUTES[intent][1])


def action(actor, text, **extra):
    return dict(actor=actor, note=text, at=datetime.now(timezone.utc).isoformat(), **extra)


def commit(db):
    try:
        db.commit()
    except (IntegrityError, StaleDataError):
        db.rollback()
        raise HTTPException(409,'El seguimiento cambió. Actualiza para ver la versión vigente.')


def candidates(db, profile, item, intent):
    people = [profile]
    if profile.is_central_admin:
        people.extend(p for p in list_access_profiles() if p.username != profile.username)
    choices = []
    for p in people:
        if not p.is_admin or not can(p,intent,True):
            continue
        try:
            if eligible(db,p,item['client_id'],item['policy']):
                choices.append(p.username)
        except HTTPException as exc:
            if exc.status_code != 403:
                raise
    return choices


def assign(db, task, user):
    task.assigned_user_id = db.query(User.id).filter(func.lower(User.email)==user.casefold(),
                                                     User.is_active.is_(True)).scalar()


def record(db, case, entry, **values):
    data = dict(case.task.metadata_json)
    data.update(values)
    data['history'] = [*data.get('history',[]),entry]
    case.task.metadata_json = data
    case.revision += 1


def key_for(client_id, policy, intent, ref):
    return sha256(repr((client_id,policy,intent,ref.strip().casefold())).encode()).hexdigest()


def term(db, item):
    return db.query(Policy).filter_by(client_id=item['client_id'],policy_number=item['policy']).one()


def find_event(db, profile, payload):
    allowed=eligible(db,profile,payload.client_id,payload.policy)
    row=next((r for r in timeline(db,allowed,profile) if r['id']==payload.event_id),None)
    if not row:
        raise HTTPException(404,'Contacto fuera de alcance.')
    return row,allowed[payload.policy]


def upsert(db, profile, payload, *, automatic=False, operation='crear'):
    guard(profile,True)
    if not can(profile,payload.intent,True):
        raise HTTPException(403,'Falta permiso de operación en el área de destino.')
    row,item=find_event(db,profile,payload)
    if automatic and (row.get('provenance') or not row.get('username')):
        return None
    if payload.run_id:
        from services.ai_observation import access
        access(profile)
        run=db.get(AIRun,payload.run_id)
        if (not run or not run.result or (run.feedback or {}).get('decision')=='incorrecto'
                or not any(s['intent']==payload.intent and s['operation']!='posible_cierre'
                    and any(run.source_ids[i-1]==row['id'] for i in s['evidence'])
                    for s in run.result['suggestions'])):
            raise HTTPException(409,'Sugerencia no disponible.')
    policy=term(db,item)
    ref=payload.reference
    if payload.intent=='renovar':
        ref=policy.effective_end_date.isoformat()
    key=key_for(payload.client_id,payload.policy,payload.intent,ref)
    previous=db.query(ContactCase).filter_by(client_id=payload.client_id,policy_number=payload.policy,
                                             intent=payload.intent).all()
    for case in previous:
        meta=case.task.metadata_json
        if row['id'] in meta['events'] and (automatic or meta['key']==key):
            return case
    opened=[c for c in previous if c.active_key]
    if automatic and (len(opened)>1 or (opened and opened[0].active_key!=key)):
        return None
    case=next((c for c in opened if c.active_key==key),None)
    note=payload.note or row.get('next_step') or row.get('reason') or ROUTES[payload.intent][0]
    entry=action(profile.username,note,event_id=row['id'],run_id=payload.run_id,automatic=automatic)
    if case:
        # A new piece of evidence must not silently reset a reassignment or deadline.
        if payload.due and not automatic:
            case.task.due_date=datetime.combine(payload.due,datetime.min.time())
        record(db,case,entry,events=[*case.task.metadata_json['events'],row['id']])
        return case
    if operation!='crear':
        return None
    owner=row['username'] or profile.username
    if owner!=profile.username and owner not in candidates(db,profile,item,payload.intent):
        owner=profile.username
    task=Task(id=str(uuid4()),title=ROUTES[payload.intent][0],description=note,
              status='waiting' if payload.waiting else 'pending',
              due_date=datetime.combine(payload.due,datetime.min.time()) if payload.due else None,
              related_entity_type='contact',related_entity_id=policy.id,
              metadata_json=dict(owner=owner,events=[row['id']],history=[entry],reference=ref,key=key,
                                 branch=item['branch'],module=ROUTES[payload.intent][1]))
    assign(db,task,owner)
    case=ContactCase(task=task,client_id=payload.client_id,policy_number=payload.policy,
                     intent=payload.intent,active_key=key,revision=1)
    db.add(case)
    db.flush()
    return case


def require_case(db,profile,task_id,revision):
    guard(profile,True)
    case=db.get(ContactCase,task_id)
    if not case or not can(profile,case.intent,True):
        raise HTTPException(404,'Seguimiento no disponible.')
    item=eligible(db,profile,case.client_id,case.policy_number).get(case.policy_number)
    if not item or item['branch']!=case.task.metadata_json['branch']:
        raise HTTPException(404,'Póliza fuera de alcance.')
    if case.revision!=revision:
        raise HTTPException(409,'El seguimiento cambió. Actualiza antes de continuar.')
    return case,item


def detail(db,profile,case,item):
    task=case.task
    meta=task.metadata_json
    policy=term(db,item)
    context=''
    opportunity_id=None
    if case.intent=='renovar':
        deadline=date.fromisoformat(meta['reference'])
        renewal=db.query(Renewal).filter_by(original_policy_id=policy.id,client_id=case.client_id,
                                             renewal_deadline=deadline).first()
        context=f"Vencimiento {deadline} · "+((renewal.insurer_response or renewal.status) if renewal else 'Sin gestión de renovación')
    elif case.intent=='verificar_pago':
        payments=db.query(Payment).filter_by(policy_id=policy.id,client_id=case.client_id).order_by(Payment.due_date.desc()).limit(3)
        context=' · '.join(f'{p.due_date} ({p.status})' for p in payments) or 'Sin recibos vinculados'
    elif case.intent=='cotizar':
        context='Solicitud preliminar · completar ramo, producto y agente'
        if meta.get('quote_id'):
            context=meta['quote_id']
            if profile.can_read('gestion_comercial'):
                from services.gestion_comercial import _profile_can_access
                op=db.get(CommercialOpportunity,meta['opportunity_id'])
                if op and op.client_id==case.client_id and _profile_can_access(profile,op):
                    opportunity_id=op.id
                    context+=f' · {op.product_name} · {op.stage.name}'
    return dict(**item_public(item),id=task.id,title=task.title,intent=case.intent,status=task.status,
                due=task.due_date.date() if task.due_date else None,owner=meta['owner'],events=meta['events'],
                revision=case.revision,history=meta['history'],reference=meta['reference'],context=context,
                quote_id=meta.get('quote_id'),opportunity_id=opportunity_id,module=meta['module'],can_write=can(profile,case.intent,True),
                can_convert=can(profile,case.intent,True) and profile.can_operate('gestion_comercial'))


def item_public(item):
    return {k:item[k] for k in ('client_id','name','branch','policy')}


@router.get('')
def inbox(module:str='pendientes',client_id:str='',policy:str='',event_id:str='',task_id:str='',
          profile=Depends(current_access_profile)):
    guard(profile)
    if module not in ('pendientes','cobranza','renovaciones','cotizaciones','gestion_comercial') or not profile.can_read(module):
        raise HTTPException(403,'Área no disponible.')
    with SessionLocal() as db:
        allowed=eligible(db,profile,client_id,policy)
        cases=db.query(ContactCase).options(joinedload(ContactCase.task)).join(Task).order_by(
            Task.due_date.asc().nullslast(),Task.created_at.desc())
        if task_id:
            cases=cases.filter(ContactCase.task_id==task_id)
        rows=[]
        for c in cases:
            item=allowed.get(c.policy_number)
            if not item or c.client_id!=item['client_id'] or not can(profile,c.intent):
                continue
            meta=c.task.metadata_json
            if meta['branch']!=item['branch'] or (event_id and event_id not in meta['events']):
                continue
            if module!='pendientes' and meta['module']!=('cotizaciones' if module=='gestion_comercial' else module):
                continue
            rows.append(detail(db,profile,c,item))
        return {'items':rows,'states':STATES,'intents':{k:v[0] for k,v in ROUTES.items() if can(profile,k,True)}}


@router.post('')
def create(payload:Create,profile=Depends(current_access_profile)):
    with LOCK, SessionLocal() as db:
        case=upsert(db,profile,payload)
        commit(db)
        return {'id':case.task_id}


@router.get('/{task_id}/owners')
def owners(task_id:str,revision:int,profile=Depends(current_access_profile)):
    with SessionLocal() as db:
        case,item=require_case(db,profile,task_id,revision)
        return candidates(db,profile,item,case.intent)


@router.patch('/{task_id}')
def update(task_id:str,payload:Change,profile=Depends(current_access_profile)):
    with LOCK, SessionLocal() as db:
        case,item=require_case(db,profile,task_id,payload.revision)
        task=case.task
        meta=task.metadata_json
        if payload.owner and payload.owner!=meta['owner']:
            if not profile.is_central_admin or payload.owner not in candidates(db,profile,item,case.intent):
                raise HTTPException(403,'Responsable fuera del alcance permitido.')
            assign(db,task,payload.owner)
        before=task.status
        task.status=payload.status
        done=payload.status in ('completed','cancelled')
        case.active_key=None if done else meta['key']
        task.completed_at=datetime.utcnow() if done else None
        task.due_date=datetime.combine(payload.due,datetime.min.time()) if payload.due else None
        owner=payload.owner or meta['owner']
        record(db,case,action(profile.username,payload.note,previous=before,status=payload.status,
                              owner=owner,due=str(payload.due or '')),owner=owner)
        commit(db)
        return {'id':task_id}


@router.post('/{task_id}/quote')
def convert(task_id:str,payload:Convert,profile=Depends(current_access_profile)):
    """Only an explicit submission can write Cotizaciones.xlsx."""
    from services import cotizaciones as quotes
    from services.contact_scope import DIRECT_CODES, normalize_agent_match_key
    with LOCK, SessionLocal() as db:
        case,item=require_case(db,profile,task_id,payload.revision)
        if case.intent!='cotizar' or not profile.can_operate('gestion_comercial'):
            raise HTTPException(403,'Se requiere operación de Cotizaciones y Gestión Comercial.')
        if not case.active_key:
            raise HTTPException(409,'La solicitud está cerrada.')
        meta=case.task.metadata_json
        if meta.get('quote_id'):
            return {'id':meta['quote_id']}
        try:
            request=quotes.QuoteCreate(client_id=case.client_id,**payload.model_dump(exclude={'revision'}))
            agent=quotes.assigned_agent(profile,request.agent_rfc,request.agent_promotoria)
        except ValueError:
            raise HTTPException(422,'Revisa el ramo, producto y agente seleccionado.')
        if normalize_agent_match_key(agent['key']) not in DIRECT_CODES:
            raise HTTPException(403,'Selecciona un agente de la cartera directa.')
        # Release the read transaction before Drive and the commercial service.
        db.rollback()
        key='COT-C-'+task_id.replace('-','').upper()
        try:
            quote=quotes.create_quote(request,profile,contact_key=key)
        except ValueError as exc:
            raise HTTPException(409,'No se pudo conciliar la solicitud con la cotización. Verifica sus datos.') from exc
        except Exception as exc:
            raise HTTPException(502,'No se confirmó la operación. Reintenta esta misma solicitud para conciliarla.') from exc
        case,_=require_case(db,profile,task_id,payload.revision)
        case.task.status='in_progress'
        record(db,case,action(profile.username,'Cotización registrada y oportunidad vinculada'),
               quote_id=quote['id'],opportunity_id=quote['opportunity_id'])
        commit(db)
        return {'id':quote['id']}


def parse_deadline(raw,stamp):
    if not raw:
        return None
    local=datetime.fromisoformat(stamp).astimezone(MX).date()
    days={'hoy':0,'mañana':1,'pasado mañana':2}
    if raw.strip().casefold() in days:
        return local+timedelta(days=days[raw.strip().casefold()])
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


def apply_run(db,run,profile):
    """Apply only fresh, unambiguous suggestions under a versioned opt-in."""
    from services.ai_observation import latest, access
    cfg=latest(db)
    if (not cfg or cfg.revision!=run.revision or cfg.settings['mode']!='acciones'
            or run.historical or run.state!='listo' or run.result.get('review') or run.feedback):
        return
    access(profile)
    guard(profile,True)
    records={r['id']:r for r in timeline(db,eligible(db,profile)) if r['id'] in run.source_ids}
    if set(records)!=set(run.source_ids):
        return
    for s in run.result['suggestions']:
        if s['intent'] not in cfg.settings.get('automatic_intents',[]) or s['operation']=='posible_cierre':
            continue
        evidence=[records[run.source_ids[i-1]] for i in s['evidence']]
        if any(r.get('provenance') or r['direction']!='Entrante' or
               datetime.fromisoformat(r['recorded_at']).replace(tzinfo=None)<cfg.created_at for r in evidence):
            continue
        row=evidence[-1]
        if len({(r['client_id'],r['policy']) for r in evidence})!=1:
            continue
        due=parse_deadline(s['deadline_text'],row['occurred_at'])
        if s['deadline_text'] and not due:
            run.state='revisar'
            continue
        data=Create(event_id=row['id'],client_id=row['client_id'],policy=row['policy'],
                    intent=s['intent'],run_id=run.id,waiting=s['waiting_for']=='cliente',due=due)
        linked=upsert(db,profile,data,automatic=True,operation=s['operation'])
        if not linked:
            run.state='revisar'


def finish_renewal(db,profile,policy,deadline,event):
    """Close only the delivery obligation. Never change insurance status."""
    from services.ai_observation import latest
    cfg=latest(db)
    if not cfg or cfg.settings['mode']!='acciones' or not cfg.settings.get('close_renewal'):
        return
    if (not profile.can_operate('contacto') or not can(profile,'renovar',True)
            or not event.details.get('attachments') or not deadline):
        return
    case=db.query(ContactCase).filter_by(active_key=key_for(policy.client_id,policy.policy_number,
                                                            'renovar',deadline)).first()
    if (not case or case.task.status=='waiting' or
            event.occurred_at<=max(case.task.created_at,cfg.created_at)):
        return
    case.task.status='completed'
    case.task.completed_at=event.occurred_at
    case.active_key=None
    record(db,case,action(profile.username,'SMTP aceptó el envío con adjuntos para la misma vigencia',
                          event_id=event.id,automatic=True,status='completed'),
           events=[*case.task.metadata_json['events'],event.id])


@router.get('/{task_id}/related')
def related(task_id:str,revision:int,profile=Depends(current_access_profile)):
    """Match confirmed identity and policy. Never persist a physical Excel row number."""
    from services import pendientes
    with SessionLocal() as db:
        case,item=require_case(db,profile,task_id,revision)
        kind={'tramitar_siniestro':'siniestros','modificar_poliza':'emision-servicios'}.get(case.intent)
        if not kind:
            raise HTTPException(404,'Tipo de trámite no disponible.')
        rfc=(term(db,item).client.rfc or '').strip().upper()
    if not rfc:
        return []
    source=pendientes.SOURCES[kind]
    try:
        data=pendientes._filter_source_for_profile(pendientes.load_pending_source(source),profile)
    except Exception as exc:
        raise HTTPException(502,'No se pudo consultar el libro de trámites.') from exc
    matches=[]
    for row in data['rows']:
        def value(label):
            return pendientes._summary_value(row['summary'],label)
        if value('Póliza')!=item['policy'] or value('RFC').upper()!=rfc:
            continue
        matches.append(dict(kind=value('Tipo de Trámite'),request=value('Solicitud de') or value('Trámite'),
                            status=value('Estatus'),update=row.get('latest_update',{}).get('update','')))
    return matches
