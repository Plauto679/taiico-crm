"""Scheduled distribution for Pendientes. Delivery is opt-in on the server job only."""
from collections import Counter, defaultdict
from datetime import date, datetime
from html import escape
from itertools import groupby
from urllib.parse import urlencode
import os
import re
import smtplib

from services import auth, expediente_audit as audit, pendientes
from services.agent_communications import blocked_emails
from services.mail_configuration import smtp_settings_for
from services.renovaciones import send_email_smtp

from services.automatic_mails import AUDIT_OWNER, AUDIT_MODES, all_automation_configs, schedule_matches

CONSOLIDATED = AUDIT_OWNER
LABELS = {'complete':'Completo', 'review':'Requiere revisión', 'empty':'Carpeta vacía', 'unknown':'Sin verificar'}
DOTS = {'complete':'🟢', 'review':'🟡', 'empty':'🔴', 'unknown':'⚪'}
URL = 'https://taiico-crm.com/pendientes?source=emision-servicios'
CLAIM_URL = 'https://taiico-crm.com/pendientes?source=siniestros'


def directory():
    # Do not fall back to cached profiles when permissions cannot be revalidated.
    data = auth._download_users_workbook(os.environ[auth.USERS_FILE_ID_ENV])
    credentials, profiles = auth._read_user_directory(data)
    return {email:p for email,p in profiles.items() if email in credentials and
            p.is_admin and p.can_read('pendientes') and re.fullmatch(r'[a-z0-9._+-]+@[a-z0-9.-]+\.[a-z]{2,}', email)}


def plan(report, rows, profiles, blocked, *, include_complete=False):
    if CONSOLIDATED not in profiles or not profiles[CONSOLIDATED].is_central_admin:
        raise PermissionError('No se pudo validar la cuenta de consolidación')
    if CONSOLIDATED in blocked:
        raise PermissionError('Cuenta de consolidación sin recepción habilitada')
    current = {audit.identity(row):row for row in rows if audit.eligible(row)}
    personal = defaultdict(list)
    everyone = []
    for record in report['records']:
        if not include_complete and record['result']['state']=='complete':
            continue
        owner = audit.owner_key(record['owner'])
        profile = profiles.get(owner)
        row = current.get(record['key'])
        reason = ''
        if not row:
            reason = 'Registro modificado después del corte'
        elif not profile or owner in blocked or not profile.is_admin or not profile.can_read('pendientes'):
            reason = 'Sin destinatario habilitado'
        elif not pendientes.scope_pending_rows([row],profile):
            reason = 'Fuera del alcance del responsable'
        item = {**record, 'owner': owner or 'sin asignar', 'reason':reason}
        everyone.append(item)
        if not reason and owner != CONSOLIDATED:
            personal[owner].append(item)
    # If Alberto owns cases, his consolidated report already contains them.
    recipients = {owner:items for owner,items in personal.items()
                  if any(r['result']['state']!='complete' for r in items)}
    return {**recipients, CONSOLIDATED:everyone}


def status_link(source, state, owner):
    return 'https://taiico-crm.com/pendientes?' + urlencode(
        {'source':source, 'audit':state, 'responsable':owner})


def render(records, at, consolidated):
    title = 'Consolidado de expedientes' if consolidated else 'Tus expedientes por revisar'
    stamp = datetime.fromisoformat(at).astimezone(audit.ZONE).strftime('%d/%m/%Y %H:%M')
    pending = sum(r['result']['state']!='complete' for r in records)
    subject = f'{title} | {stamp[:10]} | {pending} por atender'
    intro = 'Selecciona un estado para abrir Pendientes con los filtros de responsable y tipo de expediente. Los datos pueden cambiar después del corte.'
    text = [title, stamp+' CDMX',intro]
    html = ['<div style="font:15px Arial,sans-serif;color:#18344f;max-width:740px;margin:auto">',
            f'<h2>{title}</h2><p>Corte del {stamp} · CDMX</p><p>{intro}</p>']
    if not pending:
        text.append('No hay expedientes pendientes de revisión.')
        html.append('<p>'+text[-1]+'</p>')
    by_owner = sorted(records,key=lambda item:item['owner'])
    for owner, group in groupby(by_owner,key=lambda r:r['owner']):
        batch = list(group)
        heading = owner if owner!='sin asignar' else 'Sin asignar'
        text.append('\n'+heading)
        html.append(f'<h3 style="padding:12px;background:#eaf3ff;overflow-wrap:anywhere">{escape(heading)}</h3>')
        for source, name in [(audit.SOURCE,'Emisiones de Vida y GMM'),(audit.claims.SOURCE,'Siniestros')]:
            items = [r for r in batch if r.get('source',audit.SOURCE)==source]
            if not items:
                continue
            counts = Counter(r['result']['state'] for r in items)
            text.append(f'{name} · {len(items)} expedientes')
            html.append(f'<h4>{name}</h4><table width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse;text-align:left;font-size:14px">'
                        '<tr><th>Estado</th><th align="right">Expedientes</th></tr>')
            for state, label in LABELS.items():
                url = status_link(source,state,owner)
                text.append(f'{DOTS[state]} {label} ({counts[state]}) {url}')
                anchor = f'<a href="{escape(url,quote=True)}" style="display:block;padding:9px 0;color:#10518a;text-decoration:underline">'
                html.append(f'<tr><td>{anchor}{DOTS[state]} {label}</a></td>'
                            f'<td align="right">{anchor}<b>{counts[state]}</b></a></td></tr>')
            html.append(f'<tr style="background:#f1f5f9"><th>Total</th><th align="right">{len(items)}</th></tr></table>')
            detail = [r for r in items if r['result']['state']!='complete']
            if not detail:
                continue
            html.append('<table width="100%" style="margin:12px 0 24px;border-collapse:collapse;text-align:left;font-size:14px">'
                        '<tr><th>Expediente y póliza</th><th>Estado</th><th>Acciones</th></tr>')
            for rec in sorted(detail,key=lambda r:(r['result']['state'],r['client'])):
                result = rec['result']
                label = LABELS[result['state']]
                claim = source==audit.claims.SOURCE
                case = ('Siniestro · Fila '+str(rec['row']) if claim else 'Emisión · '+rec['client'])
                case += ' · '+(rec['policy'] or 'Sin póliza capturada')
                actions = []
                if result['missing']:
                    actions.append('Sin identificar: '+', '.join(result['missing']))
                actions.extend(result['issues'])
                if result['detected']:
                    actions.append('Póliza detectada: '+', '.join(result['detected']))
                if rec['reason']:
                    actions.append('Solo consolidado: '+rec['reason'])
                text.append('\n'+' · '.join([case,label,*actions]))
                link = escape(status_link(source,result['state'],owner),quote=True)
                cells = (escape(case),f'<a href="{link}">{label}</a>','<br>'.join(map(escape,actions)))
                html.append('<tr>'+''.join('<td style="vertical-align:top;padding:10px 6px;border-bottom:1px solid #dde3ed">'+v+'</td>' for v in cells)+'</tr>')
            html.append('</table>')
    note = 'Comprueba los originales y las excepciones en Integración del expediente. Sin verificar no significa vacío.'
    text.extend(['',note,URL,CLAIM_URL])
    html.append(f'<p>{note}</p><p><a href="{URL}">Emisiones</a> · <a href="{CLAIM_URL}">Siniestros</a></p></div>')
    return dict(subject=subject,body='\n'.join(text),html_body=''.join(html))


def build_plan(report):
    return plan(report,audit.rows_for_run(),directory(),blocked_emails(),include_complete=True)


def send_week(report, state_file, deliver, modes=None):
    state = audit.load(state_file, {'deliveries':{}})
    completed = set(state.get('completed_modes',[]))
    due = (AUDIT_MODES if modes is None else modes) - completed
    if state.get('finished') or not due:
        return
    def mode(email):
        return 'audit_consolidated' if email == CONSOLIDATED else 'audit_individual'
    batches = {email:items for email,items in build_plan(report).items() if mode(email) in due}
    settings = smtp_settings_for(CONSOLIDATED)
    if not settings or settings.get('sender','').casefold()!=CONSOLIDATED:
        raise RuntimeError('Verifica la cuenta remitente de expedientes')
    deliveries = state['deliveries']
    attempts = state.setdefault('attempts',{})
    for email, records in batches.items():
        if deliveries.get(email) in ('accepted','uncertain','failed'):
            continue
        if email == CONSOLIDATED:
            records = [dict(r,reason='Verificar entrega individual')
                       if deliveries.get(r['owner']) in ('uncertain','retry','failed') else r for r in records]
        message = render(records,report['at'],email==CONSOLIDATED)
        # Preserve an uncertain claim across crashes and ambiguous SMTP replies.
        attempts[email] = attempts.get(email,0) + 1
        deliveries[email] = 'uncertain'
        audit.write(state_file,state)
        try:
            deliver(**message, recipients=[email], cc_recipients=[], settings=settings)
        except (smtplib.SMTPRecipientsRefused,smtplib.SMTPSenderRefused,smtplib.SMTPConnectError,
                smtplib.SMTPAuthenticationError,smtplib.SMTPDataError,ConnectionRefusedError):
            deliveries[email] = 'retry' if attempts[email]<3 else 'failed'
            print('Rechazo SMTP de auditoría. Consultar estado privado.')
        except Exception:
            # Do not resubmit if the server may have accepted the message.
            print('Entrega de auditoría por verificar. Consultar estado privado.')
        else:
            deliveries[email] = 'accepted'
        audit.write(state_file,state)
    retry = {mode(email) for email in batches if deliveries.get(email)=='retry'}
    completed.update(due - retry)
    state['completed_modes'] = sorted(completed)
    state['finished'] = completed == AUDIT_MODES
    audit.write(state_file,state)


def dispatch(start, now=None):
    import fcntl
    now = (now or datetime.now(audit.ZONE)).astimezone(audit.ZONE)
    if now.date() < date.fromisoformat(start):
        return
    configs = [c for c in all_automation_configs() if c['id'] in AUDIT_MODES and schedule_matches(c,now)]
    if not configs:
        return
    day = now.date().isoformat()
    folder = audit.ROOT/'mail'
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    with (folder/'lock').open('a') as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            return
        state_file = folder/(day+'.json')
        state = audit.load(state_file,{})
        due = [c for c in configs if c['id'] not in state.get('completed_modes',[])]
        if state.get('finished') or not due:
            return
        cutoff = max(now.replace(hour=c['hour'],minute=c['minute'],second=0,microsecond=0) for c in due)
        def fresh_report():
            report = audit.load(audit.ROOT/'latest.json') or audit.load(audit.ROOT/'weekly'/(day+'.json'))
            if report and datetime.fromisoformat(report['started']) >= cutoff:
                return report
            return None
        report = fresh_report()
        if report is None:
            audit.run(force=True)
            report = fresh_report()
        if report:
            send_week(report,state_file,send_email_smtp,{c['id'] for c in due})
