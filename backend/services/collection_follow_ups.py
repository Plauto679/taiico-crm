"""Append-only collection notes, persisted as explicit domain events in the audit log."""
from datetime import timezone
from sqlalchemy.exc import IntegrityError
from hashlib import sha256
import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, ConfigDict, model_validator

from database import AuditLog, SessionLocal, Policy, Payment
from services.auth import AccessProfile
from services.authorization import require_module_access
from services.agent_scope import profile_allows_insurer
from services.metlife_collection_base import collection_base
from services.collection_scope import collection_policy_numbers
from services import collection_observations as observations

router = APIRouter()
Insurer = Literal['Metlife', 'SURA', 'AARCO_AXA']
Branch = Literal['VIDA', 'GMM', 'GENERAL']
ACTION = 'collection_follow_up'
FOLLOW_UP_STATUSES = frozenset(['Pendiente por contactar al cliente', 'Cliente da promesa de pago', 'En espera de respuesta del cliente', 'El cliente no pagará', 'Hacer plan de pagos para el cliente', 'El cliente solicita cambios a su póliza', 'Pagado', 'Otras'])


class FollowUpInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')
    insurer: Insurer
    branch: Branch
    policy_number: str = Field(min_length=1, max_length=255)
    channel: Literal['Correo electrónico', 'WhatsApp', 'Llamada', 'Otro']
    outcome: Literal['Contacto realizado', 'Sin respuesta', 'Aviso de cancelación', 'Promesa de pago', 'Nota interna', 'Pendiente por contactar al cliente', 'Cliente da promesa de pago', 'En espera de respuesta del cliente', 'El cliente no pagará', 'Hacer plan de pagos para el cliente', 'El cliente solicita cambios a su póliza', 'Pagado', 'Otras']
    comment: str = Field(default='', max_length=5000)

    @model_validator(mode='after')
    def require_details(self):
        if self.outcome in ('Otras', 'Contacto realizado', 'Sin respuesta', 'Aviso de cancelación', 'Promesa de pago', 'Nota interna') and not self.comment:
            raise ValueError('Detalla el estatus cuando seleccionas Otras o registras una gestión anterior.')
        return self


def entity_key(insurer, branch, policy_number):
    # Stable across base reloads; insurers and Metlife branches never share notes.
    return sha256(json.dumps([insurer, branch, policy_number], ensure_ascii=False).encode()).hexdigest()


def visible_policies(insurer, branch, profile):
    if (insurer == 'Metlife') != (branch in ('VIDA', 'GMM')):
        raise HTTPException(422, 'El ramo no corresponde a la aseguradora')
    if not profile_allows_insurer(profile, insurer):
        raise HTTPException(403, 'No tienes acceso a esta aseguradora')
    if insurer == 'Metlife':
        return {str(row['# de Póliza']).strip() for row in collection_base(branch, None, None, profile, include_portal=False)}
    with SessionLocal() as db:
        query = db.query(Policy.policy_number).join(Payment).filter(
            Policy.insurer_id == ('sura' if insurer == 'SURA' else 'aarco'))
        if profile.is_agent:
            query = query.filter(Policy.policy_number.in_(tuple(collection_policy_numbers(db, insurer, profile) or ())))
        return {str(row[0]).strip() for row in query.distinct().all()}


def serialize(event):
    return {
        'id': event.id,
        'occurred_at': event.occurred_at.replace(tzinfo=timezone.utc).isoformat(),
        'username': event.username,
        'email': event.changes_json.get('email'),
        'imported_from': (event.changes_json.get('provenance') or {}).get('filename') if (event.changes_json.get('provenance') or {}).get('type') == 'collection_excel_import' else None,
        'whatsapp': event.changes_json.get('whatsapp'),
        **{key: event.changes_json[key] for key in ('policy_number', 'channel', 'outcome', 'comment')},
    }


def events_query(db):
    return db.query(AuditLog).filter(AuditLog.module == 'cobranza', AuditLog.action == ACTION,
                                    AuditLog.entity_type == 'collection_policy', AuditLog.outcome == 'exitoso')


@router.get('/follow-ups')
def get_follow_ups(
    insurer: Insurer, branch: Branch,
    policy_number: str | None = Query(None, min_length=1, max_length=255),
    profile: AccessProfile = Depends(require_module_access('cobranza')),
):
    policies = visible_policies(insurer, branch, profile)
    if policy_number is not None:
        policy_number = policy_number.strip()
        if policy_number not in policies:
            raise HTTPException(404, 'Póliza no disponible para tu usuario')
        with SessionLocal() as db:
            entries = events_query(db).filter(AuditLog.entity_id == entity_key(insurer, branch, policy_number)).order_by(
                AuditLog.occurred_at.desc(), AuditLog.id.desc()).all()
            return {'entries': [serialize(event) for event in entries], 'can_operate': profile.can_operate('cobranza'),
                'observations': observations.serialize(observations.current(db, insurer, branch, policy_number))}
    summaries = {}
    keys = [entity_key(insurer, branch, policy) for policy in policies]
    with SessionLocal() as db:
        for start in range(0, len(keys), 400):
            events = events_query(db).filter(AuditLog.entity_id.in_(keys[start:start + 400])).order_by(
                AuditLog.occurred_at.desc(), AuditLog.id.desc()).all()
            for event in events:
                policy = event.changes_json['policy_number']
                if policy not in summaries:
                    summaries[policy] = {'count': 0, 'latest': serialize(event)}
                summaries[policy]['count'] += 1
                if event.changes_json['outcome'] in FOLLOW_UP_STATUSES and 'follow_up' not in summaries[policy]:
                    summaries[policy]['follow_up'] = serialize(event)
        notes = observations.index(db, insurer, branch, policies)
    return {'summaries': summaries, 'observations': notes}


@router.post('/follow-ups', status_code=201)
def create_follow_up(payload: FollowUpInput, profile: AccessProfile = Depends(require_module_access('cobranza', operation=True))):
    return append_follow_up(payload, profile)


def append_follow_up(payload: FollowUpInput, profile: AccessProfile, *, event_id=None, provenance=None):
    if payload.policy_number not in visible_policies(payload.insurer, payload.branch, profile):
        raise HTTPException(404, 'Póliza no disponible para tu usuario')
    values = payload.model_dump()
    if provenance:
        values['provenance'] = provenance

    def replay(event):
        if event.username != profile.username or event.action != ACTION or event.changes_json != values:
            raise HTTPException(409, 'El identificador de solicitud ya se utilizó con otros datos.')
        return serialize(event)

    with SessionLocal() as db:
        if event_id:
            existing = db.get(AuditLog, event_id)
            if existing:
                return replay(existing)
        event = AuditLog(username=profile.username, module='cobranza', action=ACTION,
                         entity_type='collection_policy', entity_id=entity_key(payload.insurer, payload.branch, payload.policy_number),
                         http_method='POST', endpoint='/cobranza/follow-ups', status_code=201,
                         outcome='exitoso', changes_json=values)
        if event_id:
            event.id = event_id
        db.add(event)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            existing = db.get(AuditLog, event_id) if event_id else None
            if existing:
                return replay(existing)
            raise
        db.refresh(event)
        return serialize(event)


class ObservationInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')
    insurer: Insurer
    branch: Branch
    policy_number: str = Field(min_length=1, max_length=255)
    text: str = Field(max_length=10000)
    revision: str | None = Field(default=None, max_length=36)


@router.patch('/observations')
def update_observations(payload: ObservationInput, profile: AccessProfile = Depends(require_module_access('cobranza', operation=True))):
    if payload.policy_number not in visible_policies(payload.insurer, payload.branch, profile):
        raise HTTPException(404, 'Póliza no disponible para tu usuario')
    with SessionLocal() as db:
        event = observations.save_in_session(db, **payload.model_dump(), username=profile.username)
        db.commit()
        return observations.serialize(event)
