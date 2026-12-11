"""Client scope follows insurer assignments across both policy stores."""
from dataclasses import replace
from datetime import date
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database import Base, Client, ClientPromotoria, Insurer, Policy, Product, SuraPolicyClient, User
from services.auth import AccessProfile, PROMOTORIAS
from services.client_promotorias import scope_client_query, client_is_visible
from services.clientes import _client_query

BASE = AccessProfile('scoped@example.com', 'admin', ('TAIICO',), '', ('SURA',), {'clientes': 'operacion'})


@pytest.fixture
def db():
    engine = create_engine('sqlite://')
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as session:
        session.add(User(id='owner', name='Owner', email='owner@example.com', role='admin'))
        for insurer in ('metlife', 'sura', 'aarco', 'axa'):
            session.add(Insurer(id=insurer, name=insurer))
            session.add(Product(id=insurer, insurer_id=insurer, name=insurer, branch='test'))
        for key in ('metlife', 'sura', 'aarco', 'axa', 'emission', 'mixed', 'unclassified', 'no_scope', 'issue'):
            client = Client(id=key, full_name=key, responsible_user_id='owner')
            session.add(client)
            if key not in ('emission', 'no_scope'):
                client.promotorias.append(ClientPromotoria(promotoria='TAIICO', sources_json=[]))
        session.flush()
        for insurer in ('metlife', 'sura', 'aarco', 'axa'):
            session.add(Policy(id=insurer, policy_number=insurer, client_id=insurer, insurer_id=insurer,
                               product_id=insurer, responsible_user_id='owner',
                               effective_start_date=date(2026,1,1), effective_end_date=date(2027,1,1),
                               premium_amount=100, payment_frequency='annual'))
        for key, codes, issue in [('emission', ['123'], None), ('mixed', ['123','999'], None), ('issue', ['123'], 'Identity conflict')]:
            session.add(SuraPolicyClient(policy_id=key, client_id=key, source_names=[key], agent_codes=codes, issue=issue))
        session.commit()
        yield session
    engine.dispose()


@pytest.mark.parametrize('insurers,expected', [
    (('SURA',), {'sura','emission','mixed','unclassified'}),
    (('Promotoría Sura',), {'sura','emission','mixed','unclassified'}),
    (('METLIFE',), {'metlife','unclassified'}),
    (('AARCO',), {'aarco','axa','unclassified'}),
    (('AXA',), {'aarco','axa','unclassified'}),
    (('AARCO & AXA',), {'aarco','axa','unclassified'}),
    (('SURA','METLIFE'), {'sura','emission','mixed','metlife','unclassified'}),
])
@pytest.mark.parametrize('central', [False, True])
def test_assignments_override_promotoria_and_central_role(db, insurers, expected, central):
    profile = replace(BASE, aseguradoras=insurers, promotorias=PROMOTORIAS if central else ('TAIICO',))
    assert {c.id for c in scope_client_query(db.query(Client), profile)} == expected
    for c in db.query(Client):
        assert client_is_visible(c, profile) == (c.id in expected)
        assert (_client_query(db, c.id, None, profile) is not None) == (c.id in expected)


def test_legacy_promotoria_and_unrestricted_central_profiles(db):
    legacy = replace(BASE, aseguradoras=())
    assert {c.id for c in scope_client_query(db.query(Client), legacy)} == {'metlife','unclassified'}
    central = replace(legacy, promotorias=PROMOTORIAS)
    assert scope_client_query(db.query(Client), central).count() == db.query(Client).count()


def test_sura_clients_do_not_need_metlife_promotoria(db):
    profile = replace(BASE, promotorias=())
    assert {c.id for c in scope_client_query(db.query(Client), profile)} == {'sura','emission','mixed'}


def test_shared_client_visible_through_any_assigned_insurer(db):
    db.get(Policy, 'aarco').client_id = 'metlife'
    db.commit()
    for insurer in ('METLIFE','AARCO'):
        assert client_is_visible(db.get(Client,'metlife'), replace(BASE, aseguradoras=(insurer,)))


def test_agent_keeps_own_sura_codes_and_does_not_gain_metlife_via_stale_index(db):
    from types import SimpleNamespace
    profile = replace(BASE, role='agente')
    with patch('services.client_promotorias.resolve_agent_scope', return_value=SimpleNamespace(allows_key=lambda k:k=='123')), patch('services.client_promotorias.profile_policy_numbers', return_value={'metlife'}):
        assert {c.id for c in scope_client_query(db.query(Client),profile)} == {'emission'}
        profile = replace(profile, aseguradoras=('METLIFE',))
        assert {c.id for c in scope_client_query(db.query(Client),profile)} == {'metlife'}


def test_new_client_of_insurer_restricted_central_admin_remains_visible(db):
    from services.client_promotorias import assign_profile_promotorias
    profile = replace(BASE, promotorias=PROMOTORIAS, aseguradoras=('METLIFE',))
    client = Client(full_name='New manual client', responsible_user_id='owner')
    assign_profile_promotorias(client, profile)
    db.add(client); db.flush()
    assert client_is_visible(client, profile)
