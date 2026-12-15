from datetime import date
import io
from types import SimpleNamespace
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from reportlab.pdfgen.canvas import Canvas
from services import mesa_rules as rules
from services.auth import AccessProfile
from services.authorization import current_access_profile


def actor(name='owner', role='admin'):
    return AccessProfile(username=name,role=role,rfc='TEST',promotorias=('TAIICO',),
                         aseguradoras=('METLIFE',),module_permissions={'pendientes':'operacion'})


@pytest.fixture
def client(monkeypatch,tmp_path):
    monkeypatch.setenv('MESA_RULES_DB',str(tmp_path/'db'))
    monkeypatch.setenv('MESA_OWNER_USERNAME','owner')
    monkeypatch.setenv('MESA_OPERATOR_USERNAMES','staff,agent')
    app=FastAPI()
    app.include_router(rules.router)
    app.dependency_overrides[current_access_profile]=actor
    return TestClient(app)


def test_access_history_draft_and_rotation(client):
    first=client.get('/rules').json()
    assert first['published']==0 and first['owner']
    data=dict(revision=0,action='draft',catalog=first['catalog'])
    assert client.post('/rules',json=data).status_code==200
    assert rules.active()==(0,None)
    assert client.post('/rules',json=data).status_code==409
    assert client.post('/rules',json=dict(revision=1,action='access',grants=['unknown'])).status_code==403
    assert client.post('/rules',json=dict(revision=1,action='access',grants=['staff','agent'])).status_code==200
    assert not rules.allowed(actor('agent','agente'))
    client.app.dependency_overrides[current_access_profile]=lambda:actor('staff')
    assert client.get('/rules').json()['owner'] is False
    assert client.post('/rules',json=dict(revision=2,action='access',grants=[])).status_code==403
    assert client.post('/rules',json={**data,'action':'publish','revision':2}).status_code==200
    assert rules.active()[0]==3
    assert client.get('/rules/versions/1').json()==first['catalog']
    client.app.dependency_overrides[current_access_profile]=lambda:actor('agent','agente')
    assert client.get('/rules').status_code==403
    assert client.get('/rules/versions/1').status_code==403


def test_sample_is_not_written(client):
    buf=io.BytesIO()
    pdf=Canvas(buf);pdf.drawString(70,700,'Proveedor ficticio');pdf.save()
    result=client.post('/rules/sample',files={'document':('sample.pdf',buf.getvalue(),'application/pdf')})
    assert 'Proveedor ficticio' in result.json()['text']
    assert not rules.db_path().exists()


def record(code,text,catalog=None,product='GMM'):
    return rules.match(catalog or rules.example(),product,code,[dict(page=1,text=text)])


def test_variants_by_provider_product_exclusion_and_ambiguity():
    assert record('proof','CFE\nFecha de emisión: 01/11/2026')['fields']['fecha_emision'][0]['value']=='01/11/2026'
    assert record('proof','TELMEX\nFecha de expedicion\n01/11/2026')['names']==['Recibo de telefonía']
    assert record('proof','CFE y Telmex')['status']=='ambiguous'
    assert record('proof','no identificado')['status']=='unknown'
    assert record('letter','Sign Now Constancia de entrevista')['names']==['Carta digital']
    assert record('sud','Seguro de Vida')['status']=='unknown'
    assert record('sud','Seguro de Vida',product='Vida')['status']=='matched'
    cat=rules.example()
    cat.variants.append(cat.variants[4].model_copy(update={'markers':'CFE\nVersión 2027','name':'CFE nueva'}))
    assert record('proof','CFE versión 2027',cat)['names']==['CFE nueva']


@pytest.mark.parametrize('issued,status',[('30/09/2026','pass'),('29/09/2026','warning'),('01/01/2027','error'),('31/09/2026','review')])
def test_calendar_boundaries(issued,status):
    results=rules.evaluate(rules.example(),'GMM',[record('proof','CFE\nFecha de emisión: '+issued)],date(2026,12,31))
    assert results[0]['status']==status


@pytest.mark.parametrize('amount,status',[('1,000.00 MXN','pass'),('999','error'),('1,000 USD','error'),('1,000 UMAM','error'),('1,000 UMAM $10,000','review')])
def test_amount_comparison(amount,status):
    records=[record('sud','Gastos médicos mayores\nSuma asegurada: $1000'),record('quote','Cotización\nSuma asegurada: '+amount)]
    assert rules.evaluate(rules.example(),'GMM',records,date.today())[1]['status']==status


def test_person_condition_and_repeated_values():
    c=rules.example()
    c.rules[1].relation='different'
    q=record('quote','Cotización\nSuma asegurada: 3')
    for person,expected in [('Ana','skip'),('Eva','error'),('','review'),('Eva\nAsegurado: Zoe','review')]:
        sud=record('sud','Gastos médicos mayores\nSuma asegurada: 4\nContratante: Ana\nAsegurado: '+person)
        assert rules.evaluate(c,'GMM',[sud,q],date.today())[1]['status']==expected


def test_review_is_pinned_and_corrections_recompute():
    catalog=rules.example()
    docs=[]
    for code,text in [('sud','Gastos médicos mayores\nSuma asegurada: 99'),('quote','Cotización\nSuma asegurada: 100')]:
        d=dict(id=code,kind=rules.DOCS[code],sha256='a'*64)
        d['extraction_snapshot']=rules.apply(catalog,7,d,dict(candidates=[],pages=[dict(page=1,text=text)]))
        docs.append(d)
    item=SimpleNamespace(documents=docs,status='reviewing',history=[dict(action='claim',catalog_revision=7,rule_catalog=catalog.model_dump(),rule_date='2026-12-14')])
    assert rules.report(item)['results'][1]['status']=='pending'
    for doc in docs:
        cid=doc['extraction_snapshot']['candidates'][0]['id']
        doc['extraction_reviews']=[dict(candidate_id=cid,decision='confirmed')]
    assert rules.report(item)['results'][1]['status']=='error'
    cid=docs[0]['extraction_snapshot']['candidates'][0]['id']
    docs[0]['extraction_reviews']=[dict(candidate_id=cid,decision='corrected',value='100')]
    assert rules.report(item)['results'][1]['status']=='pass'
    docs[0]['extraction_reviews'].append(dict(candidate_id=cid,decision='rejected',value='99'))
    assert rules.report(item)['manual']


def test_owner_can_restore_reader_from_accesos_and_preserve_team(client):
    from services import accesos, home_widgets
    client.app.include_router(accesos.router)
    manager = actor()
    manager.module_permissions['accesos'] = 'operacion'
    client.app.dependency_overrides[current_access_profile] = lambda: manager
    assert client.post('/rules', json=dict(revision=0, action='access', grants=['staff'])).status_code == 200
    catalog = client.get('/rules').json()['catalog']
    assert client.post('/rules', json=dict(revision=1, action='draft', catalog=catalog)).status_code == 200
    panel = client.get('/accesos/config').json()['reader']
    assert panel['users']['owner'] and panel['users']['staff']
    body = dict(username='owner',enabled=False,revision=panel['revision'])
    assert client.put('/accesos/lector',json=body).status_code == 200
    assert client.get('/rules').status_code == 403
    assert 'mesa_lector' not in home_widgets.allowed_widgets(manager)
    assert rules.allowed(actor('staff'))
    assert client.put('/accesos/lector',json=body).status_code == 409
    panel = client.get('/accesos/config').json()['reader']
    assert not panel['users']['owner']
    body.update(enabled=True,revision=panel['revision'])
    assert client.put('/accesos/lector',json={**body,'username':'other'}).status_code == 403
    assert client.put('/accesos/lector',json=body).status_code == 200
    assert 'mesa_lector' in home_widgets.allowed_widgets(manager)
    after = client.get('/rules').json()
    assert after['catalog'] == catalog and after['grants'] == ['staff'] and after['published'] == 0
    for profile in (actor('staff'), actor('agent','agente'), actor()):
        client.app.dependency_overrides[current_access_profile] = lambda: profile
        assert 'reader' not in client.get('/accesos/config').json()
        assert client.put('/accesos/lector',json=body).status_code == 403


def test_visual_editor(client):
    buf=io.BytesIO()
    pdf=Canvas(buf)
    pdf.drawString(70,700,'Cotizacion')
    pdf.showPage()
    pdf.drawString(70,670,'Plan: Practico')
    pdf.save()
    files={'document':('example.pdf',buf.getvalue(),'application/pdf')}
    sample=client.post('/rules/sample?visual=true',files=files)
    assert sample.status_code==200 and len(sample.json()['geometry'])==2
    data=dict(text=sample.json()['text'],fields=[dict(key='plan',label='Plan:'),{}],
              markers='Cotización\nPlan',exclude='Campaña')
    result=client.post('/rules/inspect',json=data).json()
    assert result['fields']==[[dict(value='Practico',page=2,label='Plan: Practico')],None]
    assert [s['page'] for s in result['signals']]==[1,2,None]
    view=client.post('/rules/visual/2',files=files)
    assert view.headers['cache-control']=='private, no-store'
    word=next(w for w in view.json()['words'] if w['text']=='Practico')
    assert 0<word['x']<1 and 0<word['y']<1
    assert client.post('/rules/visual/3',files=files).status_code==422
    assert client.post('/rules/reference/'+'a'*64).status_code==404
    client.app.dependency_overrides[current_access_profile]=lambda:actor('outsider')
    assert client.post('/rules/reference/'+'a'*64).status_code==403
    assert client.post('/rules/visual/1',files=files).status_code==403


def test_sat_address_requires_same_page_and_unambiguous_components():
    field=rules.Mapping(key='direccion',label='Datos del domicilio registrado',position='sat_address')
    text="""Código Postal:01234
Nombre de Vialidad: Ejemplo
Número Interior: 15
Nombre de la Entidad Federativa: Estado
Número Exterior: 410
Nombre de la Colonia: Centro
Nombre del Municipio o Demarcación Territorial: Municipio"""
    def read(t):
        return rules.values(field,[dict(page=1,text=t)])
    result=read(text)[0]
    assert result['value']=='Ejemplo 410 Int. 15, Col. Centro, Municipio, Estado, C.P. 01234'
    assert len(result['parts'])==7
    assert 'Int.' not in read(text.replace('Interior: 15','Interior:'))[0]['value']
    assert not read('Nombre de la Colonia: Centro')
    assert not read(text+'\nNúmero Exterior: 12')
    assert not read(text.replace('01234','O1234'))


def test_early_age_before_cross_check_without_draft():
    docs=[]
    for code,text in [('sud','Actualización Mensual (UMAM)\n10,000'),('quote','SumaAsegurada\n10,000 UMAM'),
                      ('proof','Fecha de impresión: 01/12/2026\nFecha de emisión: 13/09/2026')]:
        doc=dict(id=code,kind=rules.DOCS[code],sha256=code)
        doc['extraction_snapshot']=rules.basic_reading(doc,dict(candidates=[],pages=[dict(page=1,text=text,method='text')]))
        docs.append(doc)
    item=SimpleNamespace(status='reviewing',documents=docs,data={'workflow':'emision_gmm'},
        history=[dict(intake=True,action='created'),dict(action='submit',at='2026-12-14T20:00:00Z'),dict(action='claim')])
    result=rules.report(item)
    assert result['remaining']==3 and [x['status'] for x in result['results']]==['warning','pending']
    proof=docs[-1]
    proof['extraction_reviews']=[dict(candidate_id=proof['extraction_snapshot']['candidates'][0]['id'],
                                    decision='corrected',value='14/09/2026')]
    assert [r['status'] for r in rules.report(item)['results']]==['pass','pending']
    for d in docs[:2]:
        d['extraction_reviews']=[dict(candidate_id=d['extraction_snapshot']['candidates'][0]['id'],decision='confirmed')]
    assert [r['status'] for r in rules.report(item)['results']]==['pass','pass']
    proof['extraction_snapshot']['candidates']=[]
    proof['extraction_snapshot']['pages'][0]['text']='Fecha de impresión: 10/12/2026'
    assert rules.report(item)['results'][0]['status']=='review'
