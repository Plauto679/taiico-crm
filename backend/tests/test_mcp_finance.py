from dataclasses import replace
from datetime import date
from decimal import Decimal
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database import Base, FinanceMovement, FinanceProjection, FinanceSourceState
from services import finanzas
from services.external_mcp import identity
from test_external_mcp import client, tokens, rpc, refresh, USER

NAMES = {'get_finance_overview', 'list_finance_movements', 'get_finance_cash_flow'}
PERIOD = {'date_from': '2026-12-01', 'date_to': '2026-12-31', 'company': 'TLA'}


@pytest.fixture
def finance_db():
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    with factory() as db:
        db.add(FinanceSourceState(key='fixture', company='TLA', bank='BBVA', available=True, row_count=3, source_path='/private/source.csv'))
        for id, company, amount in [('in', 'TLA', 500), ('out', 'TLA', -120), ('other', 'TS', 900)]:
            db.add(FinanceMovement(id=id, source_key='fixture', external_id=id, company=company,
                   bank='BBVA', currency='MXN', operation_date=date(2026,12,5),
                   original_description='FICTICIO', debit=max(-amount, 0), credit=max(amount, 0),
                   net_amount=amount, balance=0, source_filename='/private/source.csv'))
        for company in ('TLA', 'TS'):
            db.add(FinanceProjection(company=company, due_date=date.today(), concept='FICTICIO',
                   amount=Decimal('-20'), scenario='base', status='activa', source='manual', created_by='test'))
        db.commit()
    with patch.object(finanzas, 'SessionLocal', factory):
        yield factory
    engine.dispose()


def call(client, access, name, args):
    return rpc(client, access, 'tools/call', {'name': name, 'arguments': args}).json()['result']


def test_finance_consent_permission_filters_and_revocation(client, finance_db):
    issued = tokens(client, 'profile:read finance:read')
    access = issued['access_token']
    # Consent alone does not give access to financial data.
    with patch.object(finanzas, 'overview') as query:
        assert call(client, access, 'get_finance_overview', PERIOD)['isError']
        query.assert_not_called()
    credentials, profiles = identity.directory()
    enabled = replace(profiles['user@test'], module_permissions={'finanzas': 'lectura'})
    with patch.object(identity, 'directory', return_value=(credentials, {'user@test': enabled})):
        assert NAMES <= {t['name'] for t in rpc(client, access).json()['result']['tools']}
        overview = call(client, access, 'get_finance_overview', PERIOD)['structuredContent']['data']
        assert overview['kpis']['entries_month'] == 500
        assert overview['kpis']['exits_month'] == 120
        assert overview['kpis']['net_flow_month'] == 380
        assert 'error' not in overview['sources'][0]
        first = call(client, access, 'list_finance_movements', {**PERIOD, 'page_size': 1})['structuredContent']['data']
        second = call(client, access, 'list_finance_movements', {**PERIOD, 'page_size': 1, 'page': 2})['structuredContent']['data']
        assert first['total'] == 2 and first['next_page'] == 2 and second['next_page'] is None
        assert {first['items'][0]['id'], second['items'][0]['id']} == {'in', 'out'}
        assert 'archivo_fuente' not in first['items'][0]
        assert 'cuenta' not in first['items'][0] and 'clabe' not in first['items'][0]
        flow = call(client, access, 'get_finance_cash_flow', {'company': 'TLA'})['structuredContent']['data']
        assert flow['total_items'] == 1 and flow['total'] == -20
        assert flow['items'][0]['company'] == 'TLA'
        old = tokens(client, 'profile:read')
        assert call(client, old['access_token'], 'get_finance_overview', PERIOD)['isError']
        assert refresh(client, old['refresh_token'], scope='profile:read finance:read').status_code == 400
        for bad in ({**PERIOD, 'company': '*'}, {**PERIOD, 'date_to': '2026-11-01'},
                    {**PERIOD, 'date_to': '2026-02-30'}, {**PERIOD, 'username': 'other'}):
            assert call(client, access, 'get_finance_overview', bad)['isError']
    # Removing the module takes effect with the same token.
    assert call(client, access, 'get_finance_overview', PERIOD)['isError']
    assert client.post('/external/revoke', data={'client_id':'assistant','token':issued['refresh_token']}).status_code == 200
    assert rpc(client, access).status_code == 401
