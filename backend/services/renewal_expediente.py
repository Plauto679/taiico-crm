"""User initiated renewal folders and retry-safe file uploads."""
from typing import Annotated
import hashlib
import io
from datetime import date
from pathlib import PurePosixPath

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from googleapiclient.http import MediaIoBaseUpload
from database import SessionLocal, Policy, SuraRenewalFolder
from services.authorization import require_module_access
from services.client_folders import build_client_folder_drive_service, client_folder_creation_lock, list_folder_children, FOLDER_MIME_TYPE, normalize_rfc
from services.drive_folder_naming import process_folder_name, is_process_folder_for
from services.renovaciones import require_renewal_policy_access

router = APIRouter(prefix='/renovaciones/expediente', tags=['renovaciones'])
MAX_BYTES = 25 * 1024 * 1024
MISSING = 'El cliente no tiene expediente único. Genéralo primero desde el módulo de Clientes y vuelve a intentar.'


def resolve_policy(db, insurer, branch, number, deadline, profile, sura_policy_id=None, start_date=None, client_id=None):
    if sura_policy_id is not None:
        from services.sura_manual_renewals import policy_for
        if insurer != 'SURA' or not start_date or not client_id:
            raise HTTPException(422, 'Faltan datos de la renovación SURA.')
        policy = policy_for(db, sura_policy_id, profile, start_date.isoformat(), deadline.isoformat(), client_id)
        if policy.policy_number != number or not normalize_rfc(policy.client.rfc):
            raise HTTPException(409, 'Verifica la póliza y el RFC del cliente en SURA.')
        return policy

    insurer_id = {'METLIFE': 'metlife', 'AARCO_AXA': 'aarco', 'AARCO': 'aarco', 'SURA': 'sura', 'PROMOTORIA_SURA': 'sura', 'PROMOTORIA SURA': 'sura'}.get(insurer.upper(), insurer.lower())
    matches = db.query(Policy).filter(Policy.policy_number == number.strip(), Policy.insurer_id == insurer_id).all()
    matches = [p for p in matches if p.effective_end_date == deadline and (branch.upper() == 'ALL' or (p.product and p.product.branch.upper() == branch.upper()))]
    if len(matches) != 1:
        raise HTTPException(409, 'No se identificó una póliza única para esta aseguradora y vigencia. Actualiza la vista.')
    policy = matches[0]
    require_renewal_policy_access(profile, policy, branch)
    return policy


def descriptor(policy):
    year = policy.effective_end_date.year
    number = policy.policy_number.replace(' / ', '-') if getattr(policy, 'sura_emission', False) else policy.policy_number
    return f'Renovacion póliza {number} {year} - {year + 1}'


@router.get('')
def context(insurer: str, type: str, policy_number: str, end_date: date,
            profile=Depends(require_module_access('renovaciones', operation=True)),
            sura_policy_id: str | None = None, start_date: date | None = None, client_id: str | None = None):
    with SessionLocal() as db:
        policy = resolve_policy(db, insurer, type, policy_number, end_date, profile, sura_policy_id, start_date, client_id)
        ready = bool(policy.client and policy.client.drive_folder_id and policy.client.status != 'inactive')
        return {'ready': ready, 'message': '' if ready else MISSING,
                'folder_name': process_folder_name(descriptor(policy)), 'expediente_url': policy.document_link}


def ensure_folder(service, policy):
    client = policy.client
    if not client or not client.drive_folder_id or client.status == 'inactive':
        raise HTTPException(409, MISSING)
    parent = service.files().get(fileId=client.drive_folder_id, fields='id,name,mimeType,trashed', supportsAllDrives=True).execute()
    if parent.get('trashed') or parent.get('mimeType') != FOLDER_MIME_TYPE:
        raise HTTPException(409, 'El expediente único no está disponible. Revisa su liga en Clientes.')
    if not client.rfc or normalize_rfc(parent['name'].split(' - ', 1)[0]) != normalize_rfc(client.rfc):
        raise HTTPException(409, 'El expediente único no corresponde al RFC del cliente. Revísalo en Clientes.')
    matches = [f for f in list_folder_children(service, client.drive_folder_id)
               if f.get('mimeType') == FOLDER_MIME_TYPE and is_process_folder_for(f['name'], descriptor(policy))]
    if len(matches) > 1:
        raise HTTPException(409, 'Hay varios expedientes de esta renovación. Revisa las carpetas antes de continuar.')
    if getattr(policy, 'sura_emission', False) and policy.document_link:
        if not matches or policy.document_link != f"https://drive.google.com/drive/folders/{matches[0]['id']}":
            raise HTTPException(409, 'La renovación ya tiene otra carpeta. Actualiza la póliza.')
    return matches[0] if matches else service.files().create(body={
        'name': process_folder_name(descriptor(policy)), 'mimeType': FOLDER_MIME_TYPE,
        'parents': [client.drive_folder_id]}, fields='id,name', supportsAllDrives=True).execute()


def read_uploads(files):
    if len(files) > 20:
        raise HTTPException(422, 'El máximo es 20 archivos y 25 MB en total por carga.')
    result, total, names = [], 0, set()
    for file in files:
        name = PurePosixPath((file.filename or '').replace('\\', '/')).name
        if not name or name in {'.', '..'} or any(ord(c) < 32 for c in name) or name in names:
            raise HTTPException(422, 'Los archivos deben tener nombres válidos y distintos.')
        content = file.file.read(MAX_BYTES - total + 1)
        total += len(content)
        if total > MAX_BYTES:
            raise HTTPException(413, 'La carga supera 25 MB en total.')
        names.add(name)
        result.append((name, content, file.content_type or 'application/octet-stream'))
    return result


def upload_files(service, folder_id, items):
    # Compare content hashes before retries; never overwrite a different document.
    existing, token = [], None
    while True:
        page = service.files().list(q=f"'{folder_id}' in parents and trashed = false", fields='nextPageToken,files(id,name,md5Checksum)', pageToken=token, pageSize=1000, supportsAllDrives=True, includeItemsFromAllDrives=True).execute()
        existing.extend(page.get('files', []))
        token = page.get('nextPageToken')
        if not token:
            break
    results = []
    for name, content, mime in items:
        matches = [f for f in existing if f['name'] == name]
        if matches:
            identical = any(f.get('md5Checksum') == hashlib.md5(content).hexdigest() for f in matches)
            results.append({'name': name, 'ok': identical, 'message': 'Ya estaba cargado.' if identical else 'Ya existe otro archivo con ese nombre. Renombra el nuevo archivo.'})
            continue
        try:
            service.files().create(body={'name': name, 'parents': [folder_id]}, media_body=MediaIoBaseUpload(io.BytesIO(content), mimetype=mime, resumable=False), fields='id', supportsAllDrives=True).execute()
            results.append({'name': name, 'ok': True, 'message': 'Subido a Drive.'})
        except Exception:
            results.append({'name': name, 'ok': False, 'message': 'No se pudo confirmar la carga. Reintenta; se comprobará si el archivo ya existe.'})
    return results


@router.post('')
def create(insurer: str = Form(...), type: str = Form(...), policy_number: str = Form(...), end_date: date = Form(...),
           files: list[UploadFile] = File(default=[]), profile=Depends(require_module_access('renovaciones', operation=True)),
           sura_policy_id: Annotated[str | None, Form()] = None, start_date: Annotated[date | None, Form()] = None,
           client_id: Annotated[str | None, Form()] = None):
    with SessionLocal() as db:
        policy = resolve_policy(db, insurer, type, policy_number, end_date, profile, sura_policy_id, start_date, client_id)
        if not policy.client or not policy.client.drive_folder_id:
            raise HTTPException(409, MISSING)
        items = read_uploads(files)
        with client_folder_creation_lock(policy.client.rfc):
            try:
                service = build_client_folder_drive_service()
                folder = ensure_folder(service, policy)
                url = f"https://drive.google.com/drive/folders/{folder['id']}"
                if sura_policy_id:
                    db.merge(SuraRenewalFolder(policy_id=policy.id, start_date=start_date.isoformat(),
                                               end_date=end_date.isoformat(), client_id=policy.client_id, url=url))
                policy.document_link = url
                db.commit()  # Keep the usable link even if a later upload fails.
                results = upload_files(service, folder['id'], items) if items else []
                return {'expediente_url': policy.document_link, 'folder_name': folder['name'], 'files': results}
            except HTTPException:
                raise
            except Exception as exc:
                raise HTTPException(502, 'No se pudo completar la operación en Drive. Reintenta para reutilizar la carpeta existente.') from exc
