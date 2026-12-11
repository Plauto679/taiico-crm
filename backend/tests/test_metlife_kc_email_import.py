from scripts.import_metlife_kc_emails import build_plan


def row(number='00123', original='00099', email='NEW@EXAMPLE.COM', source_row=2):
    return dict(NPOLIZA=number, NPOLORG=original, EMAILDES=email, source_row=source_row)


def policy(number='123', client='c', insurer='metlife', metadata=None):
    return dict(policy_number=number, client_id=client, insurer_id=insurer, metadata=metadata or {})


CLIENTS = {'c':dict(full_name='Client',email=None), 'other':dict(full_name='Other',email=None)}


def test_current_and_original_number_match_and_normalize_email():
    for p in (policy(), policy('99'), policy('55',metadata={'current_policy_number':'00123'})):
        plan = build_plan([row()], [p], CLIENTS)
        assert plan['changes'][0]['after'] == 'new@example.com'
        assert plan['summary']['emails_added'] == 1


def test_existing_email_replacement_preserves_before_and_duplicate_rows_update_once():
    clients = {'c':dict(full_name='Client',email='old@example.com')}
    plan = build_plan([row(),row(source_row=3)], [policy()], clients)
    assert len(plan['changes']) == 1
    assert plan['changes'][0]['before'] == 'old@example.com'
    assert plan['changes'][0]['source_rows'] == [2,3]
    clients['c']['email'] = 'new@example.com'
    assert not build_plan([row()], [policy()], clients)['changes']


def test_blank_invalid_and_other_insurer_never_update():
    for source in [row(email=''),row(email='invalid'),row(email='x..y@example.com')]:
        assert not build_plan([source], [policy()], CLIENTS)['changes']
    assert not build_plan([row()], [policy(insurer='sura')], CLIENTS)['changes']


def test_disagreement_between_current_and_original_client_blocks_all_evidence():
    rows = [row(),row(number='555',original='444')]
    policies = [policy(),policy('99','other'),policy('555')]
    assert not build_plan(rows, policies, CLIENTS)['changes']


def test_conflicting_emails_on_other_client_policy_are_not_arbitrarily_selected():
    rows = [row(),row(number='555',original='444',email='different@example.com')]
    assert not build_plan(rows,[policy(),policy('555')],CLIENTS)['changes']


def test_unmatched_renewal_conflict_in_same_original_chain_blocks_update():
    rows = [row(),row(number='555',email='different@example.com')]
    assert not build_plan(rows,[policy()],CLIENTS)['changes']


def test_invalid_source_for_same_client_blocks_other_candidate():
    rows = [row(),row(number='555',original='444',email='invalid')]
    assert not build_plan(rows,[policy(),policy('555')],CLIENTS)['changes']
