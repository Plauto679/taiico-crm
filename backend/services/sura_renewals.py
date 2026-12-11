"""SURA renewal identity and delivery rules, independent of browser actions."""
import calendar
import io
import re
from datetime import date
from services.renewal_portfolio_report import normalized

INTERNAL_PROSPECTORS = {
    'pamela asmara alfaro mendoza', 'pamela alfaro',
    'veronica yunuen alfaro mendoza', 'veronica alfaro', 'veronica',
    'alberto alfaro mendoza', 'alberto alfaro',
}
TAIICO_SURA_AGENT = '7531'


def shift_months(day, months):
    year, month = divmod(day.year * 12 + day.month - 1 + months, 12)
    return date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))


def full_key(value):
    match = re.fullmatch(r'\s*(\d+)\s*-\s*(\d+)\s*-\s*(\d+)\s*', str(value))
    if not match:
        raise ValueError('Falta la clave completa oficina-ramo-póliza.')
    return '-'.join(str(int(part)) for part in match.groups())


def taiico_agent(code):
    return str(code).strip().lstrip('0') == TAIICO_SURA_AGENT


def delivery_target(client_email, prospectors, *, legacy_prospector='', copy_internal=False):
    # An assignment missing from the structured directory is not "no prospector".
    if not prospectors and str(legacy_prospector or '').strip():
        raise ValueError('Prospectador de cartera sin asignación vigente; revisar antes de enviar.')
    external = [p for p in prospectors if normalized(p['name']) not in INTERNAL_PROSPECTORS]
    if external and len(external) != len(prospectors):
        raise ValueError('Asignación mixta de prospectadores internos y externos; requiere revisión.')
    if external:
        if len(external) != 1:
            raise ValueError('Varios prospectadores externos; requiere elegir destinatario.')
        emails, target = [external[0]['email']], 'prospector'
    else:
        emails, target = [client_email or ''], 'client'
        if copy_internal:
            emails += [p['email'] for p in prospectors]
    if any(not re.fullmatch(r'[^\s@,;]+@[^\s@,;]+\.[^\s@,;]+', e.strip()) for e in emails):
        raise ValueError('Falta correo válido del prospectador' if target == 'prospector' else 'Falta correo del cliente o el registrado no es válido')
    return target, list(dict.fromkeys(e.strip().lower() for e in emails))


def verify_pdf(content, key, rfc, start, end):
    from pypdf import PdfReader
    if not content.startswith(b'%PDF-') or len(content) > 18 * 1024 * 1024:
        raise ValueError('La descarga no es un PDF válido de hasta 18 MB.')
    reader = PdfReader(io.BytesIO(content))
    text = '\n'.join(page.extract_text() or '' for page in reader.pages)
    compact = re.sub(r'\s+', '', text).upper()
    if not rfc or rfc.upper() in {'XAXX010101000', 'XEXX010101000'} or rfc.upper() not in compact:
        raise ValueError('El RFC del PDF no confirma al cliente del CRM.')
    office, branch, number = full_key(key).split('-')
    # Some SURA PDFs store text out of reading order. Check the labelled
    # three-column header in layout mode rather than matching arbitrary numbers.
    labels = [(r'Oficina', office), (r'Ramo', branch), (r'P[oó]liza(?:\s*(?:No\.?|N[oú]mero|[-:]|\s))*', number)]
    inline_match = all(re.search(label + r'\s*0*' + re.escape(value) + r'(?!\d)', text, re.I) for label, value in labels)
    if not inline_match:
        layout = reader.pages[0].extract_text(extraction_mode='layout') or ''
        lines = layout.splitlines()
        header_match = False
        for index, line in enumerate(lines[:-1]):
            header = re.search(r'Oficina\s+Ramo\s+P[oó]liza\s*(?:No\.?|N[oú]mero)?', line, re.I)
            if header:
                values = re.findall(r'\b\d+\b', lines[index + 1][header.start():])
                if len(values) == 3 and '-'.join(str(int(v)) for v in values) == full_key(key):
                    header_match = True
        if not header_match:
            raise ValueError('No se pudo confirmar la clave completa en el PDF; revisión necesaria.')
    for day in (start, end):
        if day.strftime('%d/%m/%Y') not in compact:
            raise ValueError('La vigencia del PDF no coincide con la renovación.')
    return text


def match_policy(policies, entry):
    key = full_key(entry['key'])
    number = key.split('-')[-1]
    matches = []
    for policy in policies:
        meta = policy.metadata_json or {}
        explicit = meta.get('sura_full_policy_number')
        if explicit and full_key(explicit) != key:
            continue
        candidates = [policy.policy_number, meta.get('current_policy_number', '')]
        if explicit == key or any(str(c).lstrip('0') == number or str(c) == key for c in candidates):
            if policy.effective_end_date == entry['start']:
                matches.append(policy)
    if len(matches) != 1:
        raise ValueError('No hay una póliza única en el CRM con ese número y fin de vigencia.')
    policy = matches[0]
    if not policy.client or policy.client.status == 'inactive' or policy.status in {'cancelled', 'canceled', 'renewed'}:
        raise ValueError('Cliente o póliza no disponible para renovación.')
    return policy
