"""Internal review runner: isolated from live delivery, CRM writes and client folders."""
import fcntl
import json
from datetime import datetime
from zoneinfo import ZoneInfo
from database import SessionLocal, Policy
from adapters.sura_portal import portal, SuraPortal, load_selectors
from services.sura_renewals import taiico_agent
from services.sura_renewal_review import compare, csv_bytes, summary
from services.automatic_mails import automation_config
from services.renovaciones import send_email_smtp, renewal_smtp_settings


def run_review(*, now, root, save, notify=True):
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    day = now.date().isoformat()
    folder = root / 'review' / day
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    state_file = folder / 'state.json'
    with (root / 'run.lock').open('a+') as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        if state_file.exists():
            print('Ya existe una revisión de hoy; se conserva para evitar correos duplicados.', flush=True)
            return 0
        config = automation_config('renewal_agent')
        # All destinations come from internal configuration, never policy contacts.
        recipients = config['recipients']
        cc = ['gilberto.gonzalez@taiico.com'] if 'gilberto.gonzalez@taiico.com' not in recipients else []
        def internal(subject, body, attachments=None):
            if not notify:return
            send_email_smtp(subject=subject, body=body, recipients=recipients, cc_recipients=cc,
                            settings=renewal_smtp_settings(), attachments=attachments)
        state = {'mode': 'review', 'status': 'running', 'started_at': now.isoformat(),
                 'recipients': recipients, 'cc': cc}
        save(state_file, state)
        rows, fatal, emissions = [], None, 0
        try:
            internal('[REVISIÓN SIN ENVÍOS] Inicio SURA',
                     'Se revisarán PDFs contra el CRM. No se enviarán pólizas a clientes, prospectadores ni agentes. No se cambiarán vigencias ni estados de renovación.')
            with portal() as page, SessionLocal() as db:
                adapter = SuraPortal(page, load_selectors())
                adapter.open_emissions(now.date())
                policies = db.query(Policy).filter_by(insurer_id='sura').all()
                for entry in adapter.entries():
                    if not taiico_agent(entry['agent']):
                        continue
                    emissions += 1
                    try:
                        content = adapter.download(entry, folder)
                        filename = f"SURA-{entry['key']}-{entry['start']}.pdf"
                        from services.sura_document_registry import review_document
                        rows.extend(review_document(db, entry, content, filename) or compare(entry, content, policies, filename))
                    except Exception as exc:
                        rows.append({'poliza_sura': entry['key'], 'contratante_sura': entry['contractor'],
                                     'inicio_sura': str(entry['start']), 'fin_sura': str(entry['end']),
                                     'resultado': 'Error de revisión', 'detalle': str(exc)})
                    save(folder / 'comparison.json', rows)
                    print(json.dumps({'reviewed': emissions, 'policy': entry['key'], 'result': rows[-1]['resultado']}, ensure_ascii=False), flush=True)
        except Exception as exc:
            fatal = str(exc)
        data = csv_bytes(rows)
        (folder / 'correspondencia-sura.csv').write_bytes(data)
        state.update(status='report_sending', emissions=emissions, fatal=fatal)
        save(state_file, state)
        try:
            internal('[REVISIÓN SIN ENVÍOS] Resultado SURA · ' + day,
                     f'Emisiones revisadas: {emissions}.\n\n' + summary(rows) +
                     '\n\nAdjunto: comparación de número, RFC, nombre y vigencias. Una discrepancia no prueba que el CRM sea incorrecto.\nNo se enviaron pólizas a clientes/prospectadores ni se modificó el CRM.' +
                     ('\n\nEjecución incompleta: ' + fatal if fatal else ''),
                     [{'name': 'correspondencia-sura-' + day + '.csv', 'content': data, 'mime_type': 'text/csv'}])
            state['status'] = 'needs_review' if fatal else 'completed'
        except Exception as exc:
            state.update(status='report_delivery_uncertain', report_error=str(exc))
        state['finished_at'] = datetime.now(ZoneInfo('America/Mexico_City')).isoformat()
        save(state_file, state)
        print(json.dumps(state, ensure_ascii=False), flush=True)
        return 1 if fatal or state['status'] == 'report_delivery_uncertain' else 0
