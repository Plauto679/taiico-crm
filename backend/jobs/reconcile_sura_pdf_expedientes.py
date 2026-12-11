"""Reconcile EMI ACUM with downloaded SURA covers. Explicit --apply; no mail."""
import argparse, hashlib, io, json, re, sys
from pathlib import Path
from datetime import date
from types import SimpleNamespace
BACKEND=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BACKEND))
from dotenv import load_dotenv
load_dotenv(BACKEND/'.env',override=True)
from pypdf import PdfReader
from database import SessionLocal, SuraPolicyClient, Client
from services.sura_emision import applied_loads,policies_from
from services.sura_renewal_review import name_tokens
from services.client_folders import valid_client_rfc,build_client_folder_drive_service,client_folder_creation_lock
from services.client_expediente import ensure_client_expediente
from services.renewal_expediente import ensure_folder,upload_files
from services.aarco_renewal_inbox import save


def candidates(policies,row):
    return [p for p in policies if p['end_date']==row['inicio_sura']
        and p['branch']==row['poliza_sura'].split('-')[1]
        and len(p['contractors'])==1 and name_tokens(p['contractors'][0])==name_tokens(row['contratante_sura'])]


def cover_rfc(content,row):
    office,branch,number=row['poliza_sura'].split('-')
    start=date.fromisoformat(row['inicio_sura']).strftime('%d/%m/%Y')
    end=date.fromisoformat(row['fin_sura']).strftime('%d/%m/%Y')
    matches=set()
    for page in PdfReader(io.BytesIO(content)).pages:
        text=page.extract_text(extraction_mode='layout') or ''
        if 'Datos del contratante' not in text or start not in text or end not in text:
            continue
        lines=text.splitlines()
        header_matches=False
        for index,line in enumerate(lines[:-1]):
            header=re.search(r'Oficina\s+Ramo\s+P[oó]liza',line,re.I)
            if header and re.match(r'\s*0*'+re.escape(office)+r'\s+0*'+re.escape(branch)+r'\s+0*'+re.escape(number)+r'(?!\d)',lines[index+1][header.start():]):
                header_matches=True
        if not header_matches:
            continue
        # Only the named contractor block on a corroborated cover, not insurer/receipt RFCs.
        before, after=text.split('Datos del contratante',1)
        block=before.split('\n')[-1]+'\n'+after.split('Bienes asegurados',1)[0]
        if not any(name_tokens(line)==name_tokens(row['contratante_sura']) for line in block.splitlines()):
            # Parallel columns can append coverage text: compare the left contractor column.
            if not any(name_tokens(re.split(r'\s{8,}',line.strip())[0])==name_tokens(row['contratante_sura']) for line in block.splitlines()):
                continue
        rfcs={v for v in re.findall(r'(?<![A-Z0-9])[A-ZÑ&]{3,4}\d{6}[A-Z0-9]{3}(?![A-Z0-9])',block)
              if valid_client_rfc(v) and v not in {'XAXX010101000','XEXX010101000','R&S811221KR6'}}
        if len(rfcs)==1:matches.update(rfcs)
    if len(matches)!=1:raise ValueError('No hay RFC único del contratante en una carátula corroborada')
    return next(iter(matches))


def run(folder,apply=False):
    rows=json.loads((folder/'comparison.json').read_text())
    result=[]
    with SessionLocal() as db:
        policies=list(policies_from(applied_loads(db)).values())
        pairs=[(r,candidates(policies,r)) for r in rows]
        service=None
        for row,ps in pairs:
            out={'pdf':row['archivo'],'new_policy':row['poliza_sura'],'name':row['contratante_sura']}
            result.append(out)
            if len(ps)!=1:
                out['status']='Sin correspondencia única por nombre, ramo y vigencia';continue
            p=ps[0];out['old_policy']=p['policy_key']
            try:
                if sum(any(x['id']==p['id'] for x in matches) for _,matches in pairs)!=1:
                    raise ValueError('Varios documentos candidatos para la misma póliza anterior')
                content=(folder/Path(row['archivo']).name).read_bytes();rfc=cover_rfc(content,row);out['rfc']=rfc
                link=db.get(SuraPolicyClient,p['id']);client=link.client if link else None
                if not client or link.issue or client.status=='inactive':raise ValueError('Cliente vinculado ausente, archivado o con conflicto')
                if client.rfc and client.rfc.upper()!=rfc:raise ValueError('RFC registrado distinto')
                others=db.query(Client).filter(Client.rfc==rfc,Client.id!=client.id).all()
                if others:raise ValueError('RFC ya registrado en otro cliente; requiere homologación')
                evidence={**out,'source':p['source'],'start':row['inicio_sura'],'end':row['fin_sura'],'sha256':hashlib.sha256(content).hexdigest()}
                out['status']='Correspondencia corroborada'
                if apply:
                    with client_folder_creation_lock(rfc):
                        service=service or build_client_folder_drive_service()
                        client.rfc=rfc;client.identity_status='identified'
                        unique=ensure_client_expediente(client,service)
                        db.commit()
                        context=SimpleNamespace(client=client,policy_number=row['poliza_sura'],effective_end_date=date.fromisoformat(row['inicio_sura']))
                        renewal=ensure_folder(service,context)
                        evidence['folder_url']=f"https://drive.google.com/drive/folders/{renewal['id']}"
                        metadata=dict(client.metadata_json or {})
                        history=dict(metadata.get('sura_pdf_renewals',{}));history[row['poliza_sura']+'|'+row['inicio_sura']]=evidence
                        client.metadata_json={**metadata,'sura_pdf_renewals':history,'requires_human_review':False}
                        db.commit()
                        uploaded=upload_files(service,renewal['id'],[(row['archivo'],content,'application/pdf')])
                        if not all(f['ok'] for f in uploaded):raise ValueError('Carga pendiente de reintento')
                        out.update(status='Expedientes creados o reutilizados; PDF cargado',client_folder=client.drive_folder_url,renewal_folder=evidence['folder_url'])
            except Exception as exc:
                db.rollback();out['status']='Pendiente: '+str(exc)
            save(folder/'expedientes-reconciliation.json',result)
        save(folder/'expedientes-reconciliation.json',result)
    print(json.dumps([r for r in result if 'old_policy' in r],ensure_ascii=False,indent=2))

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('folder',type=Path);parser.add_argument('--apply',action='store_true');args=parser.parse_args();run(args.folder,args.apply)
