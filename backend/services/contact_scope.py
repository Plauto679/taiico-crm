"""MetLife direct portfolio. Delivery exceptions never confer ownership."""
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import func

from config import METLIFE_PATHS
from database import Client, Policy
from parsers.metlife_gmm_renovaciones import parse_metlife_gmm_renewal_workbook
from parsers.metlife_vida_renovaciones import parse_metlife_vida_renewal_workbook
from services.agent_scope import profile_allows_insurer
from services.client_promotorias import scope_client_query, normalize_rfc
from services.metlife_agent_directory import normalize_agent_match_key

# 16190 is a delivery-only exception in renewal_agent_api.
DIRECT_CODES = frozenset({'16200', '18412', '73640'})
PARSERS = {'GMM': parse_metlife_gmm_renewal_workbook, 'VIDA': parse_metlife_vida_renewal_workbook}


@lru_cache(maxsize=3)
def _index(signature):
    evidence = defaultdict(set)
    for branch, name, *_ in signature:
        rows, issues = PARSERS[branch](Path(name))
        if any(i.get('severity') == 'critical' for i in issues):
            raise HTTPException(503, 'No se pudo validar la cartera de MetLife.')
        for row in rows:
            p = row.normalized_payload
            number = str(p.get('policy_number') or '').strip()
            if number:
                evidence[number].add((branch, normalize_agent_match_key(p.get('agent_code')),
                                      normalize_rfc(p.get('rfc'))))
    return {n: next(iter(values)) for n, values in evidence.items() if len(values) == 1}


def portfolio_index():
    signature = []
    try:
        for branch in PARSERS:
            path = Path(METLIFE_PATHS['RENOVACIONES_' + branch])
            stat = path.stat()
            signature.append((branch, str(path), stat.st_mtime_ns, stat.st_size))
        return _index(tuple(signature))
    except (OSError, ValueError) as exc:
        raise HTTPException(503, 'Revisa las bases de Renovaciones de MetLife.') from exc


def authorize(profile, write=False):
    access = profile.can_operate if write else profile.can_read
    if not (profile.is_admin and profile.can_read('clientes') and access('contacto')
            and profile_allows_insurer(profile, 'metlife')):
        raise HTTPException(403, 'Sin acceso a Contacto con Clientes.')


def direct_branch(index, number, product, rfc):
    branch, code, source_rfc = index.get(number, ('', '', ''))
    if code not in DIRECT_CODES or product.lower() not in {branch.lower(), 'prod_met_' + branch.lower()}:
        return None
    if source_rfc and normalize_rfc(rfc) != source_rfc:
        return None
    return branch


def eligible(db, profile, client_id=None, policy=None):
    authorize(profile)
    index = portfolio_index()
    visible = scope_client_query(db.query(Client), profile).with_entities(Client.id)
    query = db.query(Policy.policy_number, Policy.product_id, Client.id, Client.full_name,
                     Client.rfc, Client.email, Client.phone).join(Client, Policy.client_id == Client.id).filter(
        func.lower(Policy.insurer_id) == 'metlife', Client.status == 'active',
        Client.identity_status == 'identified', Client.id.in_(visible))
    if client_id:
        query = query.filter(Client.id == client_id)
    if policy:
        query = query.filter(Policy.policy_number == policy)
    result = {}
    for number, product, cid, name, rfc, email, phone in query:
        branch = direct_branch(index, number, product, rfc)
        if branch:
            result[number] = dict(client_id=cid, name=name, branch=branch, policy=number,
                                  email=email or '', phone=phone or '')
    return result
