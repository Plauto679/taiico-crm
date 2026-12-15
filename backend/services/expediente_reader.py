"""Local first-page document classifier. Never persist OCR text or document bytes."""
import hashlib
import io
import re
import unicodedata
from zipfile import ZipFile

from pypdf import PdfReader
from services import mesa_ocr, mesa_preview

VERSION = 'emision-1'
LIMIT = 8 * 1024 * 1024


def norm(value):
    return ' '.join(''.join(c for c in unicodedata.normalize('NFKD', str(value or '').lower())
                            if not unicodedata.combining(c)).split())


def digits(value):
    return re.sub(r'\D', '', value).lstrip('0')


def read(content):
    if content.startswith(b'%PDF'):
        pages = PdfReader(io.BytesIO(content)).pages
        text = pages[0].extract_text() or ''
        if len(text.strip()) >= 70:
            return norm(text[:16000]), 'PDF'
    image = mesa_preview.render_page(content, 1)
    if len(image) > 4 * 1024 * 1024:
        from PIL import Image
        buf = io.BytesIO()
        with Image.open(io.BytesIO(image)) as pic:
            pic.convert('RGB').save(buf, 'JPEG', quality=90)
        image = buf.getvalue()
    return norm(mesa_ocr.read_pages(image)[0]['text']), 'OCR'


def classify(text):
    # Match discriminative title/issuer features, not references in a checklist.
    start = text[:750]
    if re.search(r'solicitud unica digital|solicitud de seguro (?:metalife|de vida|de gastos medicos)', start):
        return 'sud'
    if re.search(r'carta (?:de )?autorizacion de firma digital|firma del contratante|firma y datos del solicitante|firma del solicitante',text) and 'metlife' in text.replace(' ', ''):
        return 'carta'
    if re.search(r'instituto nacional electoral|credencial para votar|idmex\d|pasaporte.{0,45}passport|passport.{0,45}pasaporte|estados unidos mexicanos.{0,50}pasaporte',text):
        return 'id'
    if re.search(r'cedula de identi.{0,4}cacion fiscal|constancia de situacion fiscal|registro federal de contribuyentes',start):
        return 'fiscal'
    if re.search(r'\bcfe\b|comision federal de electricidad|telefonos de mexico|servicio de agua|recibo de luz',start):
        return 'dom'
    if re.search(r'cotizador|cotizacion|ilustracion de (?:seguro|beneficios)|propuesta de seguro',text[:1900]):
        return 'cot'
    if re.search(r'poliza de seguro|nombre del contratante.{0,80}poliza|caratula de (?:la )?poliza',text[:2500]):
        return 'poliza'
    if re.search(r'articulo 492|art\. 492',start):
        return '492'
    if re.search(r'no periodo al descubierto|no periodos al descubierto',start):
        return 'continuidad'
    if 'reconocimiento de antiguedad' in start:
        return 'antiguedad'
    return ''


def hint(name):
    name = re.sub(r'[^a-z0-9]+',' ',norm(name))
    for code, pattern in [
        ('carta', r'carta (?:firma )?(?:sud|solicitud unica)|autorizacion de firma digital'),
        ('sud',r'\bsud\d*\b|solicitud unica digital'), ('id',r'\bident(?:ificacion)?\b|pasaporte'),
        ('dom',r'\bcom(?:probante)? de dom(?:icilio)?\b'), ('cot',r'\bcot(?:izacion)?\b'),
        ('fiscal',r'\bcsf\b|cedula fiscal'), ('492',r'\b492\b'), ('poliza',r'\b(?:poliza|caratula)\b'),
        ('continuidad',r'no periodo'), ('antiguedad',r'reconocimiento de antiguedad')]:
        if re.search(pattern, name):
            return code
    return ''


def observe(content, name, row, declared=''):
    text, method = read(content)
    if len(text) < 25:
        raise ValueError('Lectura insuficiente')
    label = classify(text)
    suggested = hint(declared or name)
    if label == 'sud' and suggested == 'carta' and 'firma' in text:
        label = 'carta'
    if not label and suggested == 'cot' and 'metlife' in text.replace(' ', '') and 'prima' in text:
        label = 'cot'
    elif not label and suggested == 'carta' and 'firma' in text and 'solicitud' in text:
        label = 'carta'
    elif not label and suggested == 'id' and 'pasaporte' in text and 'mex' in text:
        label = 'id'
    warning = ''
    number = ''
    if label in ('sud', 'poliza'):
        tokens = {w for w in re.findall('[a-z]{3,}', norm(row['summary'].get('Contratante'))) if w not in {'del','las','los'}}
        if tokens and len(tokens.intersection(text.split())) < min(2,len(tokens)):
            warning = 'Verificar titular de ' + ('solicitud' if label == 'sud' else 'póliza')
    if label == 'poliza':
        matches = re.findall(r'(?<!\d)0*(\d{7})(?!\d)', text[:3000])
        file_numbers = re.findall(r'(?<!\d)0*(\d{7})(?!\d)',name)
        number = next((n for n in file_numbers if n in matches), '')
        if not number and len(set(matches)) == 1:
            number = matches[0]
    return dict(kind=label, hint=suggested, method=method, warning=warning, number=number)


def inspect_file(content, name, row, declared=''):
    if len(content) > LIMIT:
        raise ValueError('Tamaño')
    if content.startswith(b'PK'):
        with ZipFile(io.BytesIO(content)) as z:
            if len(z.infolist()) > 200:
                raise ValueError('ZIP')
            items = [i for i in z.infolist() if i.filename.lower().endswith('.pdf')
                     and hint(i.filename) == 'poliza']
            if not items or len(items) > 4 or sum(i.file_size for i in items)>LIMIT:
                raise ValueError('Carátula no localizada')
            return [dict(observe(z.read(i), i.filename, row), method='ZIP · PDF') for i in items]
    return [observe(content, name, row, declared)]


def fingerprint(row, f, declared):
    return hashlib.sha256(repr((VERSION, row['summary'].get('Contratante'), f['id'], f['name'],
                                f['modifiedTime'], f.get('md5Checksum'), declared)).encode()).hexdigest()
