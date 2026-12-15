"""Document-first intake. Stage privately until the reviewer validates the identity."""
import hashlib
import io
import os
from pathlib import Path
import re
from uuid import UUID

from fastapi import HTTPException
from googleapiclient.http import MediaIoBaseUpload


def path(case_id, document_id):
    root = Path(os.getenv('MESA_INTAKE_DIR', Path(__file__).resolve().parents[2] / '.runtime/mesa-intake'))
    return root / str(UUID(case_id)) / str(UUID(document_id))


def store(case_id, document_id, content):
    target = path(case_id, document_id)
    target.parent.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    target.parent.mkdir(mode=0o700, exist_ok=True)
    with os.fdopen(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as f:
        f.write(content)
        f.flush()
        os.fsync(f.fileno())
    return target


def read(case_id, doc):
    try:
        content = path(case_id, doc['id']).read_bytes()
    except OSError:
        raise HTTPException(409, 'No se encontró el archivo en resguardo. Revisa la carga.') from None
    if hashlib.sha256(content).hexdigest() != doc['sha256']:
        raise HTTPException(409, 'El archivo en resguardo cambió. Requiere revisión.')
    return content


def transfer(item, service, folder):
    """Only invoked after validation. Recover interrupted uploads by document UUID."""
    docs = []
    remove = []
    for doc in item.documents:
        if doc.get('drive_id'):
            docs.append(doc)
            continue
        content = read(item.id, doc)
        key = str(UUID(doc['id']))
        query = f"'{folder}' in parents and trashed=false and appProperties has {{ key='mesa_doc' and value='{key}' }}"
        found = service.files().list(q=query, fields='files(id,md5Checksum)', supportsAllDrives=True,
                                     includeItemsFromAllDrives=True).execute().get('files', [])
        if len(found) > 1:
            raise HTTPException(409, 'Más de un archivo coincide con la carga. Revisa la carpeta.')
        saved = found[0] if found else service.files().create(
            body={'name': key + '-' + doc['name'], 'parents': [folder], 'appProperties': {'mesa_doc': key}},
            media_body=MediaIoBaseUpload(io.BytesIO(content), mimetype=doc['mime'], resumable=False),
            fields='id,md5Checksum', supportsAllDrives=True).execute()
        if saved.get('md5Checksum') != hashlib.md5(content, usedforsecurity=False).hexdigest():
            raise HTTPException(409, 'No fue posible comprobar la copia en Drive.')
        docs.append({**doc, 'drive_id': saved['id']})
        remove.append(path(item.id, key))
    item.documents = docs
    return remove


def proposals(doc, reading):
    """Only take the contractor block, never later insureds or ID-card owners."""
    result = {}
    def add(field, value, page):
        result[field] = dict(value=value, page=page, document_id=doc['id'], sha256=doc['sha256'])

    pages = reading['pages']
    if not pages:
        return result
    first = pages[0]['text']
    if doc['kind'] == 'Solicitud Única Digital' and re.search(r'datos del contratante', first, re.I):
        def unique(key, limit):
            values = {c['value'].strip() for c in reading['candidates'] if c['field'] == key and c['page'] <= limit}
            return values.pop() if len(values) == 1 else ''
        names = [unique(k, 1) for k in ('given_names', 'paternal_surname', 'maternal_surname')]
        if all(names[:2]) and all(re.fullmatch(r"[a-zA-ZÁÉÍÓÚÑÜáéíóúñü .'-]*", v) for v in names):
            add('client_name', ' '.join(names).strip()[:200], 1)
        rfc = unique('rfc', 2)
        if re.fullmatch(r'[A-ZÑ&]{4}\d{6}[A-Z0-9]{3}', rfc) and rfc not in {'XAXX010101000','XEXX010101000'}:
            add('rfc', rfc, next(c['page'] for c in reading['candidates'] if c['field']=='rfc' and c['value']==rfc))
    for page in pages[:2]:
        match = re.search(r'\bm[eé]dica\s*life\s+(familiar|primordial|internacional)\b', page['text'], re.I)
        if match:
            add('product', 'MédicaLife ' + match[1].title(), page['page'])
            break
        product = re.search(r'(?im)^producto\s*:[ \t]*([^\n]{3,100})$', page['text'])
        if product:
            add('product', product[1].strip(), page['page'])
            break
    return result
