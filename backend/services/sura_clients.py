"""Idempotent client registry linkage; a matching name alone is not identity."""
from sqlalchemy import func
from sqlalchemy.orm import joinedload
from database import Client, SuraPolicyClient, User
from services.client_folders import normalize_rfc, valid_client_rfc
from services.client_promotorias import assign_profile_promotorias


def normalized_name(value):
    return ' '.join(str(value or '').upper().split())


def sync_policy_clients(db, policies, *, profile=None):
    result = {'created': 0, 'linked': 0, 'review_required': 0}
    for policy in policies:
        names = list(dict.fromkeys(normalized_name(n) for n in policy['contractors'] if normalized_name(n)))
        link = db.get(SuraPolicyClient, policy['id'])
        if link is None:
            link = SuraPolicyClient(policy_id=policy['id'], source_names=[], agent_codes=[])
            db.add(link)
        old_names = link.source_names
        link.agent_codes = policy['agent_codes']
        link.issue = None
        common, varying = policy.get('common', {}), policy.get('varying', {})
        rfcs = set()
        for key in ('RFC', 'RFC CONTRATANTE', 'RFC DEL CONTRATANTE', 'RFC_CONTRATANTE'):
            for value in varying.get(key, [common.get(key)]):
                value = normalize_rfc(value)
                if value:
                    rfcs.add(value)
        rfc = next(iter(rfcs)) if len(rfcs) == 1 else None
        client = db.get(Client, link.client_id) if link.client_id else None
        if len(names) != 1:
            link.issue = 'Contratante ausente o con varios nombres; requiere identificar al cliente.'
        elif len(rfcs) > 1 or (rfc and (not valid_client_rfc(rfc) or rfc in {'XAXX010101000', 'XEXX010101000'})):
            link.issue = 'El RFC del reporte requiere revisión.'
        elif client and client.status == 'inactive':
            link.issue = 'El cliente vinculado está archivado; revisa su identidad.'
        elif client and rfc and client.rfc and normalize_rfc(client.rfc) != rfc:
            link.issue = 'El RFC del reporte difiere del cliente vinculado.'
        elif client and old_names != names and not (rfc and normalize_rfc(client.rfc) == rfc):
            link.issue = 'Cambió el contratante de esta póliza; revisa la vinculación.'
        else:
            matches = db.query(Client).filter(func.upper(func.trim(Client.rfc)) == rfc).all() if rfc else []
            if len(matches) > 1 or (matches and matches[0].status == 'inactive'):
                link.issue = 'El RFC corresponde a registros duplicados o archivados.'
            elif client and matches and client.id != matches[0].id:
                link.issue = 'El RFC corresponde a otro cliente; utiliza Homologar clientes.'
            else:
                client = client or (matches[0] if matches else None)
                if client is None:
                    owner = db.query(User).filter(User.email == profile.username).first() if profile else None
                    owner = owner or db.get(User, 'usr_pamela') or db.get(User, 'usr_admin')
                    if owner is None:
                        raise ValueError('No existe un usuario responsable para registrar los clientes SURA.')
                    client = Client(full_name=policy['contractors'][0].strip(), rfc=rfc,
                        responsible_user_id=owner.id, status='active', identity_status='identified' if rfc else 'prospect',
                        metadata_json={'created_from': 'sura_emision', 'requires_human_review': not bool(rfc)})
                    db.add(client)
                    db.flush()
                    result['created'] += 1
                elif rfc and not client.rfc:
                    client.rfc = rfc
                    client.identity_status = 'identified'
                if profile:
                    assign_profile_promotorias(client, profile)
                link.client_id = client.id
                result['linked'] += 1
        if not link.issue or not link.client_id:
            link.source_names = names
        if link.issue:
            result['review_required'] += 1
        db.flush()
    return result


def decorate_policy_clients(db, policies):
    from database import SuraRenewalFolder
    folders = {(f.policy_id, f.start_date, f.end_date, f.client_id): f.url
               for f in db.query(SuraRenewalFolder).all()}
    links = {link.policy_id: link for link in db.query(SuraPolicyClient).options(joinedload(SuraPolicyClient.client)).all()}
    for policy in policies:
        link = links.get(policy['id'])
        client = link.client if link and not link.issue else None
        if client and client.status != 'inactive':
            key = (policy['id'], policy['start_date'], policy['end_date'], client.id)
            if not (policy.get('document_folder_url') or '').strip() and key in folders:
                policy['document_folder_url'] = folders[key]
            policy.update(client_id=client.id, client_rfc=client.rfc, client_email=client.email, expediente_url=client.drive_folder_url)
        else:
            policy.update(client_id=None, client_rfc=None, client_email=None, expediente_url=None)
        policy['client_issue'] = link.issue if link else 'Cliente pendiente de sincronizar.'
    return policies
