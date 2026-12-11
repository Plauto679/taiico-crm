"""Carrier-specific agent assignments for payment rows and collection actions."""
from collections import defaultdict

from database import Policy, SuraPolicyClient
from services.agent_scope import profile_allows_insurer, profile_policy_numbers, resolve_agent_scope


def collection_policy_numbers(db, insurer, profile):
    """None denotes an administrator; an empty set never grants access.

    MetLife numbers must not authorize a coincidentally numbered SURA/AARCO
    policy. Ambiguous legacy SURA identities and shared agent policies fail closed.
    """
    if not profile_allows_insurer(profile, insurer):
        return frozenset()
    if not profile.is_agent:
        return None
    if insurer.lower() == 'metlife':
        return profile_policy_numbers(profile) or frozenset()
    scope = resolve_agent_scope(profile)
    if not scope or not scope.keys:
        return frozenset()
    carrier = 'sura' if insurer.upper() == 'SURA' else 'aarco'
    policies = db.query(Policy).filter(Policy.insurer_id == carrier).all()
    allowed = {}
    if carrier == 'aarco':
        for policy in policies:
            source = (policy.metadata_json or {}).get('aarco_source') or {}
            allowed[policy.id] = scope.allows_key(source.get('AGENTE'))
    else:
        from services.sura_emision import applied_loads, policies_from
        summaries = policies_from(applied_loads(db)).values()
        by_number = defaultdict(list)
        for summary in summaries:
            by_number[summary['policy_number']].append(summary)
            by_number[summary['policy_key']].append(summary)
        links = {link.policy_id: link for link in db.query(SuraPolicyClient).all()}
        for policy in policies:
            matches = by_number.get(policy.policy_number.strip(), [])
            if len(matches) != 1:
                allowed[policy.id] = False
                continue
            summary = matches[0]
            link = links.get(summary['id'])
            allowed[policy.id] = bool(link and not link.issue and link.client_id == policy.client_id
                and summary['agent_codes'] and all(scope.allows_key(key) for key in summary['agent_codes']))
    by_number = defaultdict(list)
    for policy in policies:
        by_number[policy.policy_number.strip()].append(allowed.get(policy.id, False))
    return frozenset(number for number, matches in by_number.items() if all(matches))
