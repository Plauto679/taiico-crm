"""Administrative contact timeline. Collection events are read in place, never copied."""
from datetime import date, datetime, timezone, timedelta
from hashlib import sha256
import re
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError

from database import ContactEvent, SessionLocal, AIRun
from services.authorization import current_access_profile
from services.contact_scope import authorize, eligible
from services.ai_analysis import Intent
from services.collection_follow_ups import events_query, entity_key

router = APIRouter(prefix='/communications', tags=['Contacto con Clientes'])
MX = ZoneInfo('America/Mexico_City')


class ManualContact(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    request_id: UUID
    client_id: str = Field(min_length=1, max_length=36)
    policy: str = Field(default="", max_length=100)
    occurred_at: datetime
    channel: Literal['Llamada', 'WhatsApp', 'Correo electrónico', 'Otro']
    direction: Literal['Entrante', 'Saliente']
    area: Literal['Atención', 'Cobranza', 'Renovaciones', 'Siniestros', 'Cotizaciones', 'Emisión y Servicios']
    reason: str = Field(min_length=1, max_length=160)
    outcome: str = Field(min_length=1, max_length=160)
    notes: str = Field(default='', max_length=5000)
    next_step: str = Field(default='', max_length=500)
    follow_intent: Intent | None = None
    follow_due: date | None = None


def phone(value):
    if not re.fullmatch(r'\+?[0-9 ()-]+', str(value).strip()):
        return ''
    digits = re.sub(r'\D', '', str(value))
    if len(digits) == 10:
        return '52' + digits
    return digits if 11 <= len(digits) <= 15 else ''


def registered(item, channel, address):
    if channel == 'WhatsApp':
        return bool(phone(address)) and phone(address) == phone(item['phone'])
    emails = {v.casefold() for v in re.split(r'[,;\s]+', item['email']) if '@' in v}
    return str(address).strip().casefold() in emails


def choices(item):
    return {k: item[k] for k in ('client_id', 'name', 'policy', 'branch')}


def view(item, key, when, user, source, details):
    return {**choices(item), **details, 'id': key, 'source': source, 'username': user,
            'occurred_at': when.replace(tzinfo=timezone.utc).isoformat()}


def collection_events(db, allowed):
    for event in events_query(db).yield_per(250):
        data = event.changes_json or {}
        number = data.get('policy_number')
        item = allowed.get(number)
        if not item or event.entity_id != entity_key('Metlife', item['branch'], number):
            continue
        email, wa = data.get('email') or {}, data.get('whatsapp') or {}
        recipient = email.get('to') or wa.get('recipient')
        if (email or wa) and not registered(item, data.get('channel'), recipient):
            continue
        provenance = data.get('provenance') or {}
        imported = event.http_method == 'IMPORT' or provenance.get('type') == 'collection_excel_import'
        record = view(item, 'collection:' + event.id, event.occurred_at, event.username, 'Bitácora', {
            'area': 'Cobranza', 'channel': data.get('channel') or 'Otro',
            'direction': 'Saliente' if recipient else 'Registro',
            'reason': email.get('subject') or data.get('outcome') or 'Seguimiento',
            'outcome': 'Aceptado por proveedor' if recipient else data.get('outcome', ''),
            'notes': data.get('comment', ''), 'recipient': recipient,
            'sender': email.get('sender') or wa.get('sender'), 'next_step': ''})
        if wa:
            from services.contact_whatsapp import delivery
            state = delivery(wa)
            if state:
                record.update(outcome=state, notes=wa.get('message') or record['notes'])
        record['recorded_at'] = record['occurred_at']
        if imported:
            # This is an ingestion timestamp and account, never proof of client contact.
            record.update(source='Importación', occurred_at=None, username=None,
                          direction='Registro', channel='Sin identificar',
                          provenance={'filename': str(provenance.get('filename') or '').replace(chr(92), '/').split('/')[-1],
                                      'sheet': provenance.get('sheet'), 'row': provenance.get('row'),
                                      'imported_by': event.username, 'imported_at': record['recorded_at']})
        yield record


def timeline(db, allowed, profile=None, *, include_general=False):
    if not allowed:
        return
    from services.contact_gmail import events
    yield from events(db,allowed,profile,include_general)
    from services.contact_whatsapp import events as whatsapp_events
    yield from whatsapp_events(db,allowed,profile,include_general)
    if profile:
        from services.external_mcp.muse import events as muse_events
        yield from muse_events(db,allowed,profile,include_general)
    if include_general:
        clients = {i['client_id']:dict(i,policy='',branch='') for i in allowed.values()}
        for event in db.query(ContactEvent).filter_by(source='Manual',policy_number='',branch='').filter(
                ContactEvent.client_id.in_(list(clients))).yield_per(250):
            yield view(clients[event.client_id], event.id, event.occurred_at, event.username, event.source,
                       {**event.details, 'recorded_at':event.recorded_at.replace(tzinfo=timezone.utc).isoformat()})
    yield from collection_events(db, allowed)
    for event in db.query(ContactEvent).filter(ContactEvent.source.notin_(['Gmail','WhatsApp','Muse']),ContactEvent.policy_number.in_(list(allowed))).yield_per(250):
        item = allowed[event.policy_number]
        if event.client_id == item['client_id'] and event.branch == item['branch']:
            yield view(item, event.id, event.occurred_at, event.username, event.source,
                       {**event.details, 'recorded_at': event.recorded_at.replace(tzinfo=timezone.utc).isoformat()})


def follow_intents(profile):
    from services.contact_cases import ROUTES, can
    return {k:v[0] for k,v in ROUTES.items() if can(profile,k,True)}


@router.get('/policies')
def policies(client_id: str = '', policy: str = '', q: str = Query('', max_length=100),
             profile=Depends(current_access_profile)):
    with SessionLocal() as db:
        allowed = eligible(db, profile, client_id, policy)
        items = [choices(i) for i in allowed.values()
                 if q.strip().casefold() in (i['name'] + ' ' + i['policy']).casefold()]
        items.sort(key=lambda i: (i['name'], i['policy']))
        return {'items': items[:80], 'total': len(items), 'can_write': profile.can_operate('contacto'),
                'intents': follow_intents(profile)}


@router.get('')
def history(client_id: str = '', policy: str = '', q: str = Query('', max_length=200),
            area: str = '', channel: str = '', direction: str = '', username: str = '', source: str = '', event_id: str = '',
            start: date | None = None, end: date | None = None,
            awaiting_reply: bool = False, cursor: str = Query('', max_length=180), profile=Depends(current_access_profile)):
    with SessionLocal() as db:
        allowed = eligible(db, profile, client_id, policy)
        if (client_id or policy) and not allowed:
            raise HTTPException(404, 'Expediente fuera del alcance del piloto.')
        if start and end and start > end:
            raise HTTPException(422, 'La fecha inicial debe ser anterior o igual a la final.')
        rows = []
        all_rows = list(timeline(db, allowed, profile, include_general=not policy))
        candidates = all_rows
        if awaiting_reply:
            # Evaluate before applying display filters, including earlier pages and other channels.
            history_rows = all_rows
            if policy:
                scoped = eligible(db, profile, next(iter(allowed.values()))['client_id'])
                history_rows = list(timeline(db, scoped, profile, include_general=True))
            states = {}
            if profile.can_read('pendientes'):
                from services.contact_cases import attach_links
                attach_links(db, profile, history_rows, reply_states=states)
            candidates = waiting_clients(history_rows, states)
        for row in candidates:
            if policy and row['policy'] != policy:
                continue
            if event_id and row["id"]!=event_id:
                continue
            if any(value and row[key] != value for key, value in
                   [('area', area), ('channel', channel), ('direction', direction), ('source', source)]):
                continue
            if username.casefold() not in (row['username'] or '').casefold():
                continue
            day = datetime.fromisoformat(row['occurred_at'] or row['recorded_at']).astimezone(MX).date()
            if (start and day < start) or (end and day > end):
                continue
            if q and q.strip().casefold() not in ' '.join(str(v) for v in row.values()).casefold():
                continue
            rows.append(row)
        rows.sort(key=sort_key, reverse=True)
        first = next(iter(allowed.values()), None)
        page = [r for r in rows if not cursor or sort_key(r) < cursor]
        if profile.can_read('pendientes'):
            from services.contact_cases import attach_links
            attach_links(db,profile,page[:40])
        client = None
        if first and (client_id or policy):
            scoped = eligible(db, profile, first['client_id']) if policy else allowed
            client = {**choices(first), 'email': first['email'], 'phone': first['phone'],
                      'policies': [choices(i) for i in scoped.values()]}
            attach_analysis(db, profile, all_rows, page[:40])
        return {'items': page[:40], 'cursor': sort_key(page[39]) if len(page) > 40 else None,
                'can_write': profile.can_operate('contacto'), 'client': client,
                'can_follow': profile.can_read('pendientes'),
                'total': len(rows), 'imports': sum(bool(r.get('provenance')) for r in rows)}


def attach_analysis(db, profile, all_rows, page):
    # A grouped result must never expose evidence outside this exact scope.
    from services.ai_observation import permitted
    if not page or not permitted(profile):
        return
    visible = {r['id'] for r in all_rows}
    pending = {r['id']: r for r in page}
    for run in db.query(AIRun).filter(AIRun.state.in_(['listo','revisar'])).order_by(AIRun.created_at.desc()):
        if not run.result or not set(run.source_ids).issubset(visible):
            continue
        for key in run.source_ids:
            if key in pending:
                pending.pop(key)['analysis'] = {'id':run.id, 'result':run.result,
                                                'decision':(run.feedback or {}).get('decision')}
        if not pending:
            break


def sort_key(row):
    # Keep undated Excel notes below dated events. Break ties with ingestion time, then ID.
    occurred = row.get('occurred_at')
    recorded = row.get('recorded_at') or occurred
    def stamp(value):
        return datetime.fromisoformat(value).astimezone(timezone.utc).isoformat(timespec='microseconds')
    return ('1' if occurred else '0') + stamp(occurred or recorded) + '/' + stamp(recorded) + '/' + row['id']


def waiting_clients(rows, states):
    latest = {}
    waiting = {}
    for row in sorted(rows, key=sort_key, reverse=True):
        cid = row['client_id']
        statuses = states.get(row['id'], set())
        if statuses & {'pending', 'in_progress'}:
            waiting.setdefault(cid, dict(row, waiting_reason='Seguimiento abierto'))
        if not row.get('occurred_at') or row['direction'] not in ('Entrante', 'Saliente'):
            continue
        if row['direction']=='Saliente' and (row.get('delivery')=='failed' or row.get('outcome')=='Fallido'):
            continue
        latest.setdefault(cid, row)
    for cid, row in latest.items():
        if row['direction']!='Entrante' or states.get(row['id']):
            continue
        if cid not in waiting or sort_key(row)>sort_key(waiting[cid]):
            waiting[cid] = dict(row, waiting_reason='Sin respuesta registrada')
    return list(waiting.values())


@router.post('/manual')
def manual(payload: ManualContact, profile=Depends(current_access_profile)):
    authorize(profile, write=True)
    when = payload.occurred_at
    if when.tzinfo is None:
        when = when.replace(tzinfo=MX)
    when = when.astimezone(timezone.utc)
    if when > datetime.now(timezone.utc) + timedelta(minutes=1):
        raise HTTPException(422, 'La fecha del contacto no puede ser futura.')
    key = 'manual:' + str(payload.request_id)
    digest = sha256(payload.model_dump_json(exclude_none=True).encode()).hexdigest()
    with SessionLocal() as db:
        allowed = eligible(db, profile, payload.client_id, payload.policy)
        item = allowed.get(payload.policy)
        if not payload.policy and allowed:
            if payload.follow_intent:
                raise HTTPException(422, 'Selecciona una póliza para este seguimiento.')
            item = dict(next(iter(allowed.values())), policy='', branch='')
        if not item:
            raise HTTPException(404, 'Expediente fuera del alcance del piloto.')
        details = payload.model_dump(exclude={'request_id', 'client_id', 'policy', 'occurred_at', 'follow_intent', 'follow_due'})
        event = ContactEvent(id=key, client_id=item['client_id'], policy_number=payload.policy,
                             branch=item['branch'], username=profile.username, source='Manual',
                             occurred_at=when.replace(tzinfo=None), fingerprint=digest, details=details)
        db.add(event)
        try:
            if payload.follow_intent:
                from services.contact_cases import upsert, Create
                db.flush()
                upsert(db,profile,Create(event_id=key,client_id=payload.client_id,policy=payload.policy,
                                         intent=payload.follow_intent,note=payload.next_step,due=payload.follow_due))
            db.commit()
        except IntegrityError:
            db.rollback()
            event = db.get(ContactEvent, key)
            if not event or event.username != profile.username or event.fingerprint != digest:
                raise HTTPException(409, 'La solicitud ya se utilizó con otros datos.')
        return {'id': key}


def stage_renewal(db, policy, draft, payload, profile, result):
    """Stage with the renewal status transaction, including replay after SMTP acceptance."""
    if draft['target'] != 'client' or draft['internal_only'] or not result.get('accepted_at'):
        return
    event = record_renewal(db, policy, profile, draft['id'], result['actual_recipients'],
                   draft['sender'], payload.subject, payload.body,
                   [a['name'] for a in draft['attachments'] if a['id'] in payload.attachment_ids],
                   result['accepted_at'], result['fingerprint'])
    if event and draft.get('end_date'):
        from services.contact_cases import finish_renewal
        finish_renewal(db,profile,policy,draft['end_date'],event)


def record_renewal(db, policy, profile, token, recipients, sender, subject, body,
                   attachments, accepted_at, fingerprint):
    if (policy.insurer_id != 'metlife' or not profile.is_admin
            or not profile.can_read('contacto') or not profile.can_read('clientes')):
        return
    key = 'renewal:' + token
    if db.get(ContactEvent, key):
        return
    item = eligible(db, profile, policy.client_id, policy.policy_number).get(policy.policy_number)
    if not item or not recipients or not all(registered(item, 'Correo electrónico', r) for r in recipients):
        return
    details = {'area': 'Renovaciones', 'channel': 'Correo electrónico', 'direction': 'Saliente',
               'reason': subject, 'outcome': 'Aceptado por SMTP', 'notes': body,
               'sender': sender, 'recipient': ', '.join(recipients), 'next_step': '',
               'attachments': attachments}
    event = ContactEvent(id=key, client_id=policy.client_id, policy_number=policy.policy_number,
                        branch=item['branch'], username=profile.username, source='CRM',
                        occurred_at=datetime.fromisoformat(accepted_at).replace(tzinfo=None),
                        fingerprint=fingerprint, details=details)
    db.add(event)
    return event
