"""Only use explicitly reconciled numeric aliases for MetLife Vida."""
from database import Policy


def vida_candidate(number):
    number = str(number or '').strip()
    if number.isascii() and number.isdigit() and len(number) < 10:
        return number.zfill(10)
    return None


def verified_vida_alias(policy, number):
    return (policy is not None and policy.insurer_id == 'metlife'
            and policy.product_id == 'prod_met_vida'
            and policy.policy_number == vida_candidate(number)
            and (policy.metadata_json or {}).get('vida_number_alias') == str(number).strip())


def find_vida_alias(db, number):
    candidate = vida_candidate(number)
    if candidate:
        policy = db.query(Policy).filter_by(insurer_id='metlife', policy_number=candidate,
                                             product_id='prod_met_vida').one_or_none()
        if verified_vida_alias(policy, number):
            return policy
    return None


def verified_alias_number(policy):
    if policy:
        alias = (policy.metadata_json or {}).get('vida_number_alias')
        if alias and verified_vida_alias(policy, alias):
            return alias
    return None
