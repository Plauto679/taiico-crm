"""Internal SURA report from the same emission/document records as Renovaciones."""
import csv
import io
from datetime import date, timedelta
from html import escape
from zoneinfo import ZoneInfo
from datetime import datetime

from database import SessionLocal, SuraDocumentRecord
from services.sura_emision import applied_loads, policies_from
from services.sura_document_registry import with_documents
from services.renewal_portfolio_report import window_start, traffic_light, normalized, semaphore_summary_html
from services.renovaciones import send_email_smtp
from services.mail_configuration import smtp_settings_for


def build_report(source, document_ids, today):
    start, end = window_start(today), today + timedelta(days=45)
    sent_since = today - timedelta(days=6)
    pending, sent = [], []
    cancelled = excluded = 0
    for item in source:
        if set(str(c).lstrip('0') for c in item.get('agent_codes', [])) != {'7531'}:
            continue
        status = ' · '.join(item.get('statuses', []))
        # A downloaded new term is due at its start; an EMI-only policy at its end.
        deadline = item['start_date'] if item['id'] in document_ids else item['end_date']
        row = {'policy': item['policy_key'], 'client': ' · '.join(item['contractors']),
               'start': item['start_date'], 'end': item['end_date'], 'deadline': deadline,
               'status': status, 'reason': item.get('pending_reason') or 'Falta documentación de renovación confirmada',
               'sent_at': item.get('sent_at', ''), 'sent_to': ', '.join(item.get('sent_to', []))}
        if row['sent_at']:
            sent_day = datetime.fromisoformat(row['sent_at']).astimezone(ZoneInfo('America/Mexico_City')).date()
            if sent_since <= sent_day <= today:
                sent.append(row)
        if item.get('operation_type') == 'new_business':
            continue
        if not item.get('valid_dates'):
            excluded += 1
            continue
        if not start <= date.fromisoformat(deadline) <= end:
            continue
        if 'cancelad' in normalized(status):
            cancelled += 1
            continue
        if normalized(status) == 'cliente no tomara renovacion':
            continue
        if row['sent_at'] or normalized(status).startswith(('enviad', 'renovad')):
            continue
        if status == 'Endoso':
            continue
        row['days'] = (date.fromisoformat(deadline) - today).days
        row['traffic_light'] = traffic_light(row['days'])
        pending.append(row)
    return {'title': 'Informe de Renovaciones SURA', 'generated_on': today.isoformat(),
            'window_start': start.isoformat(), 'window_end': end.isoformat(),
            'sent_since': sent_since.isoformat(), 'policies': sorted(pending, key=lambda r:(r['deadline'],r['policy'])),
            'sent': sorted(sent, key=lambda r:r['sent_at'], reverse=True), 'count': len(pending),
            'cancelled_count': cancelled, 'excluded_dates': excluded,
            'counts': {c:sum(r['traffic_light']==c for r in pending) for c in ('rojo','amarillo','verde')}}


def load_report(today):
    with SessionLocal() as db:
        ids={r.id for r in db.query(SuraDocumentRecord).all()}
        return build_report(with_documents(db,policies_from(applied_loads(db))).values(), ids, today)


def report_text(report):
    return (f"{report['title']} · {report['generated_on']}\n"
            f"Pendientes: {report['count']}. Envíos registrados desde {report['sent_since']}: {len(report['sent'])}.\n"
            f"Canceladas en el periodo: {report['cancelled_count']}. Sin vigencia válida: {report['excluded_dates']}.\n"
            "El CSV adjunto incluye estatus, motivos pendientes, vigencias y destinatarios.\n"
            "Este informe interno no realiza envíos de pólizas a clientes.")


def report_html(report):
    def table(rows, fields):
        if not rows:return '<p>Sin registros.</p>'
        headers=''.join(f'<th>{escape(label)}</th>' for _,label in fields)
        content=''.join('<tr>'+''.join(f'<td>{escape(str(row.get(key,"")))}</td>' for key,_ in fields)+'</tr>' for row in rows[:50])
        return f'<table><tr>{headers}</tr>{content}</table>' + ('<p>Detalle completo en el CSV.</p>' if len(rows)>50 else '')
    return ('<!doctype html><html lang="es"><meta charset="utf-8"><style>body{font-family:Arial;color:#172033;margin:24px}h1{background:#093b5b;color:white;padding:20px}table{border-collapse:collapse;width:100%;font-size:13px}td,th{padding:10px;border:1px solid #dbe3eb;text-align:left}</style><body>'
            f'<h1>TAIICO · {report["title"]}</h1><p>{escape(report_text(report))}</p>'
            f'<p>Periodo de renovación: {report["window_start"]} al {report["window_end"]}. Para documentos nuevos se usa el inicio de vigencia; para pólizas del acumulado sin documento nuevo, el vencimiento. Los envíos registrados se presentan por separado.</p>'
            + semaphore_summary_html(report)
            + table(report['policies'], [('traffic_light','Semáforo'),('policy','Póliza'),('client','Contratante'),('deadline','Fecha de renovación'),('days','Días'),('status','Estatus'),('reason','Motivo pendiente')])
            + '<h2>Envíos registrados en los últimos 7 días</h2>'
            + table(report['sent'], [('policy','Póliza'),('client','Contratante'),('status','Estatus actual'),('sent_at','Envío (ISO con zona horaria)'),('sent_to','Destinatario')])
            + '<p><a href="https://taiico-crm.com/renovaciones?insurer=SURA">Consultar renovaciones SURA</a></p></body></html>')


def report_csv(report):
    output=io.StringIO();writer=csv.writer(output)
    fields=['policy','client','start','end','deadline','status','reason','sent_at','sent_to']
    writer.writerow(['Sección','Póliza','Contratante','Inicio vigencia','Fin vigencia','Fecha de renovación','Estatus','Motivo pendiente','Fecha de envío','Destinatario'])
    for section,rows in [('Pendientes',report['policies']),('Envíos registrados',report['sent'])]:
        for row in rows:
            values=[section]+[str(row.get(k,'')) if section=='Pendientes' or k!='reason' else '' for k in fields]
            writer.writerow(["'"+v if v.lstrip().startswith(('=','+','-','@')) else v for v in values])
    return output.getvalue().encode('utf-8-sig')


def deliver_report(report, config):
    send_email_smtp(subject=f"{report['title']} · {report['generated_on']}",body=report_text(report),html_body=report_html(report),
                    recipients=config['recipients'],cc_recipients=config.get('cc_recipients',[]),settings=smtp_settings_for(config['sender']),
                    attachments=[{'name':f"renovaciones-sura-{report['generated_on']}.csv",'content':report_csv(report),'mime_type':'text/csv'}])
