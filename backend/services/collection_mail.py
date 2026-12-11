"""Reviewed cancellation notices with durable, single-use delivery drafts."""
import json
import os
import re
import smtplib
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from database import AuditLog, Policy, SessionLocal
from services import collection_follow_ups as history
from services.authorization import require_module_access
from services.renovaciones import manual_renewal_smtp_settings, send_email_smtp
from services.agent_communications import filter_recipients

router = APIRouter()
ROOT = Path(__file__).resolve().parents[2] / '.runtime' / 'collection-mail-drafts'
access = require_module_access('cobranza', operation=True)


class Prepare(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')
    insurer: history.Insurer
    branch: history.Branch
    policy_number: str = Field(min_length=1, max_length=255)


class Send(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')
    to: str = Field(min_length=1, max_length=254)
    subject: str = Field(min_length=1, max_length=250)
    body: str = Field(min_length=1, max_length=10000)

    @field_validator('to')
    @classmethod
    def email(cls, value):
        if not re.fullmatch(r'[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+', value):
            raise ValueError('Introduce un correo válido del cliente.')
        return value

    @field_validator('subject')
    @classmethod
    def header(cls, value):
        if '\r' in value or '\n' in value:
            raise ValueError('El asunto debe ocupar una sola línea.')
        return value


def write_json(path, data):
    temp = path.with_suffix('.tmp-' + uuid.uuid4().hex)
    with temp.open('x', encoding='utf-8') as stream:
        os.chmod(temp, 0o600)
        json.dump(data, stream, ensure_ascii=False)
    os.replace(temp, path)


def check_policy(data, profile):
    if data['policy_number'] not in history.visible_policies(data['insurer'], data['branch'], profile):
        raise HTTPException(404, 'Póliza no disponible para tu usuario')


@router.post('/cancellation-mail')
def prepare(payload: Prepare, profile=Depends(access)):
    data = payload.model_dump()
    check_policy(data, profile)
    settings = manual_renewal_smtp_settings(profile.username)
    insurer_id = {'Metlife': 'metlife', 'SURA': 'sura', 'AARCO_AXA': 'aarco'}[payload.insurer]
    with SessionLocal() as db:
        matches = db.query(Policy).filter(Policy.insurer_id == insurer_id, Policy.policy_number == payload.policy_number).all()
        if payload.insurer == 'Metlife':
            matches = [p for p in matches if p.product and p.product.branch.upper() == payload.branch]
        client = matches[0].client if len(matches) == 1 else None
        name = client.full_name if client else ''
        recipient = client.email or '' if client else ''
    token = uuid.uuid4().hex
    directory = ROOT / token
    directory.mkdir(parents=True, mode=0o700)
    draft = {**data, 'id': token, 'username': profile.username, 'sender': settings['sender'],
             'to': recipient, 'subject': f'Aviso de posible cancelación de póliza {payload.policy_number}',
             'body': f'Hola {name or "estimado cliente"},\n\n'
                     f'Te contactamos respecto a tu póliza {payload.policy_number} de {payload.insurer}. '
                     'Tu póliza está en riesgo de cancelación por falta de pago. '
                     'Te pedimos regularizar el pago a la brevedad para evitar la interrupción de tu cobertura.\n\n'
                     'Si ya realizaste el pago, por favor compártenos tu comprobante para verificar su aplicación. '
                     'Si necesitas apoyo, responde a este correo y con gusto te ayudaremos.\n\n'
                     'Atentamente,\nTaiico Life Advisors',
             'expires_at': time.time() + 3600}
    write_json(directory / 'draft.json', draft)
    return {k: v for k, v in draft.items() if k != 'username'}


def record_delivery(draft, result):
    # Same primary key makes retrying persistence safe after a lost response.
    with SessionLocal() as db:
        event = db.get(AuditLog, draft['id'])
        if not event:
            event = AuditLog(id=draft['id'], username=draft['username'], module='cobranza', action=history.ACTION,
                entity_type='collection_policy', entity_id=history.entity_key(draft['insurer'], draft['branch'], draft['policy_number']),
                http_method='POST', endpoint='/cobranza/cancellation-mail/send', status_code=200, outcome='exitoso',
                occurred_at=datetime.fromisoformat(result['sent_at']).replace(tzinfo=None),
                changes_json={**{k: draft[k] for k in ('insurer', 'branch', 'policy_number')},
                    'channel': 'Correo electrónico', 'outcome': 'Aviso de cancelación',
                    'comment': f"Correo enviado a {result['to']}\nAsunto: {result['subject']}\n\n{result['body']}",
                    'email': {'to': result['to'], 'sender': draft['sender'], 'subject': result['subject'], 'status': 'accepted'}})
            db.add(event)
            try:
                db.commit()
            except Exception:
                db.rollback()
                event = db.get(AuditLog, draft['id'])
                if not event:
                    raise
            db.refresh(event)
        return history.serialize(event)


@router.post('/cancellation-mail/{token}/send')
def send(token: str, payload: Send, profile=Depends(access)):
    if not re.fullmatch(r'[a-f0-9]{32}', token):
        raise HTTPException(404, 'Borrador no disponible')
    directory = ROOT / token
    try:
        draft = json.loads((directory / 'draft.json').read_text())
    except FileNotFoundError:
        raise HTTPException(404, 'Borrador no disponible')
    if draft['username'] != profile.username:
        raise HTTPException(403, 'Este borrador pertenece a otro usuario')
    check_policy(draft, profile)
    result_path = directory / 'result.json'
    if result_path.exists():
        result = json.loads(result_path.read_text())
        if any(result[k] != payload.model_dump()[k] for k in ('to', 'subject', 'body')):
            raise HTTPException(409, 'Este borrador ya fue enviado con otro contenido')
        return record_delivery(draft, result)
    if draft['expires_at'] < time.time():
        raise HTTPException(409, 'El borrador expiró. Prepara un nuevo aviso.')
    settings = manual_renewal_smtp_settings(profile.username)
    if settings['sender'] != draft['sender']:
        raise HTTPException(409, 'Cambió la cuenta remitente. Prepara un nuevo aviso.')
    if filter_recipients([payload.to]) != [payload.to]:
        raise HTTPException(422, 'El destinatario tiene desactivadas las comunicaciones.')
    claim = directory / 'sending'
    try:
        fd = os.open(claim, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
    except FileExistsError:
        raise HTTPException(409, 'El envío ya se inició. Revisa Enviados antes de preparar otro aviso.')
    try:
        send_email_smtp(payload.subject, payload.body, [payload.to], cc_recipients=[], settings=settings)
    except (smtplib.SMTPAuthenticationError, smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused, smtplib.SMTPDataError) as exc:
        claim.unlink(missing_ok=True)
        raise HTTPException(422, 'El servidor rechazó el correo. Revisa el destinatario y tu Configuración de Mail.') from exc
    except Exception as exc:
        raise HTTPException(503, 'No se pudo confirmar el envío. Revisa Enviados antes de preparar otro aviso; no se reenvió automáticamente.') from exc
    result = {**payload.model_dump(), 'sent_at': datetime.now(timezone.utc).isoformat()}
    try:
        write_json(result_path, result)
    except Exception as exc:
        raise HTTPException(503, 'El correo fue aceptado, pero no se pudo guardar su comprobante. Revisa Enviados; este borrador no se reenviará.') from exc
    try:
        return record_delivery(draft, result)
    except Exception as exc:
        raise HTTPException(503, 'El correo fue aceptado, pero falta registrar la bitácora. Reintenta este mismo envío para recuperar el registro sin reenviar el correo.') from exc
