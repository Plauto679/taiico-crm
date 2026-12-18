"""Resolve a consolidated SURA renewal for the shared manual mail workflow."""
from datetime import date
from types import SimpleNamespace
from fastapi import HTTPException
from database import SuraRenewalFolder, SuraPolicyClient, SuraRenewalStatus, Prospector, SuraDocumentRecord
from services.agent_scope import require_insurer_access


def policy_for(db, policy_id, profile, start_date, end_date, client_id=None):
    from services.sura_emision import applied_loads, policies_from, allowed, portfolio_view
    require_insurer_access(profile, 'SURA')
    row = portfolio_view(db, policies_from(applied_loads(db)), profile, policy_id).get(policy_id)
    if not row or not allowed(profile, row):
        raise HTTPException(404, 'Póliza SURA no encontrada')
    if (row['start_date'], row['end_date']) != (start_date, end_date):
        raise HTTPException(409, 'La vigencia cambió. Actualiza la póliza')
    link = db.get(SuraPolicyClient, policy_id)
    client = link.client if link and not link.issue else None
    if not client or client.status == 'inactive':
        raise HTTPException(409, 'Vincula un cliente válido a esta póliza antes de continuar')
    if client_id and client.id != client_id:
        raise HTTPException(409, 'El cliente vinculado cambió. Actualiza la póliza')
    url = (row.get('document_folder_url') or '').strip()
    if not url:
        folder = db.get(SuraRenewalFolder, (policy_id, start_date, end_date, client.id))
        url = folder.url if folder else ''
    return SimpleNamespace(id=policy_id, sura_emission=True, summary=row, client=client, client_id=client.id,
        insurer_id='sura', product=None, policy_number=row['policy_key'],
        document_link=url,
        effective_start_date=date.fromisoformat(start_date), effective_end_date=date.fromisoformat(end_date))


def agent_contact(policy):
    from services.agentes import load_agents_directory
    from services.metlife_agent_directory import normalize_agent_match_key

    codes = {normalize_agent_match_key(code) for code in policy.summary.get('agent_codes', [])}
    if len(codes) != 1 or not all(codes):
        raise HTTPException(422, 'La póliza no tiene una clave de agente única. Revisa la asignación en SURA.')
    code = codes.pop()
    try:
        agents = load_agents_directory()['agents']
    except Exception as exc:
        raise HTTPException(502, 'No se pudo consultar el directorio de agentes. Vuelve a intentarlo.') from exc
    matches = [a for a in agents if a['promotoria'].strip().upper() == 'SURA'
               and normalize_agent_match_key(a['clave_definitiva']) == code]
    if len(matches) != 1:
        raise HTTPException(422, 'Revisa la clave definitiva en Agentes. Se necesita una única coincidencia en SURA.')
    agent = matches[0]
    if not agent['recibir_comunicaciones']:
        raise HTTPException(422, 'El agente tiene desactivadas las comunicaciones.')
    return {'code': agent['clave_definitiva'], 'name': agent['nombre'], 'email': agent['correo_personal']}


def prospectors(db, policy):
    from services.renewal_mail_drafts import prospector_contacts
    from services.renewal_portfolio_report import normalized
    row = policy.summary
    key = row['policy_key'].replace(' / ', '-')
    candidates = [p for p in policy.client.policies if p.insurer_id == 'sura' and (
        (p.metadata_json or {}).get('sura_full_policy_number') == key or
        p.policy_number == key)]
    # A bare policy number is usable only when unique among this client's SURA policies.
    if not candidates:
        bare = [p for p in policy.client.policies if p.insurer_id == 'sura' and p.policy_number == row['policy_number']
                and not (p.metadata_json or {}).get('sura_full_policy_number')]
        if len(bare) == 1:
            candidates = bare
    people = {}
    for candidate in candidates:
        for person in prospector_contacts(db, candidate.id, policy.effective_end_date):
            people[person['id']] = person
    if not people:
        legacy = (policy.client.metadata_json or {}).get('prospectador') or (policy.client.metadata_json or {}).get('prospector')
        matches = [p for p in db.query(Prospector).filter_by(is_active=True) if legacy and normalized(p.name) == normalized(legacy)]
        if len(matches) == 1:
            p = matches[0]
            people[p.id] = {'id': p.id, 'name': p.name, 'email': p.email or ''}
    return sorted(people.values(), key=lambda p: p['name'])


def mark_sent(db, policy, target, username, recipients):
    from datetime import datetime
    status = {'agent': 'Enviado al agente', 'prospector': 'Enviado al prospectador', 'client': 'Enviada Manual'}[target]
    key = (policy.id, policy.summary['start_date'], policy.summary['end_date'])
    override = db.get(SuraRenewalStatus, key)
    if override is None:
        override = SuraRenewalStatus(policy_id=key[0], start_date=key[1], end_date=key[2])
        db.add(override)
    override.status = status
    override.updated_by = username
    record = db.get(SuraDocumentRecord, policy.id)
    if record:
        record.evidence = {**record.evidence, 'manual_delivery': {'status': 'sent', 'target': target,
            'sent_at': datetime.utcnow().isoformat() + 'Z', 'recipients': recipients,
            'start_date': key[1], 'end_date': key[2]}}
    db.commit()
