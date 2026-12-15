"""Bounded extraction and hash-pinned, partial official form preparation."""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import httpx
from fastapi import HTTPException
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.colors import black, white
from reportlab.pdfbase.pdfmetrics import stringWidth
from services import mesa_ocr, mesa_claims, mesa_extraction

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / 'assets/metlife_forms/medicalife-familiar-ig-1-002-v27.pdf'
TEMPLATE_SHA = 'efc99565e1b842a1c7d77890e30c9a0d590b53107d476a087920d03d239e4eab'
SOURCE_URL = 'https://www.metlife.com.mx/content/dam/metlifecom/mx/pdfs/recas/Seguros-Individuales/Seguros-de-Gastos-Medicos-y-Accidentes-MedicaLife-Familiar/ig-1-002-ver25-validacion.pdf'
CATALOG_URL = 'https://www.metlife.com.mx/bin/MLApp/globalMarketingPlatform/fetchFormsLibrary'
CATALOG_PARAMS = {'products': 'Seguros-de-Gastos-Medicos-y-Accidentes-MedicaLife-Familiar',
                  'formsPath': '/content/dam/metlifecom/mx/pdfs/recas/Seguros-Individuales'}
FORM_FIELDS = {'paternal_surname': 'Apellido paterno', 'maternal_surname': 'Apellido materno',
               'given_names': 'Nombre(s)', 'curp': 'CURP', 'email': 'Correo electrónico', 'phone': 'Teléfono'}
MAX_READ = 4 * 1024 * 1024


def status_path():
    return Path(os.getenv('MESA_FORMS_STATE_PATH', str(ROOT.parent / '.runtime/mesa-form-status.json')))


def form_status():
    try:
        state = json.loads(status_path().read_text())
    except (OSError, ValueError):
        state = {'status': 'not_checked', 'notice': 'Todavía no se ha comprobado la fuente oficial.'}
    checked = state.get('checked_at', '')
    try:
        stale = (datetime.now(timezone.utc) - datetime.fromisoformat(checked)).total_seconds() > 7 * 86400
    except ValueError:
        stale = True
    return {**state, 'stale': stale, 'version': 'IG-1-002 VER. 27', 'sha256': TEMPLATE_SHA,
            'source_url': SOURCE_URL, 'fields': FORM_FIELDS,
            'can_generate': state.get('status') == 'verified' and not stale}


def _bounded_get(client, url, **kwargs):
    if urlparse(url).scheme != 'https' or urlparse(url).hostname != 'www.metlife.com.mx':
        raise ValueError('untrusted official URL')
    with client.stream('GET', url, **kwargs) as response:
        response.raise_for_status()
        content = bytearray()
        for chunk in response.iter_bytes(65536):
            content.extend(chunk)
            if len(content) > MAX_READ:
                raise ValueError('official resource too large')
        return bytes(content)


def check_official_form():
    """Daily read-only fetch. Changed templates are NEVER activated automatically."""
    state = {'checked_at': datetime.now(timezone.utc).isoformat()}
    try:
        with httpx.Client(timeout=30, follow_redirects=False) as client:
            catalog = json.loads(_bounded_get(client, CATALOG_URL, params=CATALOG_PARAMS))
            docs = catalog.get('response', {}).get('docs', [])
            candidates = [d for d in docs if 'solicitud de seguro de gastos' in d.get('file_title', '').casefold()]
            expected_path = urlparse(SOURCE_URL).path
            if len(candidates) != 1 or candidates[0].get('file_url') != expected_path:
                state.update(status='changed', notice='Cambió la solicitud publicada en el catálogo oficial. Revisa el formato y su mapeo antes de generar.')
            else:
                content = _bounded_get(client, SOURCE_URL)
                digest = hashlib.sha256(content).hexdigest()
                state['observed_sha256'] = digest
                state.update(status='verified' if digest == TEMPLATE_SHA else 'changed',
                             notice='Fuente oficial verificada.' if digest == TEMPLATE_SHA else 'El PDF oficial cambió. Se bloqueó el llenado hasta verificar el nuevo formato.')
    except Exception:
        state.update(status='unavailable', notice='No se pudo verificar la fuente oficial. No se activaron versiones nuevas.')
    path = status_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(state, ensure_ascii=False))
    temporary.replace(path)
    return state


def form_progress(data):
    if mesa_claims.is_claim(data):
        return mesa_claims.progress(data)
    catalog = json.loads((ROOT / 'assets/metlife_forms/catalog.json').read_text())
    product = data.get('product', '').strip().casefold()
    entry = next((form for form in catalog['forms'] if form['enabled'] and product in form['product_aliases']), None)
    if not entry or entry['sha256'] != TEMPLATE_SHA:
        return {'supported': False, 'pending_fields': [], 'filled_count': 0, 'mapped_count': 0,
                'next_question': 'Confirma el producto de la cotización. El llenado disponible por ahora corresponde a MédicaLife Familiar.',
                'next_field': 'product', 'manual_sections': [], 'ready_for_partial_draft': False}
    pending = [field for field in entry['mapped_fields'] if not str(data.get(field['key'], '')).strip()
               and not (field['key'] == 'maternal_surname' and data.get('maternal_surname_not_applicable'))]
    prioritized = sorted(pending, key=lambda field: not field['required_for_draft'])
    return {'supported': True, 'form_id': entry['id'], 'version': entry['version'],
            'pending_fields': pending, 'filled_count': len(entry['mapped_fields']) - len(pending),
            'mapped_count': len(entry['mapped_fields']), 'manual_sections': entry['manual_sections'],
            'next_question': prioritized[0]['question'] if prioritized else 'Los campos mapeados están capturados. Revisa el borrador y completa las demás secciones antes de enviarlo a mesa.',
            'next_field': prioritized[0]['key'] if prioritized else None,
            'ready_for_partial_draft': not any(field['required_for_draft'] for field in pending)}


def _has_images(page):
    def walk(resources, depth=0):
        if not resources or depth > 4:
            return False
        resources = resources.get_object()
        objects = resources.get('/XObject', {})
        for reference in objects.get_object().values() if hasattr(objects, 'get_object') else objects.values():
            obj = reference.get_object()
            if obj.get('/Subtype') == '/Image':
                return True
            if obj.get('/Subtype') == '/Form' and walk(obj.get('/Resources'), depth+1):
                return True
        return False
    return walk(page.get('/Resources'))


def _read_in_batches(content, reader):
    """Bounded sequential OCR chunks; remap evidence to original page numbers."""
    def read(indices):
        writer = PdfWriter()
        for index in indices:
            writer.add_page(reader.pages[index])
        stream = io.BytesIO()
        writer.write(stream)
        if len(stream.getvalue()) > MAX_READ and len(indices) > 1:
            middle = len(indices) // 2
            return read(indices[:middle]) + read(indices[middle:])
        try:
            recognized = mesa_ocr.read_pages(stream.getvalue())
            if len(recognized) != len(indices):
                raise HTTPException(422, 'OCR no cubrió todas las páginas del bloque.')
            return [{**p, 'page': indices[i] + 1} for i, p in enumerate(recognized)]
        except HTTPException as exc:
            return [{'page': i + 1, 'text': '', 'method': 'ocr_failed', 'error': str(exc.detail), 'lines': []} for i in indices]
    return [p for start in range(0, len(reader.pages), 5)
            for p in read(list(range(start, min(start + 5, len(reader.pages)))))]


def extract_candidates(content, kind=None, *, visual=False):
    if len(content) > 25 * 1024 * 1024:
        raise HTTPException(413, 'La lectura admite archivos de hasta 25 MB.')
    try:
        native = []
        needs_ocr = []
        if content.startswith(b'%PDF-'):
            reader = PdfReader(io.BytesIO(content))
            if reader.is_encrypted:
                raise ValueError('encrypted')
            if not 0 < len(reader.pages) <= 120:
                raise HTTPException(422, 'La lectura admite hasta 120 páginas por documento.')
            for number, page in enumerate(reader.pages, 1):
                text = page.extract_text() or ''
                native.append({'page': number, 'text': text, 'method': 'text', 'lines': []})
                if not text.strip() or _has_images(page):
                    needs_ocr.append(number)
        elif content.startswith(b'\x89PNG\r\n\x1a\n') or content.startswith(b'\xff\xd8\xff'):
            needs_ocr = [1]
        else:
            raise HTTPException(422, 'Solo se pueden leer PDF, JPG y PNG.')
        pages = native
        if needs_ocr:
            recognized = _read_in_batches(content, reader) if native and (len(native) > 30 or len(content) > MAX_READ) else mesa_ocr.read_pages(content)
            if native and len(recognized) != len(native):
                raise HTTPException(422, 'La lectura del escaneo no cubrió todas las páginas.')
            pages = []
            for item in recognized:
                original = native[item['page']-1] if native else None
                if original and item['page'] not in needs_ocr:
                    pages.append(original)
                elif original and original['text'].strip():
                    pages.append({**item, 'text': original['text'] + '\n' + item['text'], 'method': 'text+ocr'})
                else:
                    pages.append(item)
        if sum(len(page['text']) for page in pages) > 400000:
            raise HTTPException(422, 'El documento contiene demasiado texto. Divide el archivo.')
        patterns = {
            'rfc': r'(?<![A-Z0-9Ñ&])[A-ZÑ&]{3,4}\d{6}[A-Z0-9]{3}(?![A-Z0-9])',
            'curp': r'(?<![A-Z0-9])[A-Z]{4}\d{6}[HM][A-Z]{5}[A-Z0-9]\d(?![A-Z0-9])',
            'email': r'[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}',
            'phone': r'(?<!\d)(?:\+52[ -]?)?(?:\d{2,3}[ -])?\d{3,4}[ -]\d{4}(?!\d)',
        }
        candidates, seen = [], set()
        for page in pages:
            text = page['text']
            for field, pattern in patterns.items():
                for match in re.finditer(pattern, text, flags=re.I):
                    value = match.group().strip()
                    if field in {'rfc', 'curp'}:
                        value = value.upper()
                    if field == 'rfc' and value in {'XAXX010101000', 'XEXX010101000'}:
                        continue
                    key = (field, value, page['page'])
                    if key in seen:
                        continue
                    seen.add(key)
                    candidates.append({'field': field, 'value': value, 'page': page['page'], 'method': page['method'],
                        'excerpt': text[max(0, match.start()-65):match.end()+65].strip()})
        # Only labeled names are extracted; never split an unlabeled full name.
        name_labels = {'paternal_surname': 'apellido paterno', 'maternal_surname': 'apellido materno', 'given_names': r'nombre(?:\(s\)|s)'}
        for page in pages:
            for field, label in name_labels.items():
                for match in re.finditer(r'(?im)^\s*' + label + r'\s*[:：]\s*([^\n:：]{2,80})$', page['text']):
                    value = match.group(1).strip()
                    if not re.fullmatch(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ '-]+", value):
                        continue
                    if any(word in value.casefold() for word in ('apellido', 'nombre', 'contratante', 'firma')):
                        continue
                    key = (field, value, page['page'])
                    if key in seen:
                        continue
                    seen.add(key)
                    candidates.append({'field': field, 'value': value, 'page': page['page'], 'method': page['method'], 'excerpt': match.group().strip()})
        from services import mesa_gmm_reader
        if kind in mesa_gmm_reader.KINDS:
            extra = mesa_gmm_reader.extract(kind, pages, content)
            candidates = extra + [c for c in candidates if not any(
                (c['page'],c['field']) == (v['page'],v['field']) for v in extra)]
        reading = mesa_extraction.enrich({'candidates': candidates, 'partial': any(p.get('error') for p in pages),
                'page_errors': [{'page': p['page'], 'error': p['error']} for p in pages if p.get('error')],
                'used_ocr': bool(needs_ocr),
                'pages': [{'page': p['page'], 'text': p['text'], 'method': p['method'],
                           'partial': bool(p.get('error'))} for p in pages],
                'notice': 'Lectura local de escaneo. Revisa letras, números y a quién corresponde cada dato antes de confirmar.' if needs_ocr else 'Coincidencias del documento, no atribuidas automáticamente al contratante. Revisa la evidencia antes de confirmar.'}, content)
        if visual:
            reading['geometry'] = [p.get('lines', []) for p in pages]
        if kind in mesa_gmm_reader.KINDS:
            reading['gmm_version'] = mesa_gmm_reader.VERSION
            if kind == mesa_gmm_reader.ID:
                reading['identity_signals'] = mesa_gmm_reader.indicators(pages, candidates)
                reading['candidates'] = [c for c in candidates if c['field'] != 'phone']
        return reading
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(422, 'No se pudo leer el archivo. Puede estar protegido o dañado.') from None


def generate_form(data, case_id, revision):
    if mesa_claims.is_claim(data):
        return mesa_claims.generate(data, case_id, revision)
    state = form_status()
    if not state['can_generate']:
        raise HTTPException(409, state['notice'] + (' La comprobación está vencida.' if state['stale'] else ''))
    if data.get('product', '').strip().casefold() not in {'medicalife familiar', 'médicalife familiar'}:
        raise HTTPException(422, 'Este formato corresponde exclusivamente a MédicaLife Familiar. Confirma el producto de la cotización.')
    if not data.get('given_names') or not data.get('paternal_surname') or not data.get('rfc'):
        raise HTTPException(422, 'Confirma nombres, apellido paterno y RFC antes de generar el borrador.')
    source = TEMPLATE.read_bytes()
    if hashlib.sha256(source).hexdigest() != TEMPLATE_SHA:
        raise HTTPException(409, 'El formato local no coincide con la versión validada.')
    source_reader = PdfReader(io.BytesIO(source))
    if source_reader.get_fields() or any(a.get_object().get('/Subtype') == '/Widget' for p in source_reader.pages for a in p.get('/Annots', [])):
        raise HTTPException(409, 'El formato tiene campos no previstos por este mapeo.')
    overlay = io.BytesIO()
    canvas = Canvas(overlay, pagesize=(612, 792))
    expected = {}
    def field(name, value, x, y, width, size=10, height=14):
        if not value:
            return
        if stringWidth(value, 'Helvetica', size) > width - 4:
            raise HTTPException(422, 'El dato de ' + name + ' no cabe en el formato. Acórtalo solo si corresponde o complétalo manualmente.')
        if any(ord(c) > 255 for c in value):
            raise HTTPException(422, 'El formato requiere revisión manual para caracteres especiales.')
        canvas.acroForm.textfield(name=name, value=value, x=x, y=y, width=width, height=height,
            fontName='Helvetica', fontSize=size, borderWidth=0, fillColor=white, textColor=black,
            forceBorder=False, maxlen=max(100, len(value)))
        expected[name] = value
    field('Apellido paterno', data.get('paternal_surname', ''), 25, 584, 180)
    field('Apellido materno', data.get('maternal_surname', ''), 218, 584, 176)
    field('Nombres', data.get('given_names', ''), 405, 584, 182)
    # Character boxes are mapped from the verified first page, not inferred at runtime.
    for key, start, step, y in [('curp', 24.5, 14.63, 437), ('rfc', 316.2, 14.83, 437)]:
        for index, letter in enumerate(data.get(key, '')):
            x = start + index * step + (7.4 if key == 'rfc' and index >= 10 else 0)
            field(f'{key}_{index+1}', letter, x + 2, y - 1, step - 3, 9, height=10)
    email = data.get('email', '')
    if email:
        local, domain = email.rsplit('@', 1)
        field('Correo usuario', local, 25, 401, 164, 9)
        field('Correo dominio', domain, 207, 401, 150, 9)
    field('Telefono', data.get('phone', ''), 367, 401, 175, 10)
    canvas.showPage(); canvas.save()
    writer = PdfWriter()
    writer.clone_document_from_reader(source_reader)
    overlay_reader = PdfReader(io.BytesIO(overlay.getvalue()))
    writer.pages[0].merge_page(overlay_reader.pages[0])
    # merge_page preserves widgets; attach them to one canonical AcroForm tree.
    writer.reattach_fields()
    from pypdf.generic import NameObject
    writer.root_object['/AcroForm'][NameObject('/DR')] = overlay_reader.trailer['/Root']['/AcroForm']['/DR'].clone(writer)
    writer.update_page_form_field_values(None, expected, auto_regenerate=False)
    for page in writer.pages:
        stamp = io.BytesIO(); c = Canvas(stamp, pagesize=(612, 792))
        c.setFillColorRGB(.65, .10, .10); c.setFont('Helvetica', 7)
        c.drawString(17, 780, f'BORRADOR PARCIAL - REQUIERE REVISION Y DATOS RESTANTES | Mesa {case_id[:8]} v{revision}')
        c.showPage(); c.save()
        page.merge_page(PdfReader(io.BytesIO(stamp.getvalue())).pages[0])
    output = io.BytesIO(); writer.write(output)
    result = output.getvalue()
    verify = PdfReader(io.BytesIO(result)).get_fields() or {}
    if any(verify.get(k, {}).get('/V') != v for k, v in expected.items()):
        raise HTTPException(500, 'No se pudo verificar el llenado del borrador.')
    return result, {'source_url': SOURCE_URL, 'template_sha256': TEMPLATE_SHA, 'version': state['version'],
                    'case_revision': revision, 'fields': expected, 'partial': True}
