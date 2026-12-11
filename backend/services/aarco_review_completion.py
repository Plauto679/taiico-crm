"""Complete individually reviewed AARCO documents without sending or closing renewals.

This is an operator workflow, not a permissive fallback for the inbox parser.
The reviewed plan pins database identities/status and every attachment hash.
"""
import hashlib
from datetime import datetime, timezone
from pathlib import Path

from database import Client, Policy, Renewal
from services.client_expediente import ensure_client_expediente
from services.client_folders import client_folder_creation_lock, FOLDER_MIME_TYPE
from services.renewal_expediente import upload_files


def children(service, parent):
    result, token = [], None
    while True:
        page = service.files().list(q=f"'{parent}' in parents and trashed=false",
            fields='nextPageToken,files(id,name,mimeType,md5Checksum,shortcutDetails)',
            pageSize=1000, pageToken=token, supportsAllDrives=True,
            includeItemsFromAllDrives=True).execute()
        result.extend(page.get('files', []))
        token = page.get('nextPageToken')
        if not token:
            return result


def verified_files(case, root):
    files = []
    for a in case['attachments']:
        path = (root / a['path']).resolve()
        if not path.is_relative_to(root.resolve()):
            raise ValueError('Adjunto fuera de la cola revisada')
        content = path.read_bytes()
        if hashlib.sha256(content).hexdigest() != a['sha256'] or not content.startswith(b'%PDF'):
            raise ValueError('El adjunto revisado cambió o no es PDF')
        if Path(a['name']).name != a['name'] or '\\' in a['name']:
            raise ValueError('Nombre de adjunto inválido')
        files.append((a['name'], content, 'application/pdf'))
    if not files:
        raise ValueError('Sin adjuntos revisados')
    return files


def complete(db, case, root, service):
    files = verified_files(case, root)
    client = db.get(Client, case['client_id'])
    if not client or client.status == 'inactive' or client.full_name != case['expected_client_name']:
        raise ValueError('El cliente cambió desde la revisión')
    if (client.rfc or '') not in ('', case['rfc']):
        raise ValueError('RFC del cliente incompatible con el documento revisado')
    others = db.query(Client).filter(Client.rfc == case['rfc'], Client.id != client.id).all()
    if others:
        raise ValueError('RFC registrado en otro cliente')
    policy = db.get(Policy, case['policy_id']) if case.get('policy_id') else None
    renewal = db.get(Renewal, case['renewal_id']) if case.get('renewal_id') else None
    if case.get('policy_id'):
        if not policy or policy.client_id not in (case['expected_policy_client_id'], client.id):
            raise ValueError('La póliza cambió de cliente desde la revisión')
        if policy.status == 'cancelled':
            raise ValueError('La póliza está cancelada')
        prior = (client.metadata_json or {}).get('aarco_reviewed_documents', {}).get(case['message_digest'], {})
        expected_links = (case.get('expected_document_link'), case.get('completed_folder_url'), prior.get('completed_folder_url'))
        if policy.document_link not in expected_links:
            raise ValueError('La liga de expediente cambió desde la revisión')
    if case.get('renewal_id'):
        if not renewal or renewal.insurer_response != case['expected_status']:
            raise ValueError('El estatus cambió desde la revisión')
        if renewal.original_policy_id != policy.id:
            raise ValueError('Renovación de otra póliza')

    with client_folder_creation_lock(case['rfc']):
        previous_rfc = client.rfc
        client.rfc = case['rfc']
        ensure_client_expediente(client, service)
        client.identity_status = 'identified'
        # Commit the recoverable folder link before uploading, so a failed upload
        # can be retried without creating a new unique expediente.
        db.commit()
        if case.get('existing_folder_id'):
            folder = service.files().get(fileId=case['existing_folder_id'],
                fields='id,name,parents,mimeType,trashed', supportsAllDrives=True).execute()
            if folder.get('trashed') or folder.get('mimeType') != FOLDER_MIME_TYPE:
                raise ValueError('Carpeta manual no disponible')
            if folder.get('parents', []) != case['expected_folder_parents']:
                raise ValueError('La carpeta manual cambió de ubicación')
            current = children(service, folder['id'])
            # The reviewed manual carátula must still be present, byte-for-byte.
            if case['existing_cover_md5'] not in {f.get('md5Checksum') for f in current}:
                raise ValueError('La carátula manual cambió desde la revisión')
        else:
            matches = [f for f in children(service, client.drive_folder_id)
                       if f['name'] == case['folder_name'] and f['mimeType'] == FOLDER_MIME_TYPE]
            if len(matches) > 1:
                raise ValueError('Carpetas de renovación duplicadas')
            folder = matches[0] if matches else service.files().create(body={
                'name': case['folder_name'], 'mimeType': FOLDER_MIME_TYPE,
                'parents': [client.drive_folder_id]}, fields='id,name', supportsAllDrives=True).execute()
            current = children(service, folder['id'])
        hashes = {f.get('md5Checksum') for f in current}
        pending = [f for f in files if hashlib.md5(f[1]).hexdigest() not in hashes]
        results = upload_files(service, folder['id'], pending)
        if not all(r['ok'] for r in results):
            raise ValueError('Carga incompleta o archivo con nombre repetido y contenido distinto')
        current = children(service, folder['id'])
        hashes = {f.get('md5Checksum') for f in current}
        if any(hashlib.md5(b).hexdigest() not in hashes for _, b, _ in files):
            raise ValueError('No se confirmó la totalidad de los archivos en Drive')
        if case.get('existing_folder_id') and client.drive_folder_id not in folder.get('parents', []):
            # Keep the original folder, links and permissions; expose it from the
            # unique expediente using a shortcut, without copying the documents.
            shortcuts = children(service, client.drive_folder_id)
            if not any(f.get('shortcutDetails', {}).get('targetId') == folder['id'] for f in shortcuts):
                service.files().create(body={'name': case['folder_name'],
                    'mimeType': 'application/vnd.google-apps.shortcut',
                    'parents': [client.drive_folder_id],
                    'shortcutDetails': {'targetId': folder['id']}},
                    fields='id', supportsAllDrives=True).execute()
        url = f"https://drive.google.com/drive/folders/{folder['id']}"
        evidence = {**case, 'completed_at': datetime.now(timezone.utc).isoformat(),
            'completed_folder_url': url, 'previous_rfc': previous_rfc,
            'documents_completed': True, 'uploaded_now': len(pending),
            'verified_documents': len(files), 'preserved_status': case.get('expected_status'),
            'client_folder_url': client.drive_folder_url}
        client.metadata_json = {**(client.metadata_json or {}), 'aarco_reviewed_documents': {
            **(client.metadata_json or {}).get('aarco_reviewed_documents', {}), case['message_digest']: evidence}}
        if policy:
            policy.client = client
            # Keep a manual URL exactly as it was (including its URL format).
            policy.document_link = case['expected_document_link'] if case.get('existing_folder_id') else url
        if renewal:
            renewal.client = client
            renewal.requested_modifications = {**(renewal.requested_modifications or {}),
                'aarco_document_review': evidence}
            # Deliberately preserve insurer_response and every delivery field.
        db.commit()
        return evidence
