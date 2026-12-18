"""MetLife direct portfolio. Delivery exceptions never confer ownership."""
import re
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
    return _portfolio(db, profile, client_id, policy)


def authorize_mail(profile):
    """Called only after checking the separate per-mailbox authorization."""
    if not (profile.is_admin and profile.can_read('configuracion_mail') and
            profile.can_read('clientes') and profile_allows_insurer(profile, 'metlife')):
        raise HTTPException(403, 'Revisa los permisos de Mail, Clientes y MetLife.')


def mail_portfolio(db, profile):
    authorize_mail(profile)
    return _portfolio(db, profile, None, None)


def _portfolio(db, profile, client_id, policy):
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


def referenced_policy(text, direct, mixed):
    """Return a direct policy, an empty general reference, or None to exclude."""
    tokens=set(re.findall(r'(?<!\w)[0-9]+(?!\w)',text))
    hits=tokens.intersection(direct)
    if len(hits)>1:
        return None
    if not hits:
        return None if mixed else ''
    number=next(iter(hits))
    if mixed:
        # A phone, amount or unrelated folio must never grant portfolio access.
        if len(number)<5 or any(len(t)>=5 and t!=number for t in tokens):
            return None
        label=r'(?i)\b(?:p[oó]liza(?:\s+(?:de\s+)?(?:vida|gmm))?|vida|gmm)\s*(?:n[úu]m(?:ero)?\.?|no\.?)?\s*[:#-]?\s*'
        if not re.search(label+re.escape(number)+r'(?![\w/-])',text):
            return None
    return number


def branch_conflict(text,item):
    labels={s.upper() for s in re.findall(r'(?i)\b(vida|gmm)\b(?=\s*[:#-]?\s*'+re.escape(item['policy'])+r'\b)',text)}
    return bool(labels-{item['branch'].upper()})
