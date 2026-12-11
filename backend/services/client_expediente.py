"""Find or create the client's single RFC folder; never guess among duplicates."""
from datetime import datetime

from fastapi import HTTPException
from services.client_folders import (
    FOLDER_MIME_TYPE, client_folders_parent_id, list_folder_children,
    normalize_client_name, normalize_rfc, valid_client_rfc,
)


def ensure_client_expediente(client, service, *, root_folders=None):
    rfc = normalize_rfc(client.rfc)
    if not valid_client_rfc(rfc) or rfc in {'XAXX010101000', 'XEXX010101000'}:
        raise HTTPException(422, 'Captura el RFC válido del cliente antes de generar su expediente único.')
    if client.drive_folder_id:
        # An inaccessible linked folder is not permission to create a second one.
        folder = service.files().get(fileId=client.drive_folder_id,
            fields='id,name,mimeType,trashed', supportsAllDrives=True).execute()
        if folder.get('trashed') or folder.get('mimeType') != FOLDER_MIME_TYPE:
            raise HTTPException(409, 'El expediente vinculado no es una carpeta disponible. Revisa su liga.')
        if normalize_rfc(folder.get('name', '').split(' - ', 1)[0]) != rfc:
            raise HTTPException(409, 'El expediente vinculado no corresponde al RFC del cliente.')
    else:
        parent = client_folders_parent_id()
        matches = [item for item in (root_folders if root_folders is not None else list_folder_children(service, parent))
                   if item.get('mimeType') == FOLDER_MIME_TYPE
                   and normalize_rfc(item.get('name', '').split(' - ', 1)[0]) == rfc]
        if len(matches) > 1:
            raise HTTPException(409, 'Hay varias carpetas con este RFC. Revisa los expedientes antes de vincular uno.')
        if matches:
            folder = matches[0]
        else:
            name = normalize_client_name(client.full_name, rfc)
            if not name:
                raise HTTPException(422, 'Captura el nombre del cliente.')
            # No automatic POST retries: a timeout can still have created the folder.
            folder = service.files().create(body={'name': f'{rfc} - {name}',
                'parents': [parent], 'mimeType': FOLDER_MIME_TYPE},
                fields='id,name,mimeType', supportsAllDrives=True).execute()
            if root_folders is not None:
                root_folders.append(folder)
    client.drive_folder_id = folder['id']
    client.drive_folder_url = f"https://drive.google.com/drive/folders/{folder['id']}"
    client.drive_folder_name = folder['name']
    client.drive_verified_at = datetime.utcnow()
    return folder
