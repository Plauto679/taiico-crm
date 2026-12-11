"""AARCO imports must be visible to assigned administrators without MetLife evidence."""
from dataclasses import replace
from datetime import date
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
import pytest

from database import Base, Client, Insurer, Policy, Product, User
from services import aarco_base_loads, clientes
from services.auth import AccessProfile
from services.authorization import current_access_profile
from services.client_promotorias import client_is_visible, scope_client_query

PROFILE = AccessProfile('aarco@example.com', 'admin', ('TAIICO',), '', ('AARCO',),
                        {'clientes': 'operacion'})


@pytest.fixture
def sessions():
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    with factory() as db:
        db.add(User(id='usr_pamela', name='Owner', email='owner@example.com', role='admin'))
        db.commit()
    yield factory
    engine.dispose()


def test_import_creates_visible_client_and_reload_keeps_same_identity(sessions):
    row = {'POLIZA': '001', 'CONTRATANTE': 'Cliente AARCO de prueba',
           'INICIO VIGENCIA': date(2026, 1, 1), 'FIN VIGENCIA': date(2027, 1, 1),
           'PRIMA NETA ANUAL': 100, 'Email': 'client@example.com'}
    with patch.object(aarco_base_loads, 'SessionLocal', sessions), patch.object(
            aarco_base_loads, 'read_rows', return_value=([], {('001', '2026-01-01'): row})):
        assert aarco_base_loads.sync_index()['rows_updated'] == 1
        with sessions() as db:
            original_id = db.query(Client).one().id
        assert aarco_base_loads.sync_index()['rows_updated'] == 1
    with sessions() as db:
        client = db.query(Client).one()
        assert client.id == original_id
        assert not client.promotorias
        assert client_is_visible(client, PROFILE)
        assert [c.id for c in scope_client_query(db.query(Client), PROFILE)] == [original_id]
        db.add(Insurer(id='metlife', name='MetLife'))
        db.add(Product(id='metlife-product', insurer_id='metlife', name='Test', branch='Test'))
        other = Client(full_name='Otro cliente', responsible_user_id='usr_pamela')
        db.add(other); db.flush()
        db.add(Policy(policy_number='other', client_id=other.id, insurer_id='metlife', product_id='metlife-product', effective_start_date=date(2026,1,1), effective_end_date=date(2027,1,1), premium_amount=100, payment_frequency='annual', responsible_user_id='usr_pamela'))
        db.commit()
    app = FastAPI(); app.include_router(clientes.router)
    app.dependency_overrides[current_access_profile] = lambda: PROFILE
    with patch.object(clientes, 'SessionLocal', sessions):
        response = TestClient(app).get('/clientes')
    assert response.status_code == 200
    assert [c['id'] for c in response.json()] == [original_id]


@pytest.mark.parametrize('assigned', [(), ('METLIFE',), ('SURA',)])
def test_aarco_visibility_requires_insurer_assignment(sessions, assigned):
    with sessions() as db:
        db.add(Insurer(id='aarco', name='AARCO'))
        db.add(Product(id='aarco-product', insurer_id='aarco', name='Test', branch='Test'))
        client = Client(full_name='Cliente AARCO', responsible_user_id='usr_pamela')
        db.add(client); db.flush()
        db.add(Policy(policy_number='001', client_id=client.id, insurer_id='aarco', product_id='aarco-product', effective_start_date=date(2026,1,1), effective_end_date=date(2027,1,1), premium_amount=100, payment_frequency='annual', responsible_user_id='usr_pamela'))
        db.commit()
        profile = replace(PROFILE, aseguradoras=assigned)
        assert scope_client_query(db.query(Client), profile).count() == 0
        assert not client_is_visible(client, profile)


def test_agent_does_not_inherit_administrator_aarco_access(sessions):
    with sessions() as db:
        db.add(Insurer(id='aarco', name='AARCO'))
        db.add(Product(id='aarco-product', insurer_id='aarco', name='Test', branch='Test'))
        client = Client(full_name='Cliente AARCO', responsible_user_id='usr_pamela')
        db.add(client); db.flush()
        db.add(Policy(policy_number='001', client_id=client.id, insurer_id='aarco', product_id='aarco-product', effective_start_date=date(2026,1,1), effective_end_date=date(2027,1,1), premium_amount=100, payment_frequency='annual', responsible_user_id='usr_pamela'))
        db.commit()
        profile = replace(PROFILE, role='agente')
        with patch('services.client_promotorias.profile_policy_numbers', return_value=frozenset()):
            assert scope_client_query(db.query(Client), profile).count() == 0
            assert not client_is_visible(client, profile)
