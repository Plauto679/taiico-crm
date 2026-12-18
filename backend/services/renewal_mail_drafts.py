"""Editable manual renewal emails. Preparing a draft never sends or changes a renewal."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import smtplib
import time
import uuid
import shutil
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator

from sqlalchemy import or_
from database import SessionLocal, Policy, Renewal, Prospector, PolicyProspectorAssignment
from services.auth import AccessProfile
from services.authorization import require_module_access
from services import renovaciones as renewal
from services.renewal_documents import customer_renewal_attachments, metlife_gmm_email_attachments, UnsafeRenewalDocuments

router = APIRouter(prefix='/renovaciones/mail-drafts', tags=['renovaciones'])
access = require_module_access('renovaciones', operation=True)
DRAFT_ROOT = Path(__file__).resolve().parents[2] / '.runtime' / 'renewal-mail-drafts'
TTL = 60 * 60
MAX_BYTES = 25 * 1024 * 1024


class PrepareMail(BaseModel):
    insurer: str = Field(max_length=80)
    type: Literal['GMM', 'VIDA', 'ALL']
    policy_number: str = Field(min_length=1, max_length=160)
    target: Literal['client', 'agent', 'prospector']
    end_date: str = Field(default='', max_length=30)
    expediente: str | None = Field(default=None, max_length=2000)
    contact_email: str | None = Field(default=None, max_length=1000)
    sura_policy_id: str | None = Field(default=None, max_length=64)
    start_date: str | None = Field(default=None, max_length=10)


class SendMail(BaseModel):
    to: list[str] = Field(min_length=1, max_length=30)
    cc: list[str] = Field(default_factory=list, max_length=30)
    subject: str = Field(min_length=1, max_length=250)
    body: str = Field(min_length=1, max_length=100000)
    attachment_ids: list[str] = Field(max_length=100)
    prospector_id: str | None = Field(default=None, max_length=36)

    @field_validator('to', 'cc')
    @classmethod
    def emails(cls, values):
        cleaned = []
        for value in values:
            value = value.strip()
            if not re.fullmatch(r'[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+', value):
                raise ValueError('Introduce direcciones de correo válidas, separadas por comas.')
            if value.casefold() not in {x.casefold() for x in cleaned}:
                cleaned.append(value)
        return cleaned

    @field_validator('subject')
    @classmethod
    def subject_header(cls, value):
        if not value.strip() or '\r' in value or '\n' in value:
            raise ValueError('El asunto debe contener texto en una sola línea.')
        return value.strip()

    @field_validator('body')
    @classmethod
    def body_text(cls, value):
        if not value.strip():
            raise ValueError('Escribe el mensaje del correo.')
        return value


def write_json(path, data):
    temporary = path.with_suffix('.tmp-' + uuid.uuid4().hex)
    temporary.write_text(json.dumps(data, ensure_ascii=False))
    temporary.chmod(0o600)
    os.replace(temporary, path)


def policy_for(db, policy_id, profile, branch):
    policy = db.get(Policy, policy_id)
    if not policy or not policy.client:
        raise HTTPException(404, 'Póliza no encontrada.')
    renewal.require_renewal_policy_access(profile, policy, branch)
    return policy


def load_draft(token, profile, db):
    if not re.fullmatch(r'[a-f0-9]{32}', token):
        raise HTTPException(404, 'Borrador no encontrado.')
    directory = DRAFT_ROOT / token
    try:
        data = json.loads((directory / 'draft.json').read_text())
    except FileNotFoundError:
        raise HTTPException(404, 'Borrador no encontrado.')
    if data['username'] != profile.username:
        raise HTTPException(404, 'Borrador no encontrado.')
    if data['expires_at'] < time.time():
        raise HTTPException(410, 'El borrador ha caducado. Vuelve a preparar el correo.')
    if data.get('sura_policy_id'):
        from services.sura_manual_renewals import policy_for as sura_policy_for
        policy = sura_policy_for(db, data['sura_policy_id'], profile, data['start_date'], data['end_date'], data['client_id'])
    else:
        policy = policy_for(db, data['policy_id'], profile, data['type'])
    return directory, data, policy


def documents(link, expected_policy=None):
    """Only called with the saved policy document link, never an arbitrary request path."""
    if not link:
        return [], ''
    path = Path(link)
    if path.exists():
        files = sorted(path.iterdir()) if path.is_dir() else [path]
        files = [p for p in files if p.is_file() and not p.name.startswith('.') and not p.is_symlink()]
        if len(files) > 100 or sum(p.stat().st_size for p in files) > MAX_BYTES:
            raise UnsafeRenewalDocuments('El expediente excede el límite de adjuntos (25 MB / 100 archivos).')
        return [{'name': p.name, 'content': p.read_bytes()} for p in files], ''
    if renewal.drive_file_id_from_url(link):
        return renewal.drive_folder_attachments(link, expected_policy=expected_policy), ''
    if link.startswith('https://'):
        return [], '\n\nLink al expediente: ' + link
    raise UnsafeRenewalDocuments('No se pudo abrir el expediente guardado. Revisa su enlace antes de preparar el correo.')


def prospector_contacts(db, policy_id, deadline):
    people = (db.query(Prospector).join(PolicyProspectorAssignment, PolicyProspectorAssignment.prospector_id == Prospector.id)
              .filter(PolicyProspectorAssignment.policy_id == policy_id,
                      PolicyProspectorAssignment.is_active.is_(True), Prospector.is_active.is_(True),
                      PolicyProspectorAssignment.effective_from <= deadline,
                      or_(PolicyProspectorAssignment.effective_to.is_(None), PolicyProspectorAssignment.effective_to >= deadline))
              .distinct().order_by(Prospector.name).all())
    return [{'id': p.id, 'name': p.name, 'email': (p.email or '').strip()} for p in people]


def draft_agent_contact(policy, branch, deadline, profile):
    from services.agentes import renewal_agent_contact
    if getattr(policy, 'sura_emission', False):
        from services.sura_manual_renewals import agent_contact
        return agent_contact(policy)
    if renewal.format_date(policy.effective_end_date) != deadline:
        raise HTTPException(409, 'La vigencia no coincide con la póliza registrada. Revisa la fecha antes de enviar.')
    if policy.insurer_id == 'metlife' and branch in ('GMM', 'VIDA'):
        if not policy.product or policy.product.branch.upper() != branch:
            raise HTTPException(409, 'Cambió el ramo de la póliza. Actualiza la tabla.')
        index = renewal.metlife_vida_agents() if branch == 'VIDA' else renewal.metlife_gmm_agents()
        row = index.get((policy.policy_number.strip(), deadline), {})
        if row.get('AGENT_CONFLICT'):
            raise HTTPException(422, 'Hay varias claves de agente para la misma póliza y vigencia.')
        return renewal_agent_contact('METLIFE', str(row.get('AGENTE') or ''), profile)
    if policy.insurer_id in ('aarco', 'axa') and branch == 'ALL':
        from services.aarco_base_loads import AARCO_PATHS, read_rows, as_date, text
        _, rows = read_rows(AARCO_PATHS['RENOVACIONES'])
        matches = [r for r in rows.values() if r['POLIZA'] == policy.policy_number
                   and as_date(r['FIN VIGENCIA']).isoformat() == deadline]
        if len(matches) != 1:
            raise HTTPException(422, 'No se identificó una renovación única en AARCO & AXA.')
        return renewal_agent_contact('AARCO_AXA', text(matches[0].get('AGENTE')), profile)
    raise HTTPException(422, 'La póliza seleccionada no admite envío al agente.')


@router.post('')
def prepare(payload: PrepareMail, profile: AccessProfile = Depends(access)):
    with SessionLocal() as db:
        if payload.sura_policy_id:
            if payload.insurer.strip().upper() != 'SURA' or payload.type != 'ALL':
                raise HTTPException(422, 'La póliza seleccionada corresponde a SURA')
            from services.sura_manual_renewals import policy_for as sura_policy_for
            policy = sura_policy_for(db, payload.sura_policy_id, profile, payload.start_date, payload.end_date)
        else:
            matches = db.query(Policy).filter(Policy.policy_number == payload.policy_number.strip()).all()
            insurer = payload.insurer.strip().upper()
            insurer_ids = {'METLIFE': {'metlife'}, 'SURA': {'sura'}, 'PROMOTORIA SURA': {'sura'},
                           'AARCO_AXA': {'aarco', 'axa'}, 'AARCO': {'aarco', 'axa'}, 'AXA': {'aarco', 'axa'}}.get(insurer, set())
            matches = [p for p in matches if p.insurer_id in insurer_ids]
            if len(matches) != 1:
                raise HTTPException(404, 'No se encontró una póliza única para esta aseguradora.')
            policy = policy_for(db, matches[0].id, profile, payload.type)
        if policy.insurer_id == 'metlife' and (not policy.product or policy.product.branch.upper() != payload.type):
            raise HTTPException(422, 'El ramo no coincide con la póliza seleccionada.')
        link = str(policy.document_link or '').strip().strip("'\"")
        requested_link = str(payload.expediente or '').strip().strip("'\"")
        if requested_link and requested_link != link:
            raise HTTPException(409, 'Guarda el enlace del expediente antes de preparar el correo.')
        deadline = payload.end_date or renewal.format_date(policy.effective_end_date)
        try:
            deadline = date.fromisoformat(deadline).isoformat()
        except (ValueError, TypeError):
            raise HTTPException(422, 'La fecha de vencimiento debe tener formato AAAA-MM-DD.')
        settings = renewal.manual_renewal_smtp_settings(profile.username)
        client_name = policy.client.full_name
        agent_name = None
        prospectors = []
        prospector_id = None
        contact = None
        if payload.target == 'agent':
            contact = draft_agent_contact(policy, payload.type, deadline, profile)
            intended_email = contact['email']
            agent_name = ' · '.join(filter(None, [contact['name'], contact['code']]))
            if policy.insurer_id == 'metlife' and payload.type == 'GMM':
                body = renewal.build_metlife_gmm_agent_email_body(contact['name'], client_name, policy.client.email or '', policy.policy_number, deadline)
            else:
                label = {'sura': 'SURA', 'metlife': 'MetLife Vida'}.get(policy.insurer_id, 'AARCO & AXA')
                body = (f"Buen día, {contact['name']}.\n\n"
                        f"Comparto la información de renovación de la póliza {label} {policy.policy_number} "
                        f"de {client_name}, con fin de vigencia el {deadline}.\n\n"
                        "Quedamos atentos a cualquier duda.\n\nAtentamente,\nTaiico Life Advisors")
        elif payload.target == 'prospector':
            prospectors = draft_prospectors(db, policy, deadline)
            if not prospectors:
                raise HTTPException(422, 'La póliza no tiene un prospectador activo asignado para esta vigencia. Revisa la asignación en Prospectadores.')
            person = prospectors[0] if len(prospectors) == 1 else None
            prospector_id = person['id'] if person else None
            intended_email = person['email'] if person else ''
            body = (f'Buen día,\n\nComparto la renovación de la póliza {policy.policy_number} de {client_name}, '
                    f'con fecha de fin de vigencia {deadline}, para tu seguimiento.\n\n'
                    'Quedamos atentos a cualquier duda.\n\nAtentamente,\nTaiico Life Advisors')
        else:
            intended_email = payload.contact_email or policy.client.email or ''
            body = renewal.build_metlife_gmm_renewal_email_body(client_name, intended_email, policy.policy_number, deadline) if policy.insurer_id == 'metlife' and payload.type == 'GMM' else (
                f'Buen día,\n\nComparto la renovación de la póliza {policy.policy_number}, con fecha de fin de vigencia {deadline}.\n\n'
                'Quedamos atentos a cualquier duda.\n\nAtentamente,\nTaiico Life Advisors')
        to = renewal.renewal_email_recipients(intended_email)
        internal_only = os.getenv('RENEWAL_EMAIL_INTERNAL_ONLY', 'true').lower() in {'1','true','yes'}
        cc = renewal.renewal_agent_email_cc_recipients(to) if payload.target == 'agent' else renewal.renewal_email_cc_recipients(to)
        try:
            items, link_text = documents(link, policy.policy_number if policy.insurer_id == 'metlife' else None)
            items = metlife_gmm_email_attachments(items) if policy.insurer_id == 'metlife' and payload.type == 'GMM' else customer_renewal_attachments(items)
        except (UnsafeRenewalDocuments, renewal.DriveAttachmentError) as exc:
            raise HTTPException(422, str(exc)) from exc
        # Reclaim expired attachment snapshots on the next preparation. Never
        # remove a draft while a delivery may still be in progress.
        if DRAFT_ROOT.exists():
            for old in DRAFT_ROOT.iterdir():
                if old.is_dir() and not old.is_symlink() and re.fullmatch(r'[a-f0-9]{32}', old.name) and old.stat().st_mtime < time.time() - 86400:
                    shutil.rmtree(old, ignore_errors=True)
        token = uuid.uuid4().hex
        directory = DRAFT_ROOT / token
        directory.mkdir(mode=0o700, parents=True)
        attachments = []
        for index, item in enumerate(items):
            attachment_id = str(index)
            file_path = directory / (attachment_id + '.bin')
            file_path.write_bytes(item['content']); file_path.chmod(0o600)
            attachments.append({'id': attachment_id, 'name': item['name'], 'size': len(item['content']),
                                'mime_type': item['mime_type'], 'sha256': hashlib.sha256(item['content']).hexdigest()})
        result = {'id': token, 'target': payload.target, 'policy_number': policy.policy_number,
                  'client_name': client_name, 'agent_name': agent_name, 'sender': settings['sender'],
                  'sender_source': settings.get('sender_source', 'user_configuration'), 'prospector_options': prospectors, 'prospector_id': prospector_id,
                  'to': to, 'cc': cc, 'subject': f'Renovación Metlife GMM - {client_name}' if policy.insurer_id == 'metlife' and payload.type == 'GMM' else f'Renovación {policy.policy_number} - {client_name}',
                  'body': body + link_text, 'attachments': attachments, 'internal_only': internal_only,
                  'expires_at': time.time() + TTL, 'end_date': deadline}
        if contact and not contact['email'] and not internal_only:
            from services.agentes import can_save_agent_email
            result['save_agent_email'] = can_save_agent_email(profile, contact)
            result['create_agent_on_send'] = result['save_agent_email'] and bool(contact.get('new'))
        write_json(directory / 'draft.json', {**result, 'username': profile.username, 'policy_id': policy.id, 'type': payload.type,
            'sura_policy_id': payload.sura_policy_id, 'agent_contact': contact, 'start_date': payload.start_date, 'client_id': policy.client.id})
        return result


@router.get('/{token}/attachments/{attachment_id}')
def attachment(token: str, attachment_id: str, profile: AccessProfile = Depends(access)):
    with SessionLocal() as db:
        directory, draft, _ = load_draft(token, profile, db)
        item = next((a for a in draft['attachments'] if a['id'] == attachment_id), None)
        if not item:
            raise HTTPException(404, 'Adjunto no encontrado.')
        content = (directory / (item['id'] + '.bin')).read_bytes()
        from urllib.parse import quote
        return Response(content, media_type=item['mime_type'], headers={
            'Content-Disposition': "attachment; filename*=UTF-8''" + quote(item['name']), 'Cache-Control': 'no-store',
        })


def mark_sent(db, policy, target, deadline):
    deadline = date.fromisoformat(deadline)
    item = db.query(Renewal).filter(Renewal.original_policy_id == policy.id, Renewal.renewal_deadline == deadline).first()
    if item is None:
        item = Renewal(original_policy_id=policy.id, client_id=policy.client_id,
                       renewal_deadline=deadline, status='in_progress')
        db.add(item)
    item.insurer_response = {'agent': renewal.AGENT_RENEWAL_EMAIL_STATUS, 'prospector': 'Enviado al prospectador', 'client': renewal.MANUAL_RENEWAL_EMAIL_STATUS}[target]
    db.commit()


def draft_prospectors(db, policy, deadline):
    if getattr(policy, 'sura_emission', False):
        from services.sura_manual_renewals import prospectors
        return prospectors(db, policy)
    return prospector_contacts(db, policy.id, date.fromisoformat(deadline))


def mark_draft_sent(db, policy, draft, profile, recipients):
    if getattr(policy, 'sura_emission', False):
        from services.sura_manual_renewals import mark_sent as mark_sura_sent
        return mark_sura_sent(db, policy, draft['target'], profile.username, recipients)
    return mark_sent(db, policy, draft['target'], draft['end_date'])


def save_agent_email_after_delivery(draft, result, profile, result_path):
    if (not draft.get('save_agent_email') or draft['internal_only'] or not result.get('accepted_at')
            or 'agent_email_saved' in result or len(result['actual_recipients']) != 1):
        return
    from services.agentes import save_missing_agent_email
    try:
        result['agent_email_saved'] = save_missing_agent_email(
            profile, draft.get('agent_contact') or draft['sura_agent'], result['actual_recipients'][0])
    except Exception:
        # An accepted email must never be retried because Drive was unavailable.
        logging.getLogger(__name__).exception('No se pudo guardar el correo del agente')
        result['agent_email_saved'] = False
    write_json(result_path, result)


@router.post('/{token}/send')
def send(token: str, payload: SendMail, profile: AccessProfile = Depends(access)):
    with SessionLocal() as db:
        directory, draft, policy = load_draft(token, profile, db)
        fingerprint = hashlib.sha256(payload.model_dump_json().encode()).hexdigest()
        result_path = directory / 'result.json'
        if result_path.exists():
            result = json.loads(result_path.read_text())
            if result['fingerprint'] != fingerprint:
                raise HTTPException(409, 'Este borrador ya se envió. No se enviará otra versión.')
            if not result.get('status_saved'):
                if result.get('accepted_at'):
                    from services.contact_history import stage_renewal
                    stage_renewal(db, policy, draft, payload, profile, result)
                mark_draft_sent(db, policy, draft, profile, result['actual_recipients'])
                result['status_saved'] = True
                write_json(result_path, result)
            save_agent_email_after_delivery(draft, result, profile, result_path)
            return result
        if draft['target'] == 'agent':
            expected = draft.get('agent_contact') or draft.get('sura_agent')
            if not expected or draft_agent_contact(policy, draft['type'], draft['end_date'], profile) != expected:
                raise HTTPException(409, 'El agente o su correo cambió. Vuelve a preparar el borrador.')
        if draft['target'] == 'prospector':
            selected = payload.prospector_id or draft.get('prospector_id')
            available_prospectors = {p['id'] for p in draft.get('prospector_options', [])}
            current_prospectors = {p['id'] for p in draft_prospectors(db, policy, draft['end_date'])}
            if not selected or selected not in available_prospectors or selected not in current_prospectors:
                raise HTTPException(409, 'Selecciona un prospectador vigente de la póliza. Si cambió su asignación, vuelve a preparar el correo.')
        ids = set(payload.attachment_ids)
        available = {a['id']: a for a in draft['attachments']}
        if not ids.issubset(available):
            raise HTTPException(422, 'Hay adjuntos que no pertenecen a este borrador.')
        to = payload.to
        cc = [x for x in payload.cc if x.casefold() not in {v.casefold() for v in to}]
        if renewal.renewal_email_recipients(','.join(to)) != to:
            raise HTTPException(409, 'La configuración de destinatarios cambió. Vuelve a preparar el correo.')
        internal_only = os.getenv('RENEWAL_EMAIL_INTERNAL_ONLY', 'true').lower() in {'1','true','yes'}
        if internal_only != draft['internal_only'] or internal_only and cc != draft['cc']:
            raise HTTPException(409, 'La configuración de envío interno no permite modificar los destinatarios.')
        from services.agent_communications import filter_recipients
        if filter_recipients(to) != to or filter_recipients(cc) != cc:
            raise HTTPException(422, 'Un destinatario tiene desactivadas las comunicaciones. Revisa Para y CC.')
        settings = renewal.manual_renewal_smtp_settings(profile.username)
        if settings['sender'] != draft['sender']:
            raise HTTPException(409, 'El remitente configurado cambió. Vuelve a preparar el correo.')
        attachments = []
        for item in draft['attachments']:
            if item['id'] not in ids:
                continue
            content = (directory / (item['id'] + '.bin')).read_bytes()
            if hashlib.sha256(content).hexdigest() != item['sha256']:
                raise HTTPException(409, 'Un adjunto cambió. Vuelve a preparar el correo.')
            attachments.append({'name': item['name'], 'mime_type': item['mime_type'], 'content': content})
        claim = directory / 'sending'
        try:
            fd = os.open(claim, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)
        except FileExistsError:
            raise HTTPException(409, 'Este envío ya se inició. Revisa Enviados antes de preparar otro correo.')
        try:
            renewal.send_email_smtp(payload.subject, payload.body, to, attachments, cc_recipients=cc, settings=settings)
        except smtplib.SMTPAuthenticationError as exc:
            claim.unlink(missing_ok=True)
            raise HTTPException(422, 'La cuenta remitente rechazó la autenticación. Revisa su configuración.') from exc
        except Exception as exc:
            raise HTTPException(503, 'No se pudo confirmar la entrega. Revisa Enviados antes de preparar otro correo; no se reintentó automáticamente.') from exc
        result = {'message': 'Correo enviado', 'actual_recipients': to, 'cc_recipients': cc,
                  'attachment_count': len(attachments), 'fingerprint': fingerprint,
                  'accepted_at': datetime.now(timezone.utc).isoformat()}
        # Persist SMTP acceptance before committing the renewal to prevent duplicate
        # delivery if a database failure or a lost HTTP response triggers a retry.
        write_json(result_path, result)
        from services.contact_history import stage_renewal
        stage_renewal(db, policy, draft, payload, profile, result)
        mark_draft_sent(db, policy, draft, profile, result['actual_recipients'])
        result['status_saved'] = True
        write_json(result_path, result)
        save_agent_email_after_delivery(draft, result, profile, result_path)
        return result
