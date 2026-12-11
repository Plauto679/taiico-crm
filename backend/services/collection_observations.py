"""Persistent collection policy observations, versioned independently from follow-ups."""
from hashlib import sha256
import json
from uuid import NAMESPACE_URL, uuid5
from datetime import timezone

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from database import AuditLog

ACTION = 'collection_policy_observations'
EMPTY = {'text': '', 'revision': None, 'updated_at': None, 'updated_by': None}


def key(insurer, branch, policy_number):
    number = policy_number.strip()
    if number.isdigit():
        number = number.lstrip('0') or '0'
    return sha256(json.dumps([insurer, branch, number], ensure_ascii=False).encode()).hexdigest()


def query(db):
    return db.query(AuditLog).filter(AuditLog.module == 'cobranza', AuditLog.action == ACTION,
        AuditLog.entity_type == 'collection_policy', AuditLog.outcome == 'exitoso')


def serialize(event):
    if event is None:
        return dict(EMPTY)
    return {'text': event.changes_json['text'], 'revision': event.id,
        'updated_at': event.occurred_at.replace(tzinfo=timezone.utc).isoformat(), 'updated_by': event.username}


def current(db, insurer, branch, number):
    return query(db).filter(AuditLog.entity_id == key(insurer, branch, number)).order_by(
        AuditLog.occurred_at.desc(), AuditLog.id.desc()).first()


def index(db, insurer, branch, policies):
    keys = {}
    for number in policies:
        keys.setdefault(key(insurer, branch, number), []).append(number)
    found = {}
    ids = list(keys)
    for start in range(0, len(ids), 400):
        for event in query(db).filter(AuditLog.entity_id.in_(ids[start:start+400])).order_by(
            AuditLog.occurred_at.desc(), AuditLog.id.desc()):
            for number in keys[event.entity_id]:
                if number not in found:
                    found[number] = serialize(event)
    return found


def save_in_session(db, *, insurer, branch, policy_number, text, revision, username, provenance=None):
    """Caller validates operation/scope; caller owns the transaction.

    Each successor uses a unique ID derived from its predecessor, preventing
    simultaneous editors from silently replacing each other's observations.
    """
    previous = current(db, insurer, branch, policy_number)
    current_revision = previous.id if previous else None
    entity_id = key(insurer, branch, policy_number)
    next_id = str(uuid5(NAMESPACE_URL, f'{ACTION}:{entity_id}:{revision or "initial"}'))
    if revision != current_revision:
        if previous and previous.id == next_id and previous.username == username and previous.changes_json['text'] == text:
            return previous
        raise HTTPException(409, 'Las observaciones cambiaron. Cierra y vuelve a abrir la póliza antes de guardarlas.')
    if previous and previous.changes_json['text'] == text:
        return previous
    if not previous and not text:
        return None
    event = AuditLog(id=next_id, username=username, module='cobranza', action=ACTION,
        entity_type='collection_policy', entity_id=entity_id, http_method='PATCH',
        endpoint='/cobranza/observations', status_code=200, outcome='exitoso',
        changes_json={'insurer':insurer, 'branch':branch, 'policy_number':policy_number,
            'text':text, 'previous_revision':revision, **({'provenance':provenance} if provenance else {})})
    db.add(event)
    try:
        db.flush()
    except IntegrityError as exc:
        raise HTTPException(409, 'Las observaciones cambiaron. Vuelve a abrir la póliza.') from exc
    return event
