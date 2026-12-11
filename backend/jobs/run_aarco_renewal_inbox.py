"""Poll AARCO notifications and retry pending expediente uploads, never send email."""
import fcntl
import hashlib
import imaplib
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
from dotenv import load_dotenv
load_dotenv(BACKEND / '.env', override=True)
from database import SessionLocal
from services.aarco_renewal_inbox import MAILBOX, SENDER, READY, parse, process, save
from services.mail_configuration import smtp_settings_for_email_address, smtp_ssl_context
from services.client_folders import build_client_folder_drive_service

ROOT = BACKEND.parent / '.runtime' / 'aarco-renewals'


def reviewed_completion(directory):
    path = directory / 'review-resolution.json'
    if path.exists():
        result = json.loads(path.read_text())
        if result.get('documents_completed') is True:
            return result
    return None


def run():
    os.umask(0o077)
    ROOT.mkdir(parents=True, exist_ok=True)
    with (ROOT / 'run.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {'status': 'already_running'}
        settings = smtp_settings_for_email_address(MAILBOX)
        if not settings or settings['user'].lower() != MAILBOX:
            raise RuntimeError('Configura el correo de Alberto en Configuración de Mail')
        checkpoint = ROOT / 'checkpoint.json'
        previous = json.loads(checkpoint.read_text()) if checkpoint.exists() else {}
        now = datetime.now(timezone.utc)
        since = datetime.fromisoformat(previous['last_scan']) - timedelta(days=2) if previous.get('last_scan') else now - timedelta(days=90)
        errors = []
        with imaplib.IMAP4_SSL('imap.gmail.com', ssl_context=smtp_ssl_context(), timeout=45) as mailbox:
            mailbox.login(settings['user'], settings['password'])
            # Include archived messages; Gmail All Mail is discovered through SPECIAL-USE.
            status, folders = mailbox.list()
            all_mail = next((line for line in folders or [] if b'\\All' in line), None)
            folder = all_mail.rsplit(b'"', 2)[1].decode() if all_mail and all_mail.endswith(b'"') else 'INBOX'
            status, _ = mailbox.select('"' + folder + '"', readonly=True)
            if status != 'OK':
                raise RuntimeError('No se pudo abrir el buzón')
            status, data = mailbox.uid('search', None, 'FROM', '"' + SENDER + '"', 'SINCE', since.strftime('%d-%b-%Y'))
            if status != 'OK':
                raise RuntimeError('No se pudo buscar AARCO')
            validity = mailbox.response('UIDVALIDITY')[1][0].decode()
            seen = set(previous.get('seen', []))
            for uid in data[0].split():
                key = folder + ':' + validity + ':' + uid.decode()
                if key in seen:
                    continue
                status, payload = mailbox.uid('fetch', uid, '(BODY.PEEK[])')
                if status != 'OK':
                    errors.append({'uid': uid.decode(), 'error': 'No se pudo leer el mensaje'})
                    continue
                raw = next(p[1] for p in payload if isinstance(p, tuple))
                digest = hashlib.sha256(raw).hexdigest()
                directory = ROOT / 'messages' / digest
                if reviewed_completion(directory):
                    seen.add(key)
                    continue
                try:
                    parsed = parse(raw)
                    if parsed:
                        directory.mkdir(parents=True, exist_ok=True)
                        if not (directory / 'receipt.json').exists():
                            item, attachments = parsed
                            item['attachments'] = []
                            for index, (name, content, mime) in enumerate(attachments):
                                filename = f'{index:02}.pdf'
                                (directory / filename).write_bytes(content)
                                item['attachments'].append({'file': filename, 'name': name, 'sha256': hashlib.sha256(content).hexdigest()})
                            save(directory / 'receipt.json', item)
                    seen.add(key)
                except Exception as exc:
                    # Preserve unsupported renewals for inspection; do not silently consume them.
                    directory.mkdir(parents=True, exist_ok=True)
                    (directory / 'source.eml').write_bytes(raw)
                    error = {'uid': uid.decode(), 'message': digest, 'error': str(exc)[:400]}
                    review_path = directory / 'review-resolution.json'
                    if review_path.exists():
                        review = json.loads(review_path.read_text())
                        if review.get('review_reason'):
                            error['review_reason'] = review['review_reason']
                    save(directory / 'error.json', error)
                    errors.append(error)
            save(checkpoint, {'last_scan': now.isoformat() if not errors else previous.get('last_scan'), 'seen': sorted(seen)})
        results = []
        for receipt in sorted((ROOT / 'messages').glob('*/receipt.json')):
            reviewed = reviewed_completion(receipt.parent)
            if reviewed:
                results.append(reviewed)
                continue
            state_path = receipt.parent / 'state.json'
            state = json.loads(state_path.read_text()) if state_path.exists() else {}
            if state.get('status') == READY:
                results.append(state)
                continue
            item = json.loads(receipt.read_text())
            with SessionLocal() as db:
                try:
                    status = process(db, item, receipt.parent, build_client_folder_drive_service)
                except Exception as exc:
                    db.rollback()
                    status = 'Revisión manual / reintento: ' + str(exc)[:400]
            state = {'policy': item['old_policy'], 'new_policy': item['new_policy'], 'status': status, 'checked_at': now.isoformat()}
            save(state_path, state)
            results.append(state)
        # Keep unresolved format exceptions visible even after the mail ages out of the scan.
        for path in (ROOT / 'messages').glob('*/review-resolution.json'):
            if not (path.parent / 'receipt.json').exists():
                reviewed = reviewed_completion(path.parent)
                if reviewed:
                    results.append(reviewed)
        durable_errors = [json.loads(p.read_text()) for p in (ROOT / 'messages').glob('*/error.json') if not (p.parent / 'receipt.json').exists() and not reviewed_completion(p.parent)]
        errors = [e for e in errors if 'message' not in e] + durable_errors
        report = {'checked_at': now.isoformat(), 'folder': folder, 'received': len(results), 'results': results, 'errors': errors}
        save(ROOT / 'report.json', report)
        return report


if __name__ == '__main__':
    print(json.dumps(run(), ensure_ascii=False, default=str), flush=True)
