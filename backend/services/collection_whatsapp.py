"""Collection adapter for the shared WhatsApp channel."""
from datetime import datetime
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from database import AuditLog, Policy, SessionLocal
from services import collection_follow_ups as history, whatsapp_channel as channel
from services.collection_mail import Prepare, check_policy
from services.authorization import require_module_access

router = APIRouter()
access = require_module_access('cobranza', operation=True)


class Send(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    to: str = Field(min_length=1, max_length=30)
    consent: Literal[True]

    @field_validator('to')
    @classmethod
    def valid_phone(cls, value): return channel.phone(value)


@router.get('/whatsapp/status')
def status(profile=Depends(require_module_access('cobranza'))):
    return channel.channel_status()


@router.post('/cancellation-whatsapp')
def prepare(payload: Prepare, profile=Depends(access)):
    context = payload.model_dump(); check_policy(context, profile)
    insurer = {'Metlife': 'metlife', 'SURA': 'sura', 'AARCO_AXA': 'aarco'}[payload.insurer]
    with SessionLocal() as db:
        matches = db.query(Policy).filter(Policy.insurer_id == insurer, Policy.policy_number == payload.policy_number).all()
        if payload.insurer == 'Metlife':
            matches = [p for p in matches if p.product and (p.product.branch or '').upper() == payload.branch]
        client = matches[0].client if len(matches) == 1 else None
        name = client.full_name if client else 'estimado cliente'
        recipient = (client.phone or '') if client else ''
    draft = channel.prepare_draft(module='cobranza', context=context, username=profile.username,
        recipient=recipient, parameters=[name or 'estimado cliente', payload.policy_number, payload.insurer], template_key='cancellation')
    return {k: draft[k] for k in ('id', 'recipient', 'sender', 'message')} | {'channel': channel.channel_status()}


def record_delivery(draft, result):
    context = draft['context']
    with SessionLocal() as db:
        event = db.get(AuditLog, draft['id'])
        if not event:
            event = AuditLog(id=draft['id'], username=draft['username'], module='cobranza', action=history.ACTION,
                entity_type='collection_policy', entity_id=history.entity_key(context['insurer'], context['branch'], context['policy_number']),
                http_method='POST', endpoint='/cobranza/cancellation-whatsapp/send', status_code=200, outcome='exitoso',
                occurred_at=datetime.fromisoformat(result['accepted_at']).replace(tzinfo=None),
                changes_json={**context, 'channel': 'WhatsApp', 'outcome': 'Aviso de cancelación',
                    'comment': f"WhatsApp aceptó el aviso para {result['recipient']}. Entrega y lectura pendientes de confirmar.\n\n{result['message']}",
                    'whatsapp': result})
            db.add(event)
            try: db.commit()
            except Exception:
                db.rollback(); event = db.get(AuditLog, draft['id'])
                if not event: raise
            db.refresh(event)
        return history.serialize(event)


@router.post('/cancellation-whatsapp/{token}/send')
def send(token: str, payload: Send, profile=Depends(access)):
    draft = channel.load_draft(token, profile.username, 'cobranza')
    check_policy(draft['context'], profile)
    result = channel.dispatch(draft, payload.to, payload.consent)
    try: return record_delivery(draft, result)
    except Exception as exc:
        raise HTTPException(503, 'WhatsApp aceptó el aviso, pero falta registrar la bitácora. Reintenta este mismo borrador para recuperar el registro sin reenviar.') from exc
