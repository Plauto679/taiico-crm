"""Shared, read-only eligibility checks for SURA delivery and its UI."""
from datetime import date, datetime
from database import SuraPolicyClient, Prospector, SuraRenewalStatus
from services.sura_renewals import delivery_target, INTERNAL_PROSPECTORS, shift_months, taiico_agent
from services.renewal_portfolio_report import normalized
from services.renewal_mail_drafts import prospector_contacts
from services.sura_renewal_review import name_tokens
READY = 'Documentación de renovación recibida'


def validate_previous_term(confirmation, renewal_start, today):
    try:
        previous_start = date.fromisoformat(confirmation.get('previous_start_date', ''))
        previous_end = date.fromisoformat(confirmation.get('previous_end_date', ''))
    except (TypeError, ValueError):
        raise ValueError(f'Confirmar vigencia anterior: la póliza debe haber iniciado en {today.year - 1}') from None
    if previous_start.year != today.year - 1:
        raise ValueError(f'Fuera de alcance: la póliza anterior no inició en {today.year - 1}')
    if previous_start >= previous_end or previous_end != date.fromisoformat(renewal_start):
        raise ValueError('La vigencia anterior no corresponde al inicio de la renovación')


def delivery_eligibility(db, record):
    s=record.summary;e=record.evidence
    if s['statuses']!=[READY]:raise ValueError('Documento no habilitado para envío')
    confirmation=e.get('renewal_confirmation') or {}
    if confirmation.get('kind') != 'renewal' or confirmation.get('sha256') != e.get('sha256') or not confirmation.get('source'):
        raise ValueError('Confirmar que es renovación y no emisión nueva; falta evidencia del tipo de operación')
    codes = s.get('agent_codes')
    if not codes or not all(taiico_agent(code) for code in codes):
        raise ValueError('Envío automático exclusivo de T&M2 (007531)')
    override = db.get(SuraRenewalStatus, (record.id, s['start_date'], s['end_date']))
    if override and normalized(override.status) == 'cliente no tomara renovacion':
        raise ValueError('Cliente no tomará renovacion')
    if override and normalized(override.status).startswith(('enviad', 'renovad', 'cancelad')):
        raise ValueError('La renovación ya fue gestionada manualmente')
    today=datetime.now(__import__('zoneinfo').ZoneInfo('America/Mexico_City')).date()
    validate_previous_term(confirmation, s['start_date'], today)
    link=db.get(SuraPolicyClient,record.id);c=link.client if link else None
    if link and (not link.agent_codes or not all(taiico_agent(code) for code in link.agent_codes)):
        raise ValueError('La clave vinculada no confirma T&M2 (007531)')
    if not c or link.issue or c.status=='inactive':raise ValueError('Cliente pendiente de confirmar')
    if not c.rfc or c.rfc!=e.get('rfc') or name_tokens(c.full_name)!=name_tokens(s['contractors'][0]):raise ValueError('Identidad del cliente cambió: revisar')
    today=datetime.now(__import__('zoneinfo').ZoneInfo('America/Mexico_City')).date()
    if not shift_months(today,-1)<=date.fromisoformat(s['start_date'])<=shift_months(today,1):raise ValueError('Fuera del periodo actual de renovación (un mes antes y un mes después)')
    if date.fromisoformat(s['end_date'])<today:raise ValueError('Documento vencido')
    if not c.drive_folder_id or not s.get('document_folder_url'):raise ValueError('Expediente incompleto')
    key=s['policy_key'].replace(' / ','-')
    people={};unlinked=[]
    legacy=(c.metadata_json or {}).get('prospectador') or (c.metadata_json or {}).get('prospector') or ''
    for policy in c.policies:
        if policy.insurer_id=='sura':
            contacts=prospector_contacts(db,policy.id,date.fromisoformat(s['start_date']))
            explicit=(policy.metadata_json or {}).get('sura_full_policy_number')
            same=explicit==key or (not explicit and policy.policy_number in {key,s['policy_number']})
            for person in contacts:
                if same:people[person['id']]=person
                elif normalized(person['name']) not in INTERNAL_PROSPECTORS:unlinked.append(person)
    if unlinked and (not legacy or any(normalized(p['name'])!=normalized(legacy) for p in unlinked)):
        raise ValueError('Prospectador asignado a otra póliza: confirmar destinatario de esta renovación')
    if legacy and normalized(legacy) not in INTERNAL_PROSPECTORS:
        matches=[p for p in db.query(Prospector).filter_by(is_active=True).all() if normalized(p.name)==normalized(legacy)]
        if len(matches)!=1:raise ValueError('Prospectador externo sin contacto único confirmado')
        p=matches[0];people[p.id]={'id':p.id,'name':p.name,'email':p.email or ''}
    target,recipients=delivery_target(c.email,list(people.values()))
    return c, target, recipients
