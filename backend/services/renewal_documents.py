"""Customer-safe renewal attachments, including nested insurer ZIP bundles."""
import io
import logging
import mimetypes
import re
import unicodedata
import zipfile
from pathlib import Path, PurePosixPath

log = logging.getLogger(__name__)

class UnsafeRenewalDocuments(ValueError):
    pass

METLIFE_PAYMENT_GUIDE = Path(__file__).resolve().parents[1] / "assets" / "renewals" / "Guia_Taiico_Pago_MetLife.pdf"


def metlife_gmm_email_attachments(attachments):
    """Prepare customer documents plus the approved payment guide for GMM mail."""
    # Validate the policy documents first: the guide must not mask an unsafe
    # archive or a bundle containing only agent commission documents.
    # Count ZIP members separately from the MIME attachments delivered by mail.
    archived = set()
    documents = customer_renewal_attachments(attachments, max_count=1100, archived_names=archived)
    try:
        content = METLIFE_PAYMENT_GUIDE.read_bytes()
    except OSError as exc:
        raise UnsafeRenewalDocuments("No se pudo cargar el manual de pago MetLife; no se enviará el correo.") from exc
    if not content.startswith(b"%PDF-"):
        raise UnsafeRenewalDocuments("El manual de pago MetLife no es un PDF válido; no se enviará el correo.")
    documents = [item for item in documents
                 if item['name'].casefold() != METLIFE_PAYMENT_GUIDE.name.casefold()
                 and item['content'] != content]
    if len(documents) + 1 > 100 and archived:
        packed = [item for item in documents if item['name'] in archived]
        loose = [item for item in documents if item['name'] not in archived]
        if packed:
            # Never forward the source ZIP. Rebuild only from validated customer files.
            if any(Path(item['name']).suffix.lower() not in {'.pdf', '.xml'} for item in packed):
                raise UnsafeRenewalDocuments('El ZIP contiene archivos distintos de PDF y XML. Revisa el expediente antes de enviar.')
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, 'w', compression=zipfile.ZIP_DEFLATED) as bundle:
                for item in packed:
                    bundle.writestr(item['name'], item['content'])
            name = 'Documentos_de_renovacion.zip'
            if any(item['name'].casefold() == name.casefold() for item in loose):
                raise UnsafeRenewalDocuments('Hay documentos con nombres duplicados; requiere revisión.')
            documents = loose + [{'name': name, 'content': buffer.getvalue(), 'mime_type': 'application/zip'}]
    documents.append({
        "name": METLIFE_PAYMENT_GUIDE.name,
        "content": content,
        "mime_type": "application/pdf",
    })
    _check_limits(len(documents), sum(len(item['content']) for item in documents))
    return documents


def _check_limits(count, size, max_count=100, max_bytes=25*1024*1024):
    if count > max_count:
        raise UnsafeRenewalDocuments(f'El correo contiene {count} adjuntos. El máximo es {max_count}. Revisa el expediente.')
    if size > max_bytes:
        raise UnsafeRenewalDocuments(f'Los adjuntos suman {size/1048576:.2f} MiB. El máximo es {max_bytes/1048576:g} MiB.')


def is_agent_document(name):
    stem=Path(name.replace('\\','/')).stem.upper()
    stem=''.join(c for c in unicodedata.normalize('NFD',stem) if not unicodedata.combining(c))
    return bool(re.search(r'(?:^A(?:$|[_\-\s]|\d)|[_\-\s]A$|(?:^|[_\-\s])AGENTE(?:S)?(?:$|[_\-\s])|COMISION)',stem))

def customer_renewal_attachments(attachments, *, max_bytes=25*1024*1024, max_count=100, archived_names=None):
    result=[];seen=set();expanded=0;members=0
    def visit(item,depth=0):
        nonlocal expanded,members
        name=str(item.get('name') or '').replace('\\','/')
        path=PurePosixPath(name)
        if path.is_absolute() or '..' in path.parts or not path.name or '\x00' in name:
            raise UnsafeRenewalDocuments('El paquete contiene una ruta insegura; requiere revisión.')
        if path.name.startswith('.') or '__MACOSX' in path.parts:return
        if is_agent_document(path.name):
            log.info('Excluded agent renewal document: %s',path.name)
            return
        content=item.get('content',b'')
        archive=zipfile.is_zipfile(io.BytesIO(content))
        if path.suffix.lower()=='.zip' and not archive:
            raise UnsafeRenewalDocuments('El ZIP de renovación no se puede validar; no se enviará.')
        if archive:
            if depth>=4:raise UnsafeRenewalDocuments('Demasiados ZIP anidados; requiere revisión.')
            with zipfile.ZipFile(io.BytesIO(content)) as bundle:
                for member in bundle.infolist():
                    if member.is_dir():continue
                    members+=1
                    if members>1000 or member.file_size>max_bytes or expanded+member.file_size>max_bytes:
                        raise UnsafeRenewalDocuments('El ZIP excede el límite seguro de documentos.')
                    if member.flag_bits & 1:raise UnsafeRenewalDocuments('ZIP protegido; requiere revisión antes de enviar.')
                    expanded+=member.file_size
                    visit({'name':member.filename,'content':bundle.read(member)},depth+1)
            return
        leaf=path.name
        if leaf.casefold() in seen:raise UnsafeRenewalDocuments('Hay documentos con nombres duplicados; requiere revisión.')
        seen.add(leaf.casefold())
        if depth and archived_names is not None:
            archived_names.add(leaf)
        result.append({**item,'name':leaf,'content':content,'mime_type':item.get('mime_type') or mimetypes.guess_type(leaf)[0] or 'application/octet-stream'})
        _check_limits(len(result), sum(len(x['content']) for x in result), max_count, max_bytes)
    for item in attachments:visit(item)
    if attachments and not result:raise UnsafeRenewalDocuments('Solo hay documentos del agente; falta la documentación del cliente.')
    return result

def extract_customer_documents(archive, destination):
    archive=Path(archive);destination=Path(destination)
    items=customer_renewal_attachments([{'name':archive.name,'content':archive.read_bytes()}])
    for item in items:(destination/item['name']).write_bytes(item['content'])
