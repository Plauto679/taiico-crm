from jobs.reconcile_sura_pdf_expedientes import candidates,cover_rfc
from types import SimpleNamespace as NS
import pytest
ROW={'poliza_sura':'1-211-102424813','contratante_sura':'DIANA ISABEL RODRIGUEZ VELAZQUEZ','inicio_sura':'2026-08-19','fin_sura':'2027-08-19'}
TEXT='Oficina   Ramo   Póliza no.\n1         211    102424813\nDatos del contratante\nDIANA ISABEL RODRIGUEZ VELAZQUEZ\n19/08/2026 19/08/2027\nRFC ROVD940403MMC\nBienes asegurados'

def test_cross_changed_number():
 p={'end_date':'2026-08-19','branch':'211','contractors':['RODRIGUEZ VELAZQUEZ DIANA ISABEL']}
 assert candidates([p],ROW)==[p]
 assert candidates([{**p,'branch':'420'}],ROW)==[]
 assert candidates([{**p,'end_date':'2026-08-18'}],ROW)==[]
 assert candidates([{**p,'contractors':['Otro Cliente']}],ROW)==[]

@pytest.mark.parametrize('text,ok',[(TEXT,True),(TEXT.replace('ROVD940403MMC','XAXX010101000'),False),(TEXT.replace('102424813','102424814'),False),(TEXT.replace('19/08/2027','19/08/2028'),False),(TEXT.replace('DIANA ISABEL','OTRA PERSONA'),False)])
def test_cover_evidence(monkeypatch,text,ok):
 monkeypatch.setattr('jobs.reconcile_sura_pdf_expedientes.PdfReader',lambda _:NS(pages=[NS(extract_text=lambda **kw:text)]))
 if ok:assert cover_rfc(b'fixture',ROW)=='ROVD940403MMC'
 else:
  with pytest.raises(ValueError):cover_rfc(b'fixture',ROW)
