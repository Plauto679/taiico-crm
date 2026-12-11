from __future__ import annotations

from collections import defaultdict
from pathlib import Path
import re
import unicodedata

from sqlalchemy import and_, false, func, or_
from sqlalchemy.orm import joinedload, object_session, selectinload

from config import METLIFE_PATHS
from database import Client, ClientPromotoria, Policy, SuraPolicyClient
from parsers.metlife_gmm_renovaciones import parse_metlife_gmm_renewal_workbook
from parsers.metlife_vida_renovaciones import parse_metlife_vida_renewal_workbook
from services.auth import AccessProfile, PROMOTORIAS
from services.authorization import normalize_promotoria
from services.metlife_agent_directory import normalize_agent_match_key
from services.agent_scope import profile_policy_numbers, profile_allows_insurer, resolve_agent_scope


def _sura_client_ids(db, profile):
    if not profile_allows_insurer(profile, 'SURA'):
        return []
    scope = resolve_agent_scope(profile)
    links = db.query(SuraPolicyClient).filter(SuraPolicyClient.issue.is_(None), SuraPolicyClient.client_id.isnot(None)).all()
    return [link.client_id for link in links if scope is None or
            (link.agent_codes and all(scope.allows_key(k) for k in link.agent_codes))]


def normalize_identity(value: object) -> str:
    text = " ".join(str(value or "").strip().casefold().split())
    return "".join(
        character
        for character in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(character)
    )


def normalize_rfc(value: object) -> str:
    return re.sub(r"[\s-]+", "", str(value or "").strip()).upper()


def valid_promotoria(value: object) -> bool:
    return normalize_promotoria(value) in set(PROMOTORIAS)


def scope_client_query(query, profile: AccessProfile):
    query = query.options(selectinload(Client.promotorias))
    # An explicit insurer assignment also constrains central administrators.
    if profile.is_central_admin and not profile.aseguradoras:
        return query
    sura_ids = _sura_client_ids(query.session, profile)
    if profile.is_agent:
        policy_numbers = (profile_policy_numbers(profile) or ()) if profile_allows_insurer(profile, 'METLIFE') else ()
        return query.filter(or_(
            Client.id.in_(sura_ids),
            Client.id.in_(query.session.query(Policy.client_id).filter(
                func.lower(Policy.insurer_id) == 'metlife',
                Policy.policy_number.in_(tuple(policy_numbers)),
            )),
        )).distinct()
    if not profile.is_admin:
        return query.filter(false())

    insurers = [insurer for (insurer,) in query.session.query(Policy.insurer_id).distinct()
                if profile_allows_insurer(profile, insurer)]
    allowed_policy = Client.id.in_(query.session.query(Policy.client_id).filter(Policy.insurer_id.in_(insurers)))
    allowed_promotorias = tuple(normalize_promotoria(value) for value in profile.promotorias
                               if valid_promotoria(value))
    promotoria_match = Client.promotorias.any(ClientPromotoria.promotoria.in_(allowed_promotorias))
    # Clients without any policy retain their existing promotoria scope. A
    # promotoria must never bypass a known, unassigned insurer relationship.
    unclassified = and_(
        ~Client.id.in_(query.session.query(Policy.client_id)),
        ~Client.id.in_(query.session.query(SuraPolicyClient.client_id).filter(SuraPolicyClient.client_id.isnot(None))),
    )
    if profile.aseguradoras:
        return query.filter(or_(
            allowed_policy, Client.id.in_(sura_ids), and_(unclassified, promotoria_match),
        )).distinct()
    # Legacy MetLife administrators have a promotoria assignment, rather than
    # an explicit insurer list. Preserve that narrower portfolio boundary.
    return query.filter(and_(promotoria_match, or_(allowed_policy, unclassified))).distinct()


def client_is_visible(client: Client, profile: AccessProfile) -> bool:
    # Use the same rule for individual checks and list/search/update queries.
    db = object_session(client)
    if db is None:
        return False
    return scope_client_query(db.query(Client), profile).filter(Client.id == client.id).first() is not None


def assign_profile_promotorias(client: Client, profile: AccessProfile) -> None:
    if profile.is_central_admin and not profile.aseguradoras:
        return
    existing = {normalize_promotoria(row.promotoria) for row in client.promotorias}
    for value in profile.promotorias:
        promotoria = normalize_promotoria(value)
        if promotoria and promotoria not in existing:
            client.promotorias.append(
                ClientPromotoria(
                    promotoria=promotoria,
                    sources_json=[{"source": "crm_user_scope", "reference": profile.username}],
                )
            )
            existing.add(promotoria)


def _unique_name_promotorias(agents: list[dict]) -> dict[str, str]:
    candidates: dict[str, set[str]] = defaultdict(set)
    for agent in agents:
        name = normalize_identity(agent.get("nombre"))
        promotoria = normalize_promotoria(agent.get("promotoria"))
        if name and promotoria:
            candidates[name].add(promotoria)
    return {name: next(iter(values)) for name, values in candidates.items() if len(values) == 1}


def _agent_key_promotorias(agents: list[dict]) -> dict[str, str]:
    candidates: dict[str, set[str]] = defaultdict(set)
    for agent in agents:
        promotoria = normalize_promotoria(agent.get("promotoria"))
        for field in ("clave_definitiva", "clave_arranque"):
            key = normalize_agent_match_key(agent.get(field))
            if key and promotoria:
                candidates[key].add(promotoria)
    return {key: next(iter(values)) for key, values in candidates.items() if len(values) == 1}


def collect_client_promotoria_evidence(db, *, agents: list[dict] | None = None) -> list[dict]:
    if agents is None:
        # Imported lazily because the Agents workbook helper shares the
        # Pendientes workbook downloader, which itself imports Clientes.
        from services.agentes import load_agents_directory

        agents = load_agents_directory()["agents"]
    by_name = _unique_name_promotorias(agents)
    by_key = _agent_key_promotorias(agents)
    known_promotorias = {
        normalize_promotoria(agent.get("promotoria"))
        for agent in agents
        if normalize_promotoria(agent.get("promotoria"))
    }
    clients = db.query(Client).options(joinedload(Client.policies)).all()
    by_rfc: dict[str, list[Client]] = defaultdict(list)
    by_policy: dict[str, list[Client]] = defaultdict(list)
    for client in clients:
        rfc = normalize_rfc(client.rfc)
        if rfc:
            by_rfc[rfc].append(client)
        for policy in client.policies:
            number = str(policy.policy_number or "").strip()
            if number:
                by_policy[number].append(client)

    evidence: dict[tuple[str, str], list[dict]] = defaultdict(list)

    def add(client: Client, promotoria: str, source: str, reference: str) -> None:
        normalized = normalize_promotoria(promotoria)
        item = {"source": source, "reference": reference}
        if normalized and item not in evidence[(client.id, normalized)]:
            evidence[(client.id, normalized)].append(item)

    for client in clients:
        prospectador = normalize_identity((client.metadata_json or {}).get("prospectador"))
        if prospectador in by_name:
            add(client, by_name[prospectador], "client_metadata.prospectador", prospectador)
        for policy in client.policies:
            metadata = policy.metadata_json or {}
            for field in ("prospector", "prospectador", "prospector_name"):
                prospectador = normalize_identity(metadata.get(field))
                if prospectador in by_name:
                    add(client, by_name[prospectador], f"policy_metadata.{field}", policy.policy_number)

    renewal_sources = (
        (Path(METLIFE_PATHS["RENOVACIONES_GMM"]), parse_metlife_gmm_renewal_workbook, "metlife_gmm_renewals"),
        (Path(METLIFE_PATHS["RENOVACIONES_VIDA"]), parse_metlife_vida_renewal_workbook, "metlife_vida_renewals"),
    )
    for path, parser, source in renewal_sources:
        if not path.exists():
            continue
        rows, issues = parser(path)
        if any(issue.get("severity") == "critical" for issue in issues):
            continue
        for row in rows:
            payload = row.normalized_payload
            key = normalize_agent_match_key(payload.get("agent_code"))
            source_promotoria = normalize_promotoria(payload.get("promotoria"))
            promotoria = (
                source_promotoria if source_promotoria in known_promotorias else by_key.get(key, "")
            )
            if not promotoria:
                continue
            policy_number = str(payload.get("policy_number") or "").strip()
            rfc = normalize_rfc(payload.get("rfc"))
            matches = list(by_rfc.get(rfc, ())) if rfc else []
            if not matches:
                matches = list(by_policy.get(policy_number, ()))
            for client in matches:
                add(client, promotoria, source, rfc or policy_number)

    return [
        {
            "client_id": client_id,
            "promotoria": promotoria,
            "sources": sources,
        }
        for (client_id, promotoria), sources in sorted(evidence.items())
    ]


def sync_client_promotorias(db, *, agents: list[dict] | None = None) -> dict:
    evidence = collect_client_promotoria_evidence(db, agents=agents)
    existing = {
        (row.client_id, normalize_promotoria(row.promotoria)): row
        for row in db.query(ClientPromotoria).all()
    }
    created = 0
    updated = 0
    for item in evidence:
        key = (item["client_id"], item["promotoria"])
        row = existing.get(key)
        if row is None:
            db.add(
                ClientPromotoria(
                    client_id=item["client_id"],
                    promotoria=item["promotoria"],
                    sources_json=item["sources"],
                )
            )
            created += 1
        elif row.sources_json != item["sources"]:
            preserved = [source for source in (row.sources_json or []) if source.get("source") == "crm_user_scope"]
            row.sources_json = preserved + [source for source in item["sources"] if source not in preserved]
            updated += 1
    db.flush()
    return {
        "evidence_count": len(evidence),
        "created": created,
        "updated": updated,
        "linked_clients": (
            db.query(ClientPromotoria.client_id)
            .filter(ClientPromotoria.promotoria.in_(PROMOTORIAS))
            .distinct()
            .count()
        ),
    }
