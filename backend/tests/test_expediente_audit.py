import io
from datetime import datetime
from zipfile import ZipFile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from reportlab.pdfgen.canvas import Canvas
from services import expediente_audit as a, expediente_api as api, expediente_reader as reader
from services.auth import AccessProfile
from services.authorization import current_access_profile


def case(number=1,owner='admin',scope='TAIICO'):
    return dict(source_row=number,folder_id='folder-'+str(number),summary={
        'Contratante':'ANA PEREZ','Tipo de Trámite':'Emisión','Solicitud de':'EMISION PERSONA FISICA',
        'Responsable':owner,'Promotoria':scope,'Póliza':'1234567','Estatus actual':'Concluido'})


def evidence():
    return [[dict(kind=k,method='PDF',number='1234567' if k=='poliza' else '')] for k in a.BASE+['poliza']]


def test_distinguishes_empty_from_failures_and_missing():
    r=case()
    assert a.assess(r,[])['state']=='empty'
    for obs in [None,'error',[[{'error':True}]],[[{'skip':True}]]]:
        assert a.assess(r,obs)['state']=='unknown'
    assert a.assess(r,evidence())['state']=='complete'
    assert a.assess(r,evidence()[1:])['missing']==['Solicitud']
    r['summary']['Solicitud de']='EMISIÓN PERSONA MORAL'
    assert set(a.assess(r,evidence())['missing'])=={'Cédula fiscal','Artículo 492'}
    r['summary']['Tipo de Trámite']='Servicios'
    assert not a.eligible(r)


def test_policy_and_customer_conflicts():
    r=case()
    r['summary']['Póliza']='9999999'
    result=a.assess(r,evidence())
    assert result['state']=='review' and 'distinto' in result['issues'][0]
    obs=evidence()
    obs[0][0]['warning']='Verificar titular'
    assert a.assess(case(),obs)['state']=='review'
    r['summary']['Póliza']='M0079941'
    obs=evidence()
    obs[-1][0]['number']='0079941'
    assert a.assess(r,obs)['state']=='complete'


def test_zip_content_and_unrelated_filename():
    pdf=io.BytesIO()
    canvas=Canvas(pdf)
    canvas.drawString(10,650,'Poliza de seguro 1234567 Nombre del contratante CLIENTE DIFERENTE Prueba de contenido')
    canvas.save()
    stream=io.BytesIO()
    with ZipFile(stream,'w') as z:
        z.writestr('Caratula/0001234567_ABC.pdf',pdf.getvalue())
    item=reader.inspect_file(stream.getvalue(),'paquete.zip',case())[0]
    assert item['kind']=='poliza' and item['number']=='1234567' and item['warning']
    assert reader.inspect_file(pdf.getvalue(),'INE.pdf',case())[0]['kind']=='poliza'


def test_scan(monkeypatch):
    monkeypatch.setattr(reader.mesa_preview,'render_page',lambda *_: b'image')
    monkeypatch.setattr(reader.mesa_ocr,'read_pages',lambda _:[{'text':'Instituto Nacional Electoral Credencial para votar'}])
    item=reader.inspect_file(b'image','scan.png',case())[0]
    assert item['kind']=='id' and item['method']=='OCR'


def test_mesa_conditional(monkeypatch):
    r=case()
    r['mesa_case_id']='test'
    monkeypatch.setattr(a.pending,'_mesa_document_context',lambda _:dict(requirements=['Reconocimiento de antigüedad']))
    assert set(a.assess(r,evidence())['missing'])=={'Antigüedad o carátula anterior','Carta de continuidad'}


def test_week_and_scope(tmp_path,monkeypatch):
    monkeypatch.setattr(a,'ROOT',tmp_path)
    now=datetime(2026,12,14,8,tzinfo=a.ZONE)
    assert a.week_key(now.replace(hour=7))=='2026-12-07'
    rows=[case(),case(2,'other','OTRA'),case(3,'admin')]
    observed={a.identity(r):[] for r in rows}
    observed[a.identity(rows[-1])]=evidence()
    a.publish(rows,observed,now,now)
    a.publish(rows,{a.identity(r):evidence() for r in rows},now,now)
    snap=a.load(tmp_path/'weekly/2026-12-14.json')
    assert len(api.view(rows,snap,historical=True))==2
    assert len(api.view(rows[:1],snap,historical=True))==1
    assert len(api.view(rows,a.load(tmp_path/'latest.json'),historical=True))==0
    monkeypatch.setattr(a.pending,'list_access_profiles',lambda:[])
    monkeypatch.setattr(a.pending,'load_pending_source',lambda _:dict(rows=rows))
    app=FastAPI()
    app.include_router(api.router)
    def access():
        return AccessProfile('u','admin',('TAIICO',),'',(),{'pendientes':'lectura'})
    app.dependency_overrides[current_access_profile]=access
    with TestClient(app) as client:
        path='/expedientes-auditoria'
        report=client.get(path+'?week=2026-12-14')
        assert report.status_code==200 and len(report.json()['records'])==1
        assert 'other' not in report.text
        assert client.post(path+'/revisar').status_code==403
        assert client.get(path+'?week=../latest').status_code==404
        app.dependency_overrides[current_access_profile]=lambda:AccessProfile('u','admin',(),' ',(),{})
        assert client.get(path).status_code==403


def test_weekly_once_and_manual_refresh(tmp_path,monkeypatch):
    monkeypatch.setattr(a,'ROOT',tmp_path)
    rows=[case()]
    calls=[]
    monkeypatch.setattr(a,'rows_for_run',lambda:rows)
    def collect(items):
        calls.append(1)
        return {a.identity(items[0]):[]}
    monkeypatch.setattr(a,'collect',collect)
    a.run()
    a.run()
    assert len(calls)==1
    a.request_review()
    a.run()
    assert len(calls)==2
    assert not (tmp_path/'requested.json').exists()

def test_aliases_are_merged_only_for_unique_visible_admin():
    rows = [dict(owner=x,client='c') for x in ['ana','ana.p@example.com','jp','luz']]
    admins = ['ana.p@example.com','luz.t@example.com']
    assert [r['owner'] for r in api.group_owners(rows,admins)]==['ana.p@example.com','ana.p@example.com','jp','luz']
