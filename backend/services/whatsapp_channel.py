"""Shared WhatsApp Cloud API transport and durable single-use drafts for CRM modules.

Disabled by default. A provider acceptance is not a delivery/read receipt.
"""
import json
import os
import re
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import httpx
from fastapi import HTTPException

ROOT = Path(__file__).resolve().parents[2] / '.runtime' / 'whatsapp-outbox'
CANCELLATION_TEXT = ('Hola, {0}. Tu póliza {1} de {2} está en riesgo de cancelación por falta de pago. '
                     'Por favor regulariza tu pago o comparte tu comprobante si ya pagaste. '
                     'Responde a este mensaje si necesitas apoyo. Taiico Life Advisors.')
TEMPLATES = {'cancellation': {'env': 'WHATSAPP_CANCELLATION_TEMPLATE_NAME',
                            'approval': 'WHATSAPP_CANCELLATION_TEMPLATE_APPROVED',
                            'text': CANCELLATION_TEXT, 'parameters': 3}}


def enabled(name, default='false'):
    return os.getenv(name, default).strip().lower() in {'1', 'true', 'yes'}


def phone(value):
    text = str(value or '').strip()
    if not re.fullmatch(r'\+[1-9][0-9 ()-]{7,23}', text):
        raise ValueError('Escribe el número internacional con + y código de país, por ejemplo +525512345678.')
    digits = re.sub(r'\D', '', text)
    if not 8 <= len(digits) <= 15:
        raise ValueError('El número internacional debe tener entre 8 y 15 dígitos.')
    return '+' + digits


def settings(key):
    spec = TEMPLATES[key]
    return {'token': os.getenv('WHATSAPP_ACCESS_TOKEN', '').strip(),
            'phone_id': os.getenv('WHATSAPP_PHONE_NUMBER_ID', '').strip(),
            'version': os.getenv('WHATSAPP_API_VERSION', '').strip(),
            'sender': os.getenv('WHATSAPP_SENDER_NUMBER', '').strip(),
            'template': os.getenv(spec['env'], '').strip(),
            'language': os.getenv('WHATSAPP_TEMPLATE_LANGUAGE', 'es_MX').strip(),
            'approved': enabled(spec['approval']), 'enabled': enabled('WHATSAPP_SEND_ENABLED'),
            'test_mode': enabled('WHATSAPP_TEST_MODE', 'true')}


def channel_status(key='cancellation'):
    config = settings(key)
    missing = []
    if not config['enabled']: missing.append('Activar el canal de WhatsApp de Taiico')
    if not config['token']: missing.append('Conectar las credenciales de Meta')
    if not re.fullmatch(r'\d+', config['phone_id']): missing.append('Vincular el identificador del número en Meta')
    if not re.fullmatch(r'v\d+\.\d+', config['version']): missing.append('Configurar la versión de la API')
    try: phone(config['sender'])
    except ValueError: missing.append('Registrar el número remitente de Taiico')
    if not re.fullmatch(r'[a-z0-9_]+', config['template']) or not config['approved']:
        missing.append('Configurar y aprobar la plantilla de aviso de cancelación')
    if not re.fullmatch(r'[a-z]{2}(?:_[A-Z]{2})?', config['language']): missing.append('Configurar el idioma de la plantilla')
    if config['test_mode'] and not os.getenv('WHATSAPP_TEST_ALLOWLIST', '').strip():
        missing.append('Autorizar los destinatarios de prueba')
    return {'ready': not missing, 'test_mode': config['test_mode'], 'sender': config['sender'], 'pending': missing}


def write_json(path, data):
    temporary = path.with_suffix('.tmp-' + uuid.uuid4().hex)
    with temporary.open('x', encoding='utf-8') as stream:
        os.chmod(temporary, 0o600)
        json.dump(data, stream, ensure_ascii=False)
    os.replace(temporary, path)


def prepare_draft(*, module, context, username, recipient, parameters, template_key):
    spec = TEMPLATES[template_key]
    if len(parameters) != spec['parameters'] or any(not p.strip() or len(p) > 255 or '\n' in p or '\r' in p for p in parameters):
        raise HTTPException(422, 'Los datos de la póliza no son válidos para la plantilla.')
    config = settings(template_key)
    draft = {'id': uuid.uuid4().hex, 'module': module, 'context': context, 'username': username,
             'recipient': recipient, 'parameters': parameters, 'template_key': template_key,
             'message': spec['text'].format(*parameters), 'expires_at': time.time() + 3600,
             'sender': config['sender'], 'phone_id': config['phone_id'], 'template': config['template'],
             'language': config['language']}
    directory = ROOT / draft['id']; directory.mkdir(parents=True, mode=0o700)
    write_json(directory / 'draft.json', draft)
    return draft


def load_draft(token, username, module):
    if not re.fullmatch(r'[a-f0-9]{32}', token): raise HTTPException(404, 'Borrador no disponible')
    try: draft = json.loads((ROOT / token / 'draft.json').read_text())
    except FileNotFoundError: raise HTTPException(404, 'Borrador no disponible')
    if draft['username'] != username or draft['module'] != module:
        raise HTTPException(403, 'Este borrador no pertenece a tu usuario o módulo')
    return draft


def dispatch(draft, recipient, consent):
    """Caller must authorize module/resource first. Retry recovers acceptance, never resends."""
    if consent is not True: raise HTTPException(422, 'Confirma la autorización del cliente para recibir WhatsApp.')
    try: recipient = phone(recipient)
    except ValueError as exc: raise HTTPException(422, str(exc)) from exc
    directory = ROOT / draft['id']; result_path = directory / 'result.json'
    if result_path.exists():
        result = json.loads(result_path.read_text())
        if result['recipient'] != recipient: raise HTTPException(409, 'Este borrador ya se envió a otro destinatario')
        return result
    status = channel_status(draft['template_key'])
    if not status['ready']: raise HTTPException(409, 'WhatsApp de Taiico está pendiente de configuración. No se envió ningún mensaje.')
    if draft['expires_at'] < time.time(): raise HTTPException(409, 'El borrador expiró. Prepara uno nuevo.')
    config = settings(draft['template_key'])
    if any(draft[k] != config[k] for k in ('sender', 'phone_id', 'template', 'language')):
        raise HTTPException(409, 'La configuración cambió. Prepara un nuevo aviso.')
    if config['test_mode']:
        allowlist = {re.sub(r'\D', '', p) for p in os.getenv('WHATSAPP_TEST_ALLOWLIST', '').split(',') if p.strip()}
        if recipient[1:] not in allowlist:
            raise HTTPException(422, 'Modo de pruebas: este número no está autorizado. No se envió el mensaje.')
    claim = directory / 'sending'
    try:
        fd = os.open(claim, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600); os.close(fd)
    except FileExistsError:
        raise HTTPException(409, 'Este envío ya se inició. Revisa su estado antes de preparar otro aviso.')
    payload = {'messaging_product': 'whatsapp', 'recipient_type': 'individual', 'to': recipient[1:],
               'type': 'template', 'template': {'name': config['template'], 'language': {'code': config['language']},
               'components': [{'type': 'body', 'parameters': [{'type': 'text', 'text': p} for p in draft['parameters']]}]}}
    try:
        response = httpx.post(f"https://graph.facebook.com/{config['version']}/{config['phone_id']}/messages",
                              headers={'Authorization': f"Bearer {config['token']}"}, json=payload, timeout=30)
        if 400 <= response.status_code < 500:
            claim.unlink(missing_ok=True)
            raise HTTPException(422, 'WhatsApp rechazó el envío. Revisa el número, la plantilla y la configuración del canal.')
        response.raise_for_status()
        data = response.json()
        messages = data.get('messages') or []
        message_id = messages[0].get('id') if messages else None
        if not isinstance(message_id, str) or not message_id:
            raise ValueError('Missing message ID')
    except HTTPException: raise
    except Exception as exc:
        raise HTTPException(503, 'No se pudo confirmar la aceptación de WhatsApp. No reenvíes otro aviso hasta revisar el estado; no se reintentó automáticamente.') from exc
    result = {'message_id': message_id, 'status': 'accepted', 'recipient': recipient, 'sender': config['sender'],
              'accepted_at': datetime.now(timezone.utc).isoformat(), 'username': draft['username'],
              'message': draft['message'], 'template': config['template'], 'test_mode': config['test_mode'],
              'consent_confirmed': True}
    try: write_json(result_path, result)
    except Exception as exc:
        raise HTTPException(503, 'WhatsApp aceptó el mensaje, pero no se pudo guardar el comprobante. No se reenviará este borrador; revisa el estado.') from exc
    return result
