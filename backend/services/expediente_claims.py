"""Local administrative evidence for Siniestros. No clinical interpretation."""
import hashlib
import io
import re
from zipfile import ZipFile

from services import pendientes, mesa_claim_payload
from services.expediente_reader import norm, classify, read, digits, LIMIT

SOURCE = 'siniestros'
KINDS = {
    'request': 'Solicitud del asegurado', 'id': 'Identificación', 'dom': 'Comprobante de domicilio',
    'medical': 'Informe Médico', 'pdf': 'Facturas PDF', 'xml': 'Facturas XML',
    'settlement': 'Finiquito', 'rx': 'Receta médica desglosada',
    'lab': 'Resultados e interpretación de estudios', 'bank': 'Estado de cuenta bancario',
    'consent': 'Consentimiento informado firmado', 'birth': 'Acta de nacimiento del paciente',
    'curp':'CURP', 'discharge':'Nota de alta firmada', 'pass':'Carta pase de programación de cirugía',
    'histology':'Reporte histopatológico', 'denied':'Carta de rechazo',
}
PATTERNS = [
    ('pdf',r'folio fiscal|representacion impresa de un cfdi|sello digital del (?:cfdi|sat)|comprobante fiscal digital'),
    ('settlement',r'finiquito|liquidacion de (?:la )?(?:reclamacion|siniestro)|desglose de (?:pago|indemnizacion)|detalle del pago de siniestro'),
    ('denied',r'carta de rechazo|improcedencia de (?:la )?reclamacion'),
    ('request',r'solicitud (?:de |para |del |unica de )?(?:reclamacion|reembolso|asegurado|pago de siniestro|indemnizacion)|aviso de (?:accidente|enfermedad|siniestro)'),
    ('medical',r'informe (?:del )?medico|informe de (?:el )?medico tratante|reporte medico'),
    ('consent',r'consentimiento informado'),('rx',r'receta medica'),
    ('histology',r'reporte histopatologico'),('lab',r'resultados de (?:laboratorio|estudios)'),
    ('curp',r'constancia de la clave unica de registro de poblacion'),
    ('birth',r'acta de nacimiento'),('discharge',r'nota de (?:alta|egreso)'),
    ('pass',r'carta pase'),('bank',r'estado de cuenta.{0,160}(?:banco|clabe|bancario)'),
]
UUID = r'\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b'


def is_claim(row):
    return str(row.get('id','')).startswith(SOURCE+':')


def evidence_type(text):
    header = text[:900]
    if re.search(PATTERNS[0][1],text):
        return 'pdf'
    basic = classify(text)
    if basic in ('id','dom'):
        return basic
    for code, pattern in PATTERNS[1:]:
        if re.search(pattern,header):
            return code
    return ''


def one(content, name, declared):
    if name.lower().endswith('.xml'):
        cfdi = mesa_claim_payload.parse_cfdi(content,'')
        if not cfdi.get('issuer') or not cfdi.get('recipient'):
            raise ValueError('CFDI incompleto')
        key = norm(cfdi.get('uuid'))
        method, kind, number = 'XML','xml',''
    else:
        text,method = read(content)
        if len(text)<25:
            raise ValueError('Lectura insuficiente')
        kind = evidence_type(text)
        # Some forms have a non-text graphic title and repeated form labels.
        if not kind and 'datos del asegurado' in text and 'poliza' in text and (
            'reclamacion' in text or 'solicitud' in norm(name) or 'solicitud' in norm(declared)
        ):
            kind = 'request'
        if kind=='request' and re.search(r'\b(carta|finiquito)\b', norm(name)) and 'datos del asegurado' not in text:
            kind = ''
        key = re.search(UUID,text) if kind=='pdf' else None
        key = key[0] if key else ''
        match = re.search(r'\b(?:numero de poliza|poliza(?: no\.?)?)\s*[:#-]?\s*([a-z]?\d{6,12})\b',text)
        number = match[1].upper() if match and kind in ('request','settlement','medical','denied') else ''
    return dict(kind=kind,method=method,number=number,declared=declared,
                uuid_hash=hashlib.sha256(key.encode()).hexdigest() if key else '')


def inspect(content, name, declared):
    if not content.startswith(b'PK'):
        return [one(content,name,declared)]
    with ZipFile(io.BytesIO(content)) as archive:
        items=[i for i in archive.infolist() if i.filename.lower().endswith(('.pdf','.xml','.png','.jpg','.jpeg'))]
        if not items or len(items)>20 or sum(i.file_size for i in items)>LIMIT:
            raise ValueError('ZIP fuera de límites')
        result=[]
        for item in items:
            try:
                fact=one(archive.read(item),item.filename,declared)
                result.append(dict(fact,method='ZIP · '+fact['method']))
            except Exception:
                result.append({'error':True})
        return result


def checklist(row, facts):
    """Use the actual published requirements where Mesa has made a handoff."""
    s = row['summary']
    found = {f['kind'] for f in facts if f.get('kind')}
    present = [name for kind,name in KINDS.items() if kind in found]
    issues = set()
    mesa = pendientes._mesa_document_context(row) if row.get('mesa_case_id') else None
    if row.get('mesa_case_id') and not (mesa and mesa.get('requirements')):
        issues.add('No se pudieron confirmar los requisitos de Mesa')
    if mesa and mesa.get('requirements'):
        declared = {f['declared'] for f in facts if f.get('declared') and f.get('method')}
        required = mesa['requirements']
        missing = [name for name in required if name not in declared]
        present = [name for name in required if name in declared]
        for f in facts:
            tag = norm(f.get('declared'))
            if tag not in {norm(x) for x in required}:
                continue
            expected = next((code for prefix,code in [
                ('solicitud','request'),('informe medico','medical'),('identificacion','id'),
                ('facturas pdf','pdf'),('facturas xml','xml'),('comprobante de domicilio','dom'),
                ('curp','curp'),('estado de cuenta bancario','bank'),('receta','rx'),
                ('consentimiento','consent')] if tag.startswith(prefix)),None)
            if expected and f.get('kind')!=expected:
                issues.add('Validar el contenido de '+f['declared'])
    else:
        # Keep the legacy checklist of Pendientes, gating settlement on payment.
        required = list(pendientes.SINIESTROS_DOCUMENT_REQUIREMENTS)
        status = norm(s.get('Estatus'))
        movement = norm(s.get('Tipo de Trámite'))
        if status != 'pagado':
            required.remove('Finiquito')
        if 'programad' in movement or 'programacion' in movement or 'progamada' in movement:
            if status!='pagado':
                required.remove('Facturas')
            if 'medicamento' in movement:
                required.append(KINDS['rx'])
            if 'cirugia' in movement:
                required.append(KINDS['consent'])
        if not movement:
            issues.add('Falta el tipo de trámite')
        if not status:
            issues.add('Falta el estatus del siniestro')
        if 'pdf' in found or 'xml' in found:
            present.append('Facturas')
        missing = [name for name in required if name not in present]
        present = [name for name in present if name!='Facturas']
        if 'settlement' in found and status!='pagado':
            issues.add('Hay finiquito. Verificar estatus de pago')
    if {'pdf','xml'} <= found:
        def hashes(kind):
            return {f.get('uuid_hash') for f in facts if f.get('kind')==kind}
        if not all(hashes('xml') | hashes('pdf')) or hashes('xml')!=hashes('pdf'):
            issues.add('Verificar correspondencia entre facturas PDF y XML')
    numbers = sorted({f['number'] for f in facts if f.get('number')})
    recorded = digits(s.get('Póliza',''))
    if not recorded:
        issues.add('Falta capturar la póliza')
    elif any(digits(n)!=recorded for n in numbers):
        issues.add('Número de póliza distinto al registro')
    if any(f.get('skip') for f in facts):
        issues.add('Hay archivos que requieren lectura manual')
    return present,missing,issues,numbers
