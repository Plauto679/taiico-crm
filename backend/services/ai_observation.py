"""Single-consumer pilot. The original event log is the durable queue."""
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from hashlib import sha256
import json
import logging
import math
import os
import re
from pathlib import Path
from threading import Event, Thread
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
import httpx
from pydantic import Field
from sqlalchemy.exc import IntegrityError

from database import AIConfig, AIRun, SessionLocal
from services import ai_analysis as ai
from services.auth import get_access_profile
from services.authorization import current_access_profile
from services.contact_history import timeline, MX
from services.contact_scope import eligible, authorize
from services.agent_scope import profile_allows_insurer

router = APIRouter(prefix='/ai', tags=['Inteligencia Artificial'])
BENCHMARK = Path(__file__).with_name('ai_benchmark.json')
logger = logging.getLogger(__name__)


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def permitted(profile):
    return (profile.is_central_admin and profile_allows_insurer(profile,'metlife')
            and profile.can_operate('accesos')
            and profile.can_operate('contacto') and profile.can_read('clientes'))


def access(profile=Depends(current_access_profile)):
    authorize(profile, write=True)
    if not permitted(profile):
        raise HTTPException(403, 'Sin permiso de administración de IA.')
    return profile


class Update(ai.Strict):
    revision: int
    policy: ai.Policy
    authorize_text: bool = False
    authorize_history: bool = False


class Feedback(ai.Strict):
    decision: Literal['correcto','incorrecto']
    correction: str = Field(default='', max_length=400)


def latest(db):
    return db.query(AIConfig).order_by(AIConfig.revision.desc()).first()


def sources(db, profile):
    from services.contact_whatsapp import events as whatsapp_events
    allowed = eligible(db,profile)
    records = {r['id']:r for r in timeline(db,allowed)}
    # Shared and manually imported mail is outside the individual opt-in.
    if allowed and permitted(profile):
        for row in whatsapp_events(db,allowed,profile,False):
            if (row['mine'] and row['direction']=='Entrante' and row.get('kind')=='text'
                    and row['policy'] and row.get('notes','').strip()):
                records[row['id']] = row
        cfg=latest(db)
        if cfg and cfg.username==profile.username and cfg.settings.get('own_gmail'):
            from services.contact_gmail import events as gmail_events
            for row in gmail_events(db,allowed,profile,False,live_owner=True,since=cfg.live_since):
                outbound=(cfg.settings.get('closures') and row.get('sent_verified')
                          and datetime.fromisoformat(row['occurred_at']).replace(tzinfo=None)>=cfg.created_at)
                if (row['direction']=='Entrante' or outbound) and row['policy'] and row['mine']:
                    records[row['id']]=row
    return records


def thread_id(row):
    # Manual entries are independent conversations. Do not merge unrelated
    # calls simply because they concern the same policy.
    key = [row['client_id'],row['policy'],row['channel'],row['username'],
           row.get('thread_id') or row['id'],row.get('sender') or '']
    # Never combine two outbound messages to infer a single delivery.
    if row['direction']=='Saliente':
        key.append(row['id'])
    return sha256(json.dumps(key).encode()).hexdigest()


def batches(records, done, config, policy, current):
    groups=defaultdict(list)
    for key, row in records.items():
        if key in done:
            continue
        when=datetime.fromisoformat(row['occurred_at'] or row['recorded_at']).astimezone(timezone.utc).replace(tzinfo=None)
        historical=bool(row.get('provenance')) or when < config.live_since
        if historical and not config.history_before:
            continue
        text='\n'.join(str(row.get(k) or '') for k in ('reason','outcome','notes','next_step'))
        if row.get('source')=='Gmail' and row['direction']=='Saliente':
            text=ai.redact(row['notes'])
        if row.get('provenance'):
            text='Nota de seguimiento importada. Autor y fecha de contacto desconocidos. No acredita comunicación. '+text
        name=row.get('name','')
        if name:
            text=re.sub(re.escape(name),'[cliente]',text,flags=re.I)
        if row.get('policy'):
            text=text.replace(row['policy'],'[póliza]')
        groups[historical,thread_id(row)].append(dict(id=key,text=text,
            time=when.replace(tzinfo=timezone.utc).timestamp(),direction=row['direction'],
            speaker=(row['direction'],row.get('speaker_id',row['username']))))
    ready=[]
    clock=current.replace(tzinfo=timezone.utc).timestamp()
    for (historical,thread), entries in groups.items():
        chunks=ai.group(entries,policy)
        for i,chunk in enumerate(chunks):
            if (i==len(chunks)-1 and not historical and clock-chunk[-1]['time']<policy.silence_seconds
                    and clock-chunk[0]['time']<policy.max_seconds):
                continue
            ready.append((historical,thread,chunk))
    return sorted(ready,key=lambda x:(x[0],x[2][0]['time']))


def month_start():
    local=now().replace(tzinfo=timezone.utc).astimezone(MX)
    return local.replace(day=1,hour=0,minute=0,second=0,microsecond=0).astimezone(timezone.utc).replace(tzinfo=None)


def spend(runs):
    return sum(float(r.reserved)+sum(call['usd'] for call in r.usage) for r in runs)


def context_for(runs, thread, records, rows):
    cutoff=rows[0]['time']
    for run in runs:
        if run.thread!=thread or not run.result or run.state!='listo':
            continue
        if run.feedback and run.feedback['decision']=='incorrecto':
            return ''
        if all(k in records and datetime.fromisoformat(records[k]['occurred_at'] or records[k]['recorded_at']).timestamp()<cutoff for k in run.source_ids):
            # Do not import historical text into the live budget.
            if run.historical or run.result.get('closed_task_id'):
                return ''
            if any(newer.result and newer.result.get('closed_task_id') and newer.state=='listo'
                   and newer.created_at>run.created_at and any(
                       k in records and records[k]['client_id']==records[rows[0]['id']]['client_id']
                       and records[k]['policy']==records[rows[0]['id']]['policy'] for k in newer.source_ids)
                   for newer in runs):
                return ''
            intents=[a['intent'] for a in run.result['suggestions'] if a['operation']!='posible_cierre']
            return json.dumps({'resumen':run.result['summary'],'solicitudes_previas':intents},ensure_ascii=False)
    return ''


def tick():
    with SessionLocal() as db:
        cfg=latest(db)
        if not cfg or cfg.settings['mode']=='pausa' or not os.getenv('OPENAI_API_KEY'):
            return 5
        profile=access(get_access_profile(cfg.username))
        policy=ai.Policy(**cfg.settings)
        runs=db.query(AIRun).order_by(AIRun.created_at.desc()).all()
        current=now()
        for run in runs:
            if run.state=='procesando':
                if current-run.created_at < timedelta(minutes=3):
                    return 3
                run.state='incierto'
                db.commit()
                return 2
        records=sources(db,profile)
        done={key for r in runs for key in r.source_ids}
        pending=batches(records,done,cfg,policy,current)
        if not pending:
            return 2
        monthly=[r for r in runs if r.created_at>=month_start()]
        for historical,thread,rows in pending:
            limit=policy.historical_usd if historical else policy.monthly_usd
            available=limit-spend(r for r in monthly if r.historical==historical)
            if available<=0:
                continue
            context='' if historical else context_for(runs,thread,records,rows)
            targets={}
            if not historical and policy.closures and rows[0]['direction']=='Saliente':
                from services.contact_cases import closure_targets
                reply=records[rows[0]['id']]
                targets=closure_targets(db,profile,cfg,reply,records)
                if reply.get('source')=='Gmail' and not targets:
                    continue
                context=json.dumps(dict(solicitudes_previas=list(targets),
                    solicitudes={k:v[2] for k,v in targets.items()},
                    adjuntos_compatibles=reply.get('documents',[])),ensure_ascii=False)
            try:
                content=ai.prepare(rows,context,policy)
            except ValueError:
                content=None
            models=[policy.history_model if historical else policy.model]
            if policy.escalation and models[0]=='gpt-6-luna':
                models.append('gpt-5.4-mini')
            if content and len(models)>1 and sum(ai.reserve(m,content) for m in models)>available:
                models.pop()
            reservation=sum(ai.reserve(m,content) for m in models) if content else 0
            if reservation<=available:
                break
        else:
            return 5
        run_id=ai.fingerprint(rows)
        revision=cfg.revision
        run=AIRun(id=run_id,revision=revision,created_at=current,thread=thread,
                  source_ids=[r['id'] for r in rows],historical=historical,
                  state='procesando' if content else 'contexto_excedido',version=ai.VERSION,
                  reserved=reservation,usage=[])
        db.add(run)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            return 2
        if not content:
            return 1

    # Recheck consent and scope immediately before each call. No network
    # request holds a transaction open and uncertain calls are never replayed.
    for n,model in enumerate(models):
        with SessionLocal() as db:
            run=db.get(AIRun,run_id)
            current_config=latest(db)
            if current_config.revision!=revision:
                run.state='interrumpido'
                run.reserved=0
                db.commit()
                return 1
            fresh=sources(db,access(get_access_profile(current_config.username)))
            if targets:
                from services.contact_cases import closure_targets
                reply=fresh.get(run.source_ids[0])
                if not reply or closure_targets(db,profile,current_config,reply,fresh)!=targets:
                    run.state='revisar'
                    run.reserved=0
                    db.commit()
                    return 1
            if not all(k in fresh and thread_id(fresh[k])==thread for k in run.source_ids):
                run.state='excluido'
                run.reserved=0
                db.commit()
                return 1
        try:
            with httpx.Client(timeout=25) as client:
                raw,metrics=ai.infer(client,model,content)
        except (httpx.HTTPError,ValueError,KeyError):
            with SessionLocal() as db:
                run=db.get(AIRun,run_id)
                run.state='incierto'
                db.commit()
            return 30
        with SessionLocal() as db:
            run=db.get(AIRun,run_id)
            run.usage=[*run.usage,metrics]
            run.reserved=0
            try:
                result=ai.validate(raw,rows,policy)
                prior=set(json.loads(context)['solicitudes_previas']) if context else set()
                for action in result.suggestions:
                    if action.operation=='crear' and action.intent in prior:
                        action.operation='actualizar'
                    if action.operation=='posible_cierre' and action.intent not in prior:
                        result.review=True
                run.result=result.model_dump()
                run.state='revisar' if result.review else 'listo'
                if result.review and n+1<len(models):
                    run.reserved=ai.reserve(models[n+1],content)
                    run.state='procesando'
            except ValueError:
                run.state='salida_invalida'
            if run.state=='listo' and policy.mode=='acciones' and not historical:
                from services.contact_cases import apply_run
                try:
                    with db.begin_nested():
                        apply_run(db,run,profile,targets=targets)
                except Exception as exc:
                    logger.warning('Contact action deferred (%s)',type(exc).__name__)
                    run.state='revisar'
            db.commit()
            if run.state!='procesando':
                break
    return 1


def start_worker():
    stop=Event()
    def work():
        delay=1
        while not stop.wait(delay):
            try:
                delay=tick()
            except Exception as exc:
                logger.warning('AI observer paused (%s)',type(exc).__name__)
                delay=30
    thread=Thread(target=work,daemon=True,name='contact-observer')
    thread.start()
    return stop


@router.patch('/settings')
def save(payload: Update, profile=Depends(access)):
    with SessionLocal() as db:
        old=latest(db)
        if payload.revision!=(old.revision if old else 0):
            raise HTTPException(409,'Cambió la configuración. Actualiza antes de guardar.')
        p=payload.policy
        active=p.mode!='pausa'
        if active and p.auto_close and not (p.mode=='acciones' and p.closures and p.extract and p.automatic_intents):
            raise HTTPException(422,'Activa la detección de cierres y selecciona las categorías permitidas.')
        if p.mode=='acciones' and (not profile.can_operate('pendientes') or
                not ((p.automatic_intents and p.extract) or p.close_renewal)):
            raise HTTPException(422,'Selecciona las acciones permitidas y verifica los permisos de Pendientes.')
        if active and (not payload.authorize_text or not os.getenv('OPENAI_API_KEY')):
            raise HTTPException(422,'Se requiere autorización de texto y proveedor configurado.')
        if active and (not any([p.classify,p.summarize,p.extract]) or p.monthly_usd<=0):
            raise HTTPException(422,'Selecciona una función y un presupuesto positivo.')
        if payload.authorize_history and (not active or p.historical_usd<=0):
            raise HTTPException(422,'El histórico requiere observación y presupuesto propio.')
        stamp=now()
        since=(old.live_since if old and old.live_since else stamp) if active else (old.live_since if old else None)
        cfg=AIConfig(revision=payload.revision+1,username=profile.username,
                     settings=p.model_dump(),created_at=stamp,live_since=since,
                     history_before=since if payload.authorize_history else None)
        db.add(cfg)
        try:
            db.commit()
        except IntegrityError:
            raise HTTPException(409,'Actualiza la configuración.')
        return {'revision':cfg.revision}


@router.get('/overview')
def overview(profile=Depends(access)):
    with SessionLocal() as db:
        cfg=latest(db)
        policy=ai.Policy(**cfg.settings) if cfg else ai.Policy()
        records=sources(db,profile)
        runs=db.query(AIRun).order_by(AIRun.created_at.desc()).all()
        visible=[r for r in runs if all(k in records for k in r.source_ids)]
        month=[r for r in visible if r.created_at>=month_start()]
        calls=[c for r in month for c in r.usage]
        today=now().replace(tzinfo=timezone.utc).astimezone(MX).date()
        daily=[r for r in month if r.created_at.replace(tzinfo=timezone.utc).astimezone(MX).date()==today]
        times=sorted(c['ms'] for c in calls)
        done={k for r in visible for k in r.source_ids}
        pending=batches(records,done,cfg,policy,now()) if cfg and cfg.live_since else []
        if policy.closures:
            from services.contact_cases import closure_targets
            pending=[batch for batch in pending if batch[2][0]['direction']!='Saliente'
                     or records[batch[2][0]['id']].get('source')!='Gmail'
                     or closure_targets(db,profile,cfg,records[batch[2][0]['id']],records)]
        return dict(policy=policy.model_dump(),revision=cfg.revision if cfg else 0,
            provider_ready=bool(os.getenv('OPENAI_API_KEY')),version=ai.VERSION,
            history_enabled=bool(cfg and cfg.history_before),
            benchmark=json.loads(BENCHMARK.read_text()) if BENCHMARK.exists() else {},
            stats=dict(today_usd=spend(daily),today_batches=len(daily),messages=sum(len(r.source_ids) for r in month),batches=len(month),
                pending=len(pending),review=sum(r.state=='revisar' and not r.feedback for r in month),
                errors=sum(r.state in ('incierto','contexto_excedido','salida_invalida') for r in month),
                corrections=sum(bool(r.feedback and r.feedback['decision']=='incorrecto') for r in month),
                escalated=sum(len(r.usage)>1 for r in month),
                tokens=sum(c['input_tokens']+c['output_tokens'] for c in calls),
                p95_ms=times[math.ceil(.95*len(times))-1] if times else None,
                live=spend(r for r in month if not r.historical),
                historical=spend(r for r in month if r.historical),
                reserved=sum(float(r.reserved) for r in month)),
            recent=[dict(id=r.id,source_ids=r.source_ids,state=r.state,
                         revision=r.revision,version=r.version,historical=r.historical,
                         date=r.created_at.isoformat()+'Z',result=r.result,usage=r.usage,
                         client_id=records[r.source_ids[0]]['client_id'],feedback=r.feedback,
                         evidence=[{k:records[i].get(k) for k in ('channel','reason','outcome','notes','next_step')}
                                   for i in r.source_ids]) for r in visible[:40]])


@router.post('/runs/{run_id}/review')
def review(run_id:str,payload:Feedback,profile=Depends(access)):
    with SessionLocal() as db:
        run=db.get(AIRun,run_id)
        records=sources(db,profile)
        if not run or not run.result or not all(i in records for i in run.source_ids):
            raise HTTPException(404,'Análisis no disponible.')
        if payload.decision=='incorrecto' and not payload.correction.strip():
            raise HTTPException(422,'Indica la corrección.')
        feedback={**payload.model_dump(),'username':profile.username,'date':now().isoformat()+'Z'}
        changed=db.query(AIRun).filter(AIRun.id==run_id,AIRun.feedback.is_(None)).update({'feedback':feedback})
        if not changed:
            raise HTTPException(409,'Este análisis ya fue revisado.')
        db.commit()
        return {'saved':True}
