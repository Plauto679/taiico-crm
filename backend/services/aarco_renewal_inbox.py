"""Read-only AARCO mail intake. Durable private spool; no outgoing mail."""
import email.policy
import hashlib
import html
import io
import json
import re
import unicodedata
from datetime import datetime
from email import message_from_bytes
from email.utils import parseaddr
from pathlib import Path

from pypdf import PdfReader
from database import Client, Policy, Renewal
from services.renewal_expediente import ensure_folder, upload_files
from services.client_folders import client_folder_creation_lock, valid_client_rfc
from services.client_expediente import ensure_client_expediente

MAILBOX = 'alberto.alfaro@taiico.com'
SENDER = 'notificaciones@aarco3030.net'
WAITING = 'En espera de expediente único del cliente'
READY = 'Documentación de renovación recibida'


def normalize(value):
    return ''.join(c for c in unicodedata.normalize('NFKD', value or '').upper() if not unicodedata.combining(c))


def name_key(value):
    return sorted(re.findall(r'[A-Z0-9]+', normalize(value)))


def save(path, value):
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str))
    temp.chmod(0o600)
    temp.replace(path)


def parse(raw):
    msg = message_from_bytes(raw, policy=email.policy.default)
    if parseaddr(str(msg['From']))[1].lower() != SENDER:
        return None
    subject = normalize(str(msg['Subject']))
    body = msg.get_body(preferencelist=('html', 'plain'))
    if body is None:
        return None
    text = re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', body.get_content())))
    normalized = normalize(text)
    if not re.match(r'^RE\s*-\s*ENVDIGITAL\s*-', subject) or 'SOLICITUD DE RENOVACION RECIBIDA EN AARCO EN ENVIO DIGITAL' not in normalized:
        return None
    old = re.search(r'NO\. POLIZA ANTERIOR:\s*([A-Z0-9-]+)', normalized)
    holder = re.search(r'CONTRATANTE:\s*(.+?)\s*-\s*([A-ZÑ&]{3,4}\d{6}[A-Z0-9]{3})\b', normalized)
    dates = re.search(r'VIGENCIA DEL:\s*(\d{2}/\d{2}/\d{4})\s*AL:\s*(\d{2}/\d{2}/\d{4})', normalized)
    if not all((old, holder, dates)):
        raise ValueError('Renovación sin póliza anterior, RFC o vigencia legibles')
    start, end = [datetime.strptime(v, '%d/%m/%Y').date() for v in dates.groups()]
    if end <= start:
        raise ValueError('Vigencia inválida')
    files = []
    for part in msg.iter_attachments():
        name = part.get_filename()
        if not name:
            continue
        if Path(name).name != name or '\\' in name or any(ord(c) < 32 for c in name):
            raise ValueError('Nombre de adjunto inválido')
        content = part.get_payload(decode=True)
        if not content or not content.startswith(b'%PDF'):
            raise ValueError('Adjunto no PDF: revisión manual necesaria')
        files.append((name, content, 'application/pdf'))
    if not files or len(files) > 20 or sum(len(f[1]) for f in files) > 25 * 1024 * 1024 or len(set(f[0] for f in files)) != len(files):
        raise ValueError('Adjuntos ausentes, repetidos o fuera del límite')
    valid = corroborated_covers(files, holder[2], start, end)
    if len(valid) != 1:
        raise ValueError('No se corroboró una carátula única con RFC, póliza y vigencia')
    return {'message_id': str(msg['Message-ID'] or ''), 'subject': str(msg['Subject']), 'old_policy': old[1],
            'new_policy': valid[0], 'name': holder[1], 'rfc': holder[2], 'start': start.isoformat(), 'end': end.isoformat()}, files


def corroborated_covers(files, rfc, start, end):
    # Revalidate preserved PDFs before creating an identity or a folder.
    covers = [(n, b) for n, b, _ in files if re.fullmatch(r'[A-Za-z0-9-]+\.pdf', n, re.I) and re.search(r'\d{6}', n)]
    valid = []
    for name, content in covers:
        pdf = normalize('\n'.join(p.extract_text() or '' for p in PdfReader(io.BytesIO(content)).pages))
        number = name[:-4]
        def has_date(day):
            month = ['JAN','FEB','MAR','APR','MAY','JUN','JUL','AUG','SEP','OCT','NOV','DEC'][day.month-1]
            return any(v in pdf for v in (day.strftime('%d/%m/%Y'), f'{day.day:02}/{month}/{day.year}'))
        if rfc in pdf and re.search(r'(?<!\w)' + (r'0*' + re.escape(number.lstrip('0')) if number.isdigit() else re.escape(number)) + r'(?!\w)', pdf) and has_date(start) and has_date(end):
            valid.append(number)
    return valid


def process(db, item, directory, service_factory):
    policies = db.query(Policy).filter_by(insurer_id='aarco', policy_number=item['old_policy']).all()
    policies = [p for p in policies if p.effective_end_date and p.effective_end_date.isoformat() == item['start']]
    if len(policies) != 1:
        return 'Revisión manual: póliza anterior o vigencia sin correspondencia única'
    policy = policies[0]
    client = policy.client
    if not client or client.status == 'inactive' or policy.status == 'cancelled':
        return 'Revisión manual: cliente o póliza inactivos'
    if (client.rfc and normalize(client.rfc).strip() != item['rfc']) or name_key(client.full_name) != name_key(item['name']):
        return 'Revisión manual: identidad del cliente no coincide'
    renewals = db.query(Renewal).filter_by(original_policy_id=policy.id, renewal_deadline=policy.effective_end_date).all()
    if len(renewals) != 1:
        return 'Revisión manual: renovación sin correspondencia única'
    renewal = renewals[0]
    # Preserve manually closed/sent cases and surface the received documents for review.
    if renewal.insurer_response not in (None, '', WAITING, READY, 'Revision Manual Necesaria', 'VIGENTE', 'NUEVA'):
        return 'Revisión manual: renovación con estatus previo ' + renewal.insurer_response
    renewal.requested_modifications = {**(renewal.requested_modifications or {}), 'aarco_mail': item, 'aarco_previous_status': (renewal.requested_modifications or {}).get('aarco_previous_status', renewal.insurer_response)}
    rfc = normalize(item['rfc']).strip()
    if not valid_client_rfc(rfc) or rfc in {'XAXX010101000', 'XEXX010101000'}:
        return 'Revisión manual: RFC inválido o genérico'
    # Identity must be unique even when another client has no folder yet.
    others = [c for c in db.query(Client).all() if c.id != client.id
              and (normalize(c.rfc).strip() == rfc or name_key(c.full_name) == name_key(client.full_name))]
    if others:
        return 'Revisión manual: otro cliente comparte RFC o nombre; revisar duplicados'
    files = []
    for attachment in item['attachments']:
        filename = attachment['file']
        if Path(filename).name != filename or "\\" in filename:
            raise ValueError('Ruta de adjunto inválida')
        content = (directory / filename).read_bytes()
        if hashlib.sha256(content).hexdigest() != attachment['sha256']:
            raise ValueError('El adjunto conservado cambió: revisión manual necesaria')
        files.append((attachment['name'], content, 'application/pdf'))
    dates = [datetime.fromisoformat(item[k]).date() for k in ('start', 'end')]
    if corroborated_covers(files, rfc, *dates) != [item['new_policy']]:
        return 'Revisión manual: carátula conservada no confirma RFC, póliza y vigencia'
    with client_folder_creation_lock(rfc):
        service = service_factory()
        previous_rfc = client.rfc
        client.rfc = rfc
        try:
            ensure_client_expediente(client, service)
        except Exception:
            client.rfc = previous_rfc
            raise
        client.identity_status = 'identified'
        renewal.requested_modifications = {**renewal.requested_modifications,
            'aarco_identity_evidence': {'rfc': rfc, 'previous_rfc': previous_rfc,
                'source': 'caratula_pdf', 'message_id': item.get('message_id'),
                'attachments': item['attachments']}}
        db.commit()
        folder = ensure_folder(service, policy)
        policy.document_link = f"https://drive.google.com/drive/folders/{folder['id']}"
        db.commit()
        results = upload_files(service, folder['id'], files)
        if not all(r['ok'] for r in results):
            return 'Carga incompleta: se reintentará sin sobrescribir archivos'
        renewal.insurer_response = READY
        db.commit()
        return READY
