"""Shared CRM operations. No model, HTTP routes, cookies or Plauto feature flag."""
from datetime import datetime, timedelta
import re

from fastapi import HTTPException
from sqlalchemy import or_

from database import Client, Policy, Renewal, PlautoAction, SessionLocal, AuditLog
from services.client_promotorias import scope_client_query
from services.agent_scope import profile_policy_numbers


def require_clients_access(profile):
    if not profile.can_read('clientes'):
        raise HTTPException(403, 'Necesitas permiso de lectura de Clientes.')


def _client(db, client_id, profile):
    require_clients_access(profile)
    client = scope_client_query(db.query(Client), profile).filter(Client.id == client_id, Client.status != 'inactive').first()
    if not client:
        raise HTTPException(404, 'Cliente no disponible para tu usuario.')
    return client


def _identity(client):
    return {'id': client.id, 'nombre': client.full_name, 'rfc': client.rfc or '',
            'correo': client.email or '', 'telefono': client.phone or '',
            'url': '/clientes'}


def search_clients(query, profile):
    require_clients_access(profile)
    term = query.strip()
    if len(term) < 2:
        return {'clients': [], 'notice': 'Escribe al menos dos caracteres del nombre, RFC o póliza.'}
    escaped = term.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
    with SessionLocal() as db:
        numbers = (profile_policy_numbers(profile) or frozenset()) if profile.is_agent else None
        policy_query = db.query(Policy.client_id).filter(Policy.policy_number == term)
        if numbers is not None:
            policy_query = policy_query.filter(Policy.policy_number.in_(tuple(numbers)))
        clients = scope_client_query(db.query(Client), profile).filter(
            Client.status != 'inactive', or_(Client.full_name.ilike('%' + escaped + '%', escape='\\'),
                                            Client.rfc.ilike('%' + escaped + '%', escape='\\'),
                                            Client.id.in_(policy_query))).order_by(Client.full_name).limit(13).all()
        return {'clients': [_identity(c) for c in clients[:12]], 'partial': len(clients) > 12,
                'source': 'CRM · Clientes',
                'notice': 'Teléfono y correo son los registrados en Clientes; no implican verificación de vigencia. Un campo vacío no está registrado. Ante homónimos confirma la identidad; no sustituyas datos faltantes por firmas de correo o contactos de TAIICO.'}


def client_overview(client_id, profile, *, context=None):
    with SessionLocal() as db:
        client = _client(db, client_id, profile)
        result = {'client': _identity(client), 'policies': [], 'renewals': [],
                  'notice': 'Datos del índice CRM; verifica el documento original para vigencias y condiciones.'}
        policies = db.query(Policy).filter(Policy.client_id == client.id)
        if profile.is_agent:
            policies = policies.filter(Policy.policy_number.in_(tuple(profile_policy_numbers(profile) or ())))
        policy_access = profile.can_read('cartera') and (context is None or context.allows_scope('policies:read'))
        renewal_access = profile.can_read('renovaciones') and (context is None or context.allows_scope('renewals:read'))
        result['section_access'] = {'policies': 'allowed' if policy_access else 'forbidden',
                                    'renewals': 'allowed' if renewal_access else 'forbidden'}
        if policy_access:
            result['policies'] = [{'numero': p.policy_number, 'aseguradora': p.insurer_id,
                                   'estado': p.status, 'vigencia_fin': str(p.effective_end_date)}
                                  for p in policies.order_by(Policy.effective_end_date.desc()).limit(30)]
        if renewal_access:
            rows = db.query(Renewal, Policy.policy_number).join(Policy, Renewal.original_policy_id == Policy.id).filter(
                Policy.id.in_(policies.with_entities(Policy.id)))
            result['renewals'] = [{'poliza': number, 'vencimiento': str(r.renewal_deadline), 'estado': r.insurer_response or r.status}
                                  for r, number in rows.order_by(Renewal.renewal_deadline.desc()).limit(30)]
        return result


def _contact(client):
    return {'correo': client.email or '', 'telefono': client.phone or ''}


def propose_contact(client_id, correo, telefono, profile):
    if not profile.can_operate('clientes'):
        raise HTTPException(403, 'No tienes permiso para modificar Clientes.')
    with SessionLocal() as db:
        client = _client(db, client_id, profile)
        before = _contact(client)
        after = {k: (str(v).strip() if v is not None else before[k]) for k, v in [('correo', correo), ('telefono', telefono)]}
        if len(after['correo']) > 254 or (after['correo'] and not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', after['correo'])):
            raise HTTPException(422, 'El correo propuesto no es válido.')
        if len(after['telefono']) > 40:
            raise HTTPException(422, 'El teléfono es demasiado largo.')
        if before == after:
            return {'notice': 'No hay cambios respecto a los datos actuales.'}
        action = PlautoAction(username=profile.username, client_id=client.id, payload={'before': before, 'after': after, 'nombre': client.full_name},
                              expires_at=datetime.utcnow() + timedelta(minutes=15))
        db.add(action)
        db.commit()
        return {'proposal': {'id': action.id, 'title': 'Actualizar contacto de ' + client.full_name,
                             'before': before, 'after': after, 'expires_at': action.expires_at.isoformat() + 'Z', 'status': 'pending'}}


def confirm_contact(action_id, confirm, profile):
    require_clients_access(profile)
    if not profile.can_operate('clientes'):
        raise HTTPException(403, 'Ya no tienes permiso para modificar Clientes.')
    with SessionLocal() as db:
        action = db.query(PlautoAction).filter(PlautoAction.id == action_id, PlautoAction.username == profile.username).first()
        if not action:
            raise HTTPException(404, 'Propuesta no encontrada.')
        client = _client(db, action.client_id, profile)
        if action.status != 'pending':
            return {'status': action.status}, False
        if action.expires_at < datetime.utcnow():
            raise HTTPException(409, 'La propuesta expiró. Pide a Plauto que la prepare de nuevo.')
        payload = action.payload
        if confirm and _contact(client) != payload['before']:
            raise HTTPException(409, 'Los datos cambiaron desde la propuesta. Pide una propuesta nueva.')
        # Claim and write in the same database transaction; duplicate clicks
        # cannot apply the action twice or race against another contact change.
        claimed = db.query(PlautoAction).filter(PlautoAction.id == action.id, PlautoAction.status == 'pending').update({'status': 'completed' if confirm else 'cancelled'}, synchronize_session=False)
        if not claimed:
            db.rollback()
            raise HTTPException(409, 'Esta propuesta ya fue atendida.')
        if confirm:
            from sqlalchemy import func
            changed = db.query(Client).filter(Client.id == client.id,
                func.coalesce(Client.email, '') == payload['before']['correo'],
                func.coalesce(Client.phone, '') == payload['before']['telefono']).update(
                {'email': payload['after']['correo'] or None, 'phone': payload['after']['telefono'] or None,
                 'updated_at': datetime.utcnow()}, synchronize_session=False)
            if not changed:
                db.rollback()
                raise HTTPException(409, 'Los datos cambiaron. Pide una propuesta nueva.')
        state = 'completed' if confirm else 'cancelled'
        db.add(AuditLog(username=profile.username, module='clientes', action='Plauto · actualizar contacto' if confirm else 'Plauto · cancelar propuesta',
                        entity_type='client', entity_id=client.id, http_method='POST', endpoint='/plauto/actions/' + action_id,
                        status_code=200, outcome='exitoso', changes_json={'proposal_id': action_id, **payload}))
        db.commit()
    return {'status': state}, confirm
