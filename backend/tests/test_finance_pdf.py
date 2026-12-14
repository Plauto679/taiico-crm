import asyncio
import io
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi import HTTPException, UploadFile
from reportlab.pdfgen.canvas import Canvas
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from database import Base
from services import finanzas as finance

ACCOUNT = '0123456789'
CLABE = '012123456789012345'


def statement(*, bank='BBVA', final='90.00', x=408):
    stream = io.BytesIO()
    c = Canvas(stream, pagesize=(612, 792))
    c.setFont('Helvetica', 9)
    if bank == 'BBVA':
        lines = [
            'MAESTRA PYME BBVA MONEDA NACIONAL', 'Periodo DEL 01/10/2026 AL 31/10/2026',
            f'No. de Cuenta {ACCOUNT}', f'No. Cuenta CLABE {CLABE}',
            'Saldo de Operación Inicial 100.00', 'Depósitos / Abonos (+) 1 20.00',
            'Retiros / Cargos (-) 1 30.00', f'Saldo de Operación Final {final}',
            'OPER LIQ COD. DESCRIPCIÓN REFERENCIA CARGOS ABONOS OPERACIÓN LIQUIDACIÓN',
        ]
        movements = [('30/OCT 30/OCT T20 SPEI', 469, '20.00', None),
                     ('30/OCT 30/OCT T17 PAGO', x, '30.00', '90.00')]
    else:
        lines = [
            'Periodo Del 01/Octubre/2026 al 31/Octubre/2026', 'Moneda PESOS',
            f'ENLACE NEGOCIOS BASICA {ACCOUNT} 072 123 45678901234 5 $100.00 $90.00',
            '+ Total de depósitos $20.00', '- Total de retiros $25.00', '+ Intereses Netos Ganados $0.00',
            '- Total de comisiones Cobradas / Pagadas $4.00', '- IVA sobre comisiones (16%) $1.00',
            '- Intereses Cobrados / Pagados $0.00', 'DETALLE DE MOVIMIENTOS (PESOS)',
            '30-SEP-26 SALDO ANTERIOR 100.00',
        ]
        movements = [('01-OCT-26 SPEI', 417, '20.00', '120.00'),
                     ('02-OCT-26 PAGO', 487, '30.00', '90.00')]
    for index, line in enumerate(lines):
        c.drawString(25, 760 - index*16, line)
    for index, (label, column, amount, balance) in enumerate(movements):
        y = 440 - index*18
        c.drawString(25, y, label)
        c.drawRightString(column, y, amount)
        if balance:
            c.drawRightString(534 if bank == 'BBVA' else 559, y, balance)
    if bank != 'BBVA':
        c.drawString(25, 300, 'INVERSION ENLACE NEGOCIOS')
        c.drawString(25, 280, '02-OCT-26 OTRA CUENTA')
    c.save()
    return stream.getvalue()


@pytest.mark.parametrize('key', ['tla_bbva', 'ts_bbva', 'tla_banorte'])
def test_source_and_reconciliation(key):
    rows = finance._parse_statement_pdf(key, statement(bank=finance.SOURCE_META[key][1]))
    assert [row['net_amount'] for row in rows] == [20, -30]
    assert rows[-1]['balance'] == 90
    assert rows[0]['source_page'] == 1
    assert rows[0]['source_filename'].endswith('2026-10.pdf')
    assert finance.parse_canonical_csv(finance.serialize_canonical_csv(rows)) == rows


def test_reject_wrong_totals_columns_bank_or_unreadable():
    for key, pdf in [('ts_bbva', statement(final='91.00')), ('tla_bbva', statement(x=469)),
                     ('tla_banorte', statement()), ('tla_bbva', b'%PDF-bad'), ('tla_amex', statement())]:
        with pytest.raises(ValueError):
            finance._parse_statement_pdf(key, pdf)


def test_preview_publish_and_duplicate_checks(tmp_path, monkeypatch):
    engine = create_engine('sqlite://')
    Base.metadata.create_all(engine)
    monkeypatch.setattr(finance, 'SessionLocal', sessionmaker(bind=engine))
    monkeypatch.setattr(finance, 'RUNTIME_DIR', tmp_path)
    history = tmp_path / 'history.csv'
    monkeypatch.setattr(finance, 'FINANCE_SOURCE_PATHS', {'ts_bbva': history, 'tla_bbva': tmp_path/'other.csv'})
    pdf = statement()
    old = finance._parse_statement_pdf('ts_bbva', pdf)[0]
    old.update(external_id='old', statement_period='2026-09', operation_date=old['operation_date'].replace(month=9))
    history.write_bytes(finance.serialize_canonical_csv([old]))
    finance.sync_source('ts_bbva')
    def preview(key, data):
        upload = UploadFile(filename='test.PDF', file=io.BytesIO(data))
        return asyncio.run(finance.preview_ingestion(key, upload, SimpleNamespace(username='test')))

    with pytest.raises(HTTPException, match='CLABE'):
        preview('tla_bbva', pdf)
    result = preview('ts_bbva', pdf)
    assert result['pdf_totals'] == dict(debits=30, credits=20, closing=90)
    assert (tmp_path / (result['ingestion_id']+'.pdf')).read_bytes() == pdf
    assert len(finance.parse_canonical_csv(history.read_bytes())) == 1
    other = preview('ts_bbva', pdf)
    finance.publish_ingestion(result['ingestion_id'])
    assert finance.overview('TS')['kpis']['active_cash'] == 90
    with pytest.raises(HTTPException, match='periodo'):
        finance.publish_ingestion(other['ingestion_id'])
    with pytest.raises(HTTPException, match='periodo'):
        preview('ts_bbva', pdf+b'\n')
    assert len(finance.parse_canonical_csv(history.read_bytes())) == 3
