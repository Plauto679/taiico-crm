"""Document evidence enrichment. Suggestions are never authoritative CRM facts."""
import hashlib
import re

VERSION = '2.1'


def enrich(result, content):
    digest = hashlib.sha256(content).hexdigest()
    candidates = result['candidates']
    # Read labels on separate lines as used in SUD exports. Keep uncertain values
    # verbatim: an OCR error must not silently turn into a corrected identifier.
    labels = {
        'birth_date': r'Fecha de Nacimiento(?: \(dd/mm/aaaa\))?',
        'legal_name': r'Denominación o Razón Social',
        'postal_code': r'Código [Pp]ostal',
        'street': r'Calle\s*/\s*Avenida',
        'exterior_number': r'(?:Número exterior|No\. Exterior)',
        'interior_number': r'(?:Número interior|No\. Interior)',
        'country': r'País', 'state': r'Estado',
        'identification_number': r'Número de Identificación',
        'given_names': r'Nombre\s*\(s\)',
        'paternal_surname': r'Apellido [Pp]aterno',
        'maternal_surname': r'Apellido [Mm]aterno',
    }
    for page in result['pages']:
        for field, label in labels.items():
            for match in re.finditer(r'(?im)^\s*' + label + r'\s*\n([^\n]{1,160})', page['text']):
                value = match.group(1).strip()
                if field == 'birth_date' and any(c['field']==field and c['page']==page['page'] for c in candidates):
                    continue
                if not value or any(c['field'] == field and c['value'] == value and c['page'] == page['page'] for c in candidates):
                    continue
                candidates.append({'field': field, 'value': value, 'page': page['page'],
                                   'method': page['method'], 'excerpt': match.group(0).strip()})
    for c in candidates:
        issuer = c['field'] == 'email' and c['value'].lower().split('@')[-1] in {'cfe.mx', 'sat.gob.mx', 'sat.gob.m', 'metlife.com.mx'}
        c['role'] = 'issuer' if issuer else 'unassigned'
        c['review_status'] = 'unreviewed'
        c['warnings'] = (['Contacto del emisor; no corresponde automáticamente al cliente.'] if issuer else [])
        if 'ocr' in c['method']:
            c['warnings'].append('Lectura OCR: comprobar caracteres contra la imagen original.')
        c['warnings'].append('Confirmar persona y rol; el contexto de una página puede incluir varias personas.')
        c['id'] = hashlib.sha256(f"{VERSION}|{digest}|{c['page']}|{c['field']}|{c['value']}".encode()).hexdigest()
        c['document_sha256'] = digest
        c['can_apply_to_case'] = not issuer and c['field'] in {
            'rfc', 'curp', 'email', 'phone', 'given_names', 'paternal_surname', 'maternal_surname'}
        if c['field'] == 'rfc' and len(c['value']) == 12:
            c['can_apply_to_case'] = False  # Legacy CaseData still represents a physical person.
            c['warnings'].append('RFC de persona moral: conservar en revisión documental, sin sobrescribir al asegurado.')
    result.update(schema_version=VERSION, document_sha256=digest,
                  extraction_id=hashlib.sha256(f'{VERSION}|{digest}'.encode()).hexdigest(),
                  notice='Datos propuestos sin confirmar. Asigna la persona y su rol, revisa la página original y registra tu decisión. Esta revisión no acepta el trámite ni envía notificaciones.')
    return result
