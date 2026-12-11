"""Explicit document intake with RFC identity and cancellation evidence. Never sends mail."""
import sys, json, re, hashlib, shutil
from pathlib import Path
from datetime import datetime, timezone, date
from types import SimpleNamespace
BACKEND=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BACKEND))
from dotenv import load_dotenv
load_dotenv(BACKEND/'.env',override=True)
from pypdf import PdfReader
from database import SessionLocal,Client,User,SuraPolicyClient,SuraDocumentRecord
from services.sura_emision import applied_loads,policies_from
from parsers.sura_emision import digest
from jobs.reconcile_sura_pdf_expedientes import cover_rfc
from services.sura_renewal_review import name_tokens
from services.client_folders import build_client_folder_drive_service,client_folder_creation_lock,client_folders_parent_id,list_folder_children,FOLDER_MIME_TYPE
from services.client_expediente import ensure_client_expediente
from services.renewal_expediente import ensure_folder,upload_files
from services.drive_folder_naming import process_folder_name,is_process_folder_for
from services.aarco_renewal_inbox import save


def inspect_document(path,row):
    reader=PdfReader(str(path));texts=[p.extract_text() or '' for p in reader.pages];text='\n'.join(texts)
    first=texts[0];key=row['poliza_sura'].split('-')
    if 'Este endoso debe adherirse' in first:
        if not re.search(r'(?<!\d)' + r'\s+'.join(re.escape(v) for v in key)+r'(?!\d)',first):raise ValueError('Clave del endoso no corroborada')
        if not any(name_tokens(line)==name_tokens(row['contratante_sura']) for line in first.splitlines()) and not re.search(r'SE CANCELA LA P[ÓO]LIZA',first,re.I):raise ValueError('Nombre del endoso no corroborado')
        if not all(date.fromisoformat(row[k]).strftime('%d/%m/%Y') in first for k in ['inicio_sura','fin_sura']):raise ValueError('Vigencia del endoso no corroborada')
        cancel=bool(re.search(r'SE CANCELA LA P[ÓO]LIZA',first,re.I))
        return ('Cancelada' if cancel else 'Endoso'),None
    if 'CARTA DE SOLICITUD DE DOCUMENTOS' in first:
        matches=re.findall(r'[A-ZÑ&]{3,4}\d{6}[A-Z0-9]{3}',first)
        matches=set(matches)-{'XAXX010101000','XEXX010101000','R&S811221KR6'}
        if len(matches)!=1:raise ValueError('RFC de solicitud ambiguo')
        rfc=next(iter(matches))
        if not any(name_tokens(line.replace(rfc,''))==name_tokens(row['contratante_sura']) for line in first.splitlines()):raise ValueError('Contratante de solicitud distinto')
        if not ' '.join(key) in first:raise ValueError('Póliza de solicitud distinta')
        return 'Documentación pendiente',rfc
    return 'Documentación de renovación recibida',cover_rfc(path.read_bytes(),row)


def same_document_text(first, second):
    a=PdfReader(str(first));b=PdfReader(str(second))
    if len(a.pages)!=len(b.pages):return False
    texts=[(x.extract_text() or '').split() for x in a.pages]
    return all(texts) and texts==[(x.extract_text() or '').split() for x in b.pages]


def resolve_client(db,name,rfc):
    matches=db.query(Client).filter(Client.rfc==rfc).all()
    if len(matches)>1:raise ValueError('RFC duplicado: requiere homologación')
    if matches:
        client=matches[0]
        if name_tokens(client.full_name)!=name_tokens(name) or client.status=='inactive':raise ValueError('RFC existente con nombre distinto o cliente archivado')
        return client
    matches=[c for c in db.query(Client).all() if name_tokens(c.full_name)==name_tokens(name)]
    if len(matches)>1:raise ValueError('Varios clientes con el mismo nombre: requiere homologación')
    if matches:
        client=matches[0]
        if client.rfc or client.status=='inactive':raise ValueError('Nombre existente con RFC distinto o archivado')
        client.rfc=rfc;client.identity_status='identified';return client
    owner=db.get(User,'usr_pamela') or db.get(User,'usr_admin')
    if not owner:raise ValueError('Responsable no disponible')
    client=Client(full_name=name,rfc=rfc,status='active',identity_status='identified',responsible_user_id=owner.id,metadata_json={'created_from':'sura_pdf','requires_human_review':False})
    db.add(client);db.flush();return client


def run(folder,apply):
    rows=json.loads((folder/'comparison.json').read_text());results=[];service=None;root_folders=None
    visible=Path.home()/'Desktop'/'SURA - Revision 26 noviembre 2026'
    with SessionLocal() as db:
        base=list(policies_from(applied_loads(db)).values())
        for row in rows:
            item={'name':row['contratante_sura'],'policy':row['poliza_sura'],'filename':row.get('archivo','')};results.append(item)
            try:
                path=folder/Path(row['archivo']).name
                pid=digest(tuple(row['poliza_sura'].split('-')))
                previous=db.get(SuraDocumentRecord,pid)
                sha=hashlib.sha256(path.read_bytes()).hexdigest()
                if previous:
                    if previous.evidence['sha256'] != sha and not same_document_text(previous.evidence['source_file'],path):raise ValueError('Ya existe otro documento para esta póliza; revisión requerida')
                    item['status']='Ya registrado; se conserva expediente y envío'
                    continue
                status,rfc=inspect_document(path,row);item.update(category=status,rfc=rfc)
                same=[p for p in base if any(name_tokens(n)==name_tokens(item['name']) for n in p['contractors'])]
                item['emi_reason']='Contratante no presente en EMI ACUM enero-marzo' if not same else 'Contratante presente; número o vigencia distintos'
                client=resolve_client(db,item['name'],rfc) if rfc else None
                item['status']='Validado'
                if not apply:db.rollback();continue
                office,branch,number=item['policy'].split('-');pid=digest((office,branch,number))
                content=path.read_bytes();sha=hashlib.sha256(content).hexdigest()
                existing=db.get(SuraDocumentRecord,pid)
                if existing and existing.evidence['sha256']!=sha:raise ValueError('Ya existe otro documento para esta póliza; revisión requerida')
                renewal_url=None
                if client:
                    with client_folder_creation_lock(rfc):
                        service=service or build_client_folder_drive_service()
                        if root_folders is None:root_folders=list_folder_children(service,client_folders_parent_id())
                        ensure_client_expediente(client,service,root_folders=root_folders);db.commit()
                        if status=='Documentación de renovación recibida':
                            target=ensure_folder(service,SimpleNamespace(client=client,policy_number=item['policy'],effective_end_date=date.fromisoformat(row['inicio_sura'])))
                        else:
                            descriptor='Documentación pendiente póliza '+item['policy']
                            matches=[f for f in list_folder_children(service,client.drive_folder_id) if f.get('mimeType')==FOLDER_MIME_TYPE and is_process_folder_for(f['name'],descriptor)]
                            if len(matches)>1:raise ValueError('Carpetas documentales duplicadas')
                            target=matches[0] if matches else service.files().create(body={'name':process_folder_name(descriptor),'mimeType':FOLDER_MIME_TYPE,'parents':[client.drive_folder_id]},fields='id,name',supportsAllDrives=True).execute()
                        renewal_url='https://drive.google.com/drive/folders/'+target['id']
                        if not all(r['ok'] for r in upload_files(service,target['id'],[(item['filename'],content,'application/pdf')])):raise ValueError('Carga de PDF incompleta')
                        link=db.get(SuraPolicyClient,pid)
                        if link and link.client_id and link.client_id!=client.id:raise ValueError('Vínculo previo con otro cliente')
                        if not link:link=SuraPolicyClient(policy_id=pid);db.add(link)
                        link.client_id=client.id;link.source_names=[item['name']];link.agent_codes=['007531'];link.issue=None
                        item.update(client_folder=client.drive_folder_url,document_folder=renewal_url)
                risk={'211':'Motor','420':'Home','430':'Ramo 430','501':'Casualty','605':'Personal Accidents','606':'Health'}.get(branch,'Otros')
                summary={'id':pid,'policy_key':' / '.join([office,branch,number]),'office':office,'branch':branch,'policy_number':number,'start_date':row['inicio_sura'],'end_date':row['fin_sura'],'valid_dates':True,'contractors':[item['name']],'risk_types':[risk],'agent_codes':['007531'],'statuses':[status],'line_count':1,'duplicate_lines':0,'warnings':[],'common':{'Origen':'PDF del portal SURA','RFC':rfc,'Tipo de documento':status},'varying':{},'risk_details':{},'references':{},'reported_periods':[{'start_date':row['inicio_sura'],'end_date':row['fin_sura']}],'source':{'filename':item['filename'],'sha256':sha,'loaded_at':datetime.now(timezone.utc).isoformat()},'document_folder_url':renewal_url}
                if not rfc:summary['warnings']=['Documento de '+status.lower()+'; no se confirmó RFC.']
                if status=='Cancelada':
                    first_text=PdfReader(str(path)).pages[0].extract_text() or ''
                    if not any(name_tokens(line)==name_tokens(item['name']) for line in first_text.splitlines()):
                        summary['warnings'].append('El nombre del portal difiere del documento; cancelación corroborada por clave completa y vigencia, sin vincular cliente.')
                if not existing:existing=SuraDocumentRecord(id=pid);db.add(existing)
                existing.summary=summary;existing.evidence={**item,'sha256':sha,'source_file':str(path.resolve())}
                db.commit()
                destination=visible/status;destination.mkdir(parents=True,exist_ok=True);destination.chmod(0o700);shutil.copy2(path,destination/path.name)
                item['status']='Registrado'
            except Exception as exc:
                db.rollback();item['status']='Pendiente: '+str(exc)
            save(folder/('document-registration.json' if apply else 'document-registration-preview.json'),results)
            print(item['name'],item['status'],flush=True)
        save(folder/('document-registration.json' if apply else 'document-registration-preview.json'),results)

if __name__=='__main__':
    run(Path(sys.argv[1]),'--apply' in sys.argv)
