"""Daily SURA renewals, durable send claims and MetLife-compatible progress report."""
import argparse
import fcntl
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
from dotenv import load_dotenv
load_dotenv(BACKEND / '.env', override=True)
from database import SessionLocal, Policy, Renewal
from adapters.sura_portal import SuraPortal, portal, load_selectors, selector_path
from services.sura_renewals import taiico_agent, match_policy, delivery_target, verify_pdf, full_key, shift_months
from services.renewal_mail_drafts import prospector_contacts
from services.renewal_expediente import ensure_folder, upload_files
from services.client_folders import build_client_folder_drive_service, client_folder_creation_lock
from services.client_expediente import ensure_client_expediente
from services.automatic_mails import automation_config
from services.renovaciones import send_email_smtp, renewal_smtp_settings, renewal_email_cc_recipients
from services.renewal_portfolio_report import build_report, deliver_report, is_closed

ROOT = BACKEND.parent / '.runtime' / 'sura-renewals'


def save(path, value):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str))
    os.chmod(tmp, 0o600)
    tmp.replace(path)


def sura_cc(recipients):
    candidates = [*renewal_email_cc_recipients(recipients), 'gilberto.gonzalez@taiico.com']
    primary = {e.lower() for e in recipients}
    return list(dict.fromkeys(e.lower() for e in candidates if e.lower() not in primary))


def notice(subject, body):
    send_email_smtp(subject=subject, body=body,
                    recipients=automation_config('renewal_agent')['recipients'],
                    cc_recipients=sura_cc(automation_config('renewal_agent')['recipients']),
                    settings=renewal_smtp_settings())


def report(db, today, journal):
    rows, unverified = [], 0
    for renewal in db.query(Renewal).join(Policy, Policy.id == Renewal.original_policy_id).filter(Policy.insurer_id == 'sura').all():
        policy = renewal.original_policy
        meta = policy.metadata_json or {}
        if not taiico_agent(meta.get('sura_agent_code', '')):
            if shift_months(today, -3) <= renewal.renewal_deadline <= today + timedelta(days=45):
                unverified += 1
            continue
        key = meta.get('sura_full_policy_number')
        entry = journal.get(f'{key}|{renewal.renewal_deadline}', {})
        rows.append({'insurer': 'SURA', 'policy_number': key or policy.policy_number,
                     'deadline': str(renewal.renewal_deadline), 'client': policy.client.full_name,
                     'agent_code': meta.get('sura_agent_code', ''), 'agent_name': 'T&M2 / Taiico',
                     'status': 'sent' if entry.get('status') == 'sent' else renewal.status,
                     'renewal_status': renewal.insurer_response or ''})
    result = build_report(rows, today, aarco=True)
    result.update(title='Informe de Renovaciones SURA', scope='SURA · cartera T&M2 / Taiico verificada')
    result['scope'] += f' · {unverified} renovaciones del CRM aún sin confirmar como cartera propia; quedan fuera del semáforo.'
    return result


def process(db, adapter, entry, policy, journal, state_file, *, dry_run):
    key = f"{entry['key']}|{entry['start']}"
    if journal.get(key, {}).get('status') in {'sent', 'sending', 'delivery_uncertain'}:
        return 'omitida: envío previo o pendiente de conciliación'
    renewals = [r for r in policy.renewals if r.renewal_deadline == entry['start']]
    if any(is_closed({'status': r.status, 'renewal_status': r.insurer_response}) for r in renewals):
        return 'omitida: ya enviada, renovada o cancelada'
    if len(renewals) > 1:
        raise ValueError('Varias renovaciones registradas para la misma vigencia.')
    people = prospector_contacts(db, policy.id, entry['start'])
    target, recipients = delivery_target(policy.client.email, people,
                                        legacy_prospector=(policy.metadata_json or {}).get('prospector', ''))
    content = adapter.download(entry, ROOT)
    verify_pdf(content, entry['key'], policy.client.rfc, entry['start'], entry['end'])
    if dry_run:
        return f'verificada: envío a {target} ({len(recipients)} destinatarios)'
    policy.metadata_json = {**(policy.metadata_json or {}), 'sura_full_policy_number': entry['key'], 'sura_agent_code': entry['agent']}
    if not renewals:
        db.add(Renewal(original_policy_id=policy.id, client_id=policy.client_id, renewal_deadline=entry['start']))
    db.commit()
    renewals = [r for r in policy.renewals if r.renewal_deadline == entry['start']]
    with client_folder_creation_lock(policy.client.rfc):
        drive = build_client_folder_drive_service()
        ensure_client_expediente(policy.client, drive)
        folder = ensure_folder(drive, policy)
        policy.document_link = f"https://drive.google.com/drive/folders/{folder['id']}"
        db.commit()
        name = f"SURA-{entry['key']}-{entry['start']}.pdf"
        uploaded = upload_files(drive, folder['id'], [(name, content, 'application/pdf')])
        if not all(item['ok'] for item in uploaded):
            raise ValueError('La carga a Drive quedó pendiente; no se envió el correo.')
    cc_recipients = sura_cc(recipients)
    journal[key] = {'status': 'sending', 'cc_recipients': cc_recipients, 'recipients': recipients, 'target': target,
                    'folder': policy.document_link, 'started_at': datetime.now().isoformat()}
    save(state_file, journal)  # Claim BEFORE SMTP; even a crash must not resend.
    try:
        send_email_smtp(subject=f"Renovación SURA · póliza {entry['key']}",
                        body=f"Hola,\n\nAdjuntamos la renovación SURA de {policy.client.full_name}, póliza {entry['key']}, con vigencia del {entry['start']:%d/%m/%Y} al {entry['end']:%d/%m/%Y}.\n\nQuedamos atentos a cualquier duda.\nEquipo Taiico",
                        recipients=recipients, cc_recipients=cc_recipients,
                        settings=renewal_smtp_settings(), attachments=[{'name': name, 'content': content, 'mime_type': 'application/pdf'}])
    except Exception:
        journal[key]['status'] = 'delivery_uncertain'
        save(state_file, journal)
        raise
    journal[key]['status'] = 'sent'
    save(state_file, journal)
    renewal = renewals[0] if renewals else Renewal(original_policy_id=policy.id, client_id=policy.client_id, renewal_deadline=entry['start'])
    renewal.status = 'sent'
    renewal.insurer_response = 'Enviado al prospectador' if target == 'prospector' else 'Enviado al cliente'
    db.add(renewal)
    db.commit()
    return 'enviada'


def run(*, dry_run=False, portal_dry_run=False, review_now=False):
    ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
    now = datetime.now(ZoneInfo('America/Mexico_City'))
    mode = os.getenv('SURA_RENEWAL_MODE', 'review').lower()
    if mode not in {'review', 'delivery'}:
        raise ValueError('SURA_RENEWAL_MODE debe ser review o delivery.')
    readiness = {'credentials': bool(os.getenv('SURA_PORTAL_USERNAME') and os.getenv('SURA_PORTAL_PASSWORD')),
                 'selectors': selector_path().is_file(), 'enabled': os.getenv('SURA_RENEWAL_ENABLED', '').lower() == 'true'}
    if dry_run:
        with SessionLocal() as db:
            print(json.dumps({'readiness': readiness, 'mode': mode, 'schedule': '07:00 America/Mexico_City',
                              'period': [str(shift_months(now.date(), -6)), str(shift_months(now.date(), 6))],
                              'sura_policies': db.query(Policy).filter_by(insurer_id='sura').count()}, ensure_ascii=False))
        return 0
    if review_now and mode != 'review':
        raise ValueError('--review-now exige modo review.')
    if not portal_dry_run and (not all(readiness.values()) or (now.hour != 7 and not review_now)):
        return 0
    if mode == 'review' and not portal_dry_run:
        from jobs.run_sura_review import run_review
        return run_review(now=now, root=ROOT, save=save)
    selectors = load_selectors()
    with (ROOT / 'run.lock').open('a+') as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        journal_file, day_file = ROOT / 'deliveries.json', ROOT / 'runs.json'
        journal = json.loads(journal_file.read_text()) if journal_file.exists() else {}
        days = json.loads(day_file.read_text()) if day_file.exists() else {}
        day = now.date().isoformat()
        if day in days and not portal_dry_run:
            return 0
        if not portal_dry_run:
            days[day] = {'status': 'running', 'started_at': now.isoformat()}
            save(day_file, days)
        outcomes, fatal = [], None
        try:
            if not portal_dry_run:
                notice('Inicio de renovaciones SURA', f'Inicia la revisión de emisiones SURA de T&M2 / Taiico.\nFecha: {day}.')
            with portal() as page, SessionLocal() as db:
                adapter = SuraPortal(page, selectors)
                adapter.open_emissions(now.date())
                inventory = list(adapter.entries())
                policies = db.query(Policy).filter_by(insurer_id='sura').all()
                # Inventory first: detect repeated short identifiers before any sends.
                identities = {}
                for entry in inventory:
                    identities.setdefault((entry['key'].split('-')[-1], entry['start']), set()).add(entry['key'])
                page.goto('https://portalfuerzaventas.segurossura.com.mx/home', wait_until='domcontentloaded')
                page.locator('h3:visible').filter(has_text=__import__('re').compile(r'^Emisiones$')).wait_for()
                adapter.open_emissions(now.date())
                for entry in adapter.entries():
                    if not taiico_agent(entry['agent']):
                        continue
                    try:
                        if len(identities.get((entry['key'].split('-')[-1], entry['start']), set())) != 1:
                            raise ValueError('Número corto repetido entre oficinas/ramos; vinculación manual necesaria.')
                        policy = match_policy(policies, entry)
                        outcome = process(db, adapter, entry, policy, journal, journal_file, dry_run=portal_dry_run)
                    except Exception as exc:
                        db.rollback()
                        outcome = 'revisión: ' + str(getattr(exc, 'detail', None) or exc)
                    outcomes.append({'policy': entry['key'], 'start': str(entry['start']), 'outcome': outcome})
        except Exception as exc:
            fatal = str(exc)
        finally:
            save(ROOT / f'{day}-{"preview" if portal_dry_run else "result"}.json', {'fatal': fatal, 'results': outcomes})
            if not portal_dry_run:
                try:
                    with SessionLocal() as db:
                        result = report(db, now.date(), journal)
                    config = automation_config('renewal_portfolio_weekly')
                    deliver_report(result, config)
                except Exception as exc:
                    fatal = (fatal or '') + '\nNo se confirmó el reporte: ' + str(exc)
                try:
                    notice('Fin de renovaciones SURA', f'Revisión finalizada.\n{len(outcomes)} emisiones de Taiico revisadas.\n' +
                           '\n'.join(f"{r['policy']}: {r['outcome']}" for r in outcomes) + ('\nIncidencia: ' + fatal if fatal else ''))
                finally:
                    days[day].update(status='needs_review' if fatal or any(r['outcome'].startswith('revisión') for r in outcomes) else 'completed',
                                     error=fatal, finished_at=datetime.now().isoformat())
                    save(day_file, days)
        print(json.dumps({'fatal': fatal, 'reviewed': len(outcomes), 'dry_run': portal_dry_run}, ensure_ascii=False))
        return 1 if fatal else 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--dry-run', action='store_true', help='Configuración solamente; no accede al portal ni envía correos.')
    parser.add_argument('--portal-dry-run', action='store_true', help='Valida descargas; no escribe en CRM/Drive ni envía correos.')
    parser.add_argument('--review-now', action='store_true', help='Ejecuta ahora la revisión interna; nunca envía al cliente.')
    args = parser.parse_args()
    raise SystemExit(run(dry_run=args.dry_run, portal_dry_run=args.portal_dry_run, review_now=args.review_now))
