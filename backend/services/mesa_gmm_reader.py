"""Field candidates for Emisión. All observations require human verification."""
import io
import re
from datetime import datetime

from fastapi import HTTPException
from PIL import Image, ImageFilter, ImageOps

from services import mesa_ocr, mesa_preview

ID = 'Identificación oficial'
PROOF = 'Comprobante de domicilio'
LETTER = 'Carta Firma SUD'
OLD_LETTER = 'Carta Firma Solicitud Única Digital Sign Now'
QUOTE = 'Cotización'
KINDS = {ID, LETTER, OLD_LETTER, QUOTE}
VERSION = 'gmm-1'


def detail(content, page, lines):
    """Retry small INE text on a contrast-enhanced strip of the original scan."""
    if page > 4:
        return ''
    anchors = [l for l in lines if re.search('INSTITUTO NACIONAL ELECTORAL|CREDENCIAL PARA VOTAR|IDMEX', l['text'], re.I)]
    if not anchors:
        return ''
    result = []
    try:
        with Image.open(io.BytesIO(mesa_preview.render_page(content, page))) as original:
            image = original.convert('L')
        front = next((l for l in anchors if 'IDMEX' not in l['text'].upper()), None)
        back = next((l for l in anchors if 'IDMEX' in l['text'].upper()), None)
        regions = []
        if front and front['height'] < .05:
            regions.append((0, .4) if .09 < front['y'] < .18 else (front['y']-.06, front['y']+.36))
        if back and back['height'] < .05:
            regions.append((back['y']-.09, back['y']+.13))
        for a,b in regions:
            pic = image.crop((0, int(image.height*max(0,a)), image.width, int(image.height*min(1,b))))
            pic = ImageOps.autocontrast(pic, cutoff=1).filter(ImageFilter.UnsharpMask(radius=2, percent=160, threshold=3))
            buf = io.BytesIO()
            pic.save(buf, 'PNG')
            result.append(mesa_ocr.read_pages(buf.getvalue())[0]['text'])
    except (HTTPException, OSError, ValueError):
        pass
    return '\n'.join(result)


def identity(text, extra, add):
    raw = text.upper()
    enhanced = extra.upper()
    combined = raw+'\n'+enhanced
    # Keep the entire first block before <<, including any printed check digit.
    mrz = re.search(r'IDMEX[ \t]*([0-9]{9,10})(?=<<|\s|$)', combined)
    if mrz:
        add('idmex', 'IDMEX'+mrz[1], mrz[0])
    sex = re.search(r'\b(?:SEXO|BEXO)\s*[: ]*([HM])\b', combined) or re.search(r'\b\d{7}([HM])\d{7}MEX', combined)
    if sex:
        add('sex', sex[1], sex[0])
    for source in (enhanced, raw):
        # Never use the agent's certification date as the date of birth.
        front = re.split('COTEJAD|IDMEX', source)[0]
        dob = re.search(r'NACIMI?ENTO[^\n]*(?:\n[^\n]*){0,2}?\n?(\d{2}/\d{2}/\d{4})', front)
        if dob:
            try:
                datetime.strptime(dob[1], '%d/%m/%Y')
                add('birth_date', dob[1], dob[0])
            except ValueError:
                pass
        years = re.search(r'\b((?:19|20)\d{2})[ \t]*[-–]+[ \t]*((?:19|20)\d{2})\b', front)
        if years and int(years[1]) < int(years[2]):
            add('validity', years[1]+' – '+years[2], years[0])
        lines = [v.strip() for v in front.splitlines() if v.strip()]
        for i,line in enumerate(lines):
            if re.fullmatch('NOM[BЕE]RE|NOMBRE|NOMERE|NOUERE',line):
                parts = []
                for name in lines[i+1:i+4]:
                    if re.match('DOM|DONIC|CLAVE|SEXO|CURP',name) or not re.fullmatch("[A-ZÑÁÉÍÓÚÜ .'-]{2,75}", name):
                        break
                    parts.append(name)
                if len(parts)>=2:
                    add('full_name',' '.join(parts),'\n'.join(parts))
            if re.fullmatch(r'DO[MN]IC[A-Z]{2,5}',line):
                parts = []
                for address in lines[i+1:i+5]:
                    if re.match('CLAVE|CURP|AÑO|FECHA|SEXO',address):
                        break
                    parts.append(address)
                value = ' '.join(parts)
                if value:
                    add('address',value,value)
                cp = re.search(r'\b\d{5}\b',value)
                if cp:
                    add('postal_code',cp[0],value)
    # A second reading can be ambiguous. Show machine-readable names separately.
    printed = re.search(r'(?m)^([A-ZÑ]+<[A-ZÑ<]+<<[A-ZÑ<]+)$',raw)
    if printed:
        add('mrz_name',printed[1],printed[0])


def letter(text, lines, add):
    dates = re.findall(r'(?im)lugar y fecha\s*:\s*([^\n]+)', text)
    for key,v in zip(('letter_date','interview_date'), dates):
        add(key,v,v)
    for key,pattern in {
        'letter_product':r'(?im)^seguro[ _]+([^\n]+?)(?=\s+para una cobertura|$)',
        'coverage_term':r'para una cobertura de[\s_]+(\d+\s+(?:años?|meses?|días?))',
        'letter_folio':r'bajo el registro[, _\s]+([A-Z0-9-]{6,30})',
        'interview_folio':r'fol.o solicitud de seguro[ _:\s]+([A-Z0-9-]{6,30})',
        'letter_email':r'([\w.+-]+[ \t]*@[ _\t]*[\w.-]+\.[A-Z]{2,})',
        'agent_name':r'Nombre y Firma del Agente[^\n]*\n([^\n]+)',
        'agent_code':r'Nombre y Firma del Agente[^\n]*\n[^\n]+\n(\d{3,12})',
    }.items():
        m = re.search(pattern,text,re.I)
        if m:
            add(key,m[1],m[0])
    # Two independent columns. Read the value just above its printed label.
    for label in lines:
        name = label['text'].strip().lower()
        key = {'nombre del contratante':'letter_contractor','nombre del solicitante':'letter_applicant',
               'nacionalidad':'contractor_nationality' if label['x']<.5 else 'applicant_nationality'}.get(name)
        if not key:
            continue
        nearby = [v for v in lines if 0.005 < label['y']-v['y'] < .04 and abs(label['x']-v['x'])<.12
                  and not re.match('Nombre del|Firma del|Nacionalidad',v['text'],re.I)]
        if nearby:
            value = max(nearby,key=lambda v:v['y'])['text']
            add(key,value,value+' · '+name)


def quote(text, add):
    for key,pattern in {
        'product':r'(M[ée]dicaLife\s+(?:Familiar|Primordial|Internacional))\b',
        'plan':r'Características del plan\s+([^\n]+)',
        'quote_contractor':r'Contratante\s*\n(.{2,180}?)\s*\nSuma\s*Asegurada',
        'insured_sum':r'Suma\s*Asegurada\s*\n(.{1,100}?)\s*\nDeducible',
        'deductible':r'Deducible(?: Nacional)?\s*[:\n]\s*([^\n]+)',
        'coinsurance':r'Coaseguro(?: Nacional)?\s*[:\n]\s*([^\n]+)',
        'payment_frequency':r'Forma de pago\s*[:\n]\s*([^\n]+)',
        'residence':r'Residencia:\s*(.{2,160}?)\s*\nCotización',
        'additional_cover':r'Coberturas adicionales solicitadas\s*\n([^\n]+)',
        'group_policy':r'Póliza Grupo\s*\n([^\n]+)',
        'company':r'Empresa\s*\n(.{1,150}?)\s*\nSolicitantes',
        'net_premium':r'Prima Neta Anual\s+([\d,.$]+)',
        'fee':r'Derecho de póliza\s+([\d,.$]+)',
        'subtotal':r'Subtotal\s+([\d,.$]+)',
        'tax':r'\bIVA\s+([\d,.$]+)',
        'total_premium':r'Prima Total\s+([\d,.$]+)',
        'quote_date':r'Fecha de elaboración:\s*([^\n]+)',
        'quote_validity':r'vigencia de\s+(\d+ días naturales)',
    }.items():
        m = re.search(pattern,text,re.I|re.S)
        if m:
            add(key,' '.join(m[1].split()),m[0])
    table = re.search(r'Solicitantes\s+Sexo\s+Edad\s+Prima\s*Anual(.*?)Prima Neta',text,re.S|re.I)
    if table:
        for idx,m in enumerate(re.finditer(r'([A-ZÁÉÍÓÚÜÑ .\n-]{2,180}?)\s+(Femenino|Masculino)\s+(\d{1,3})\s+([$\d.,]+)',table[1],re.I),1):
            for field,value in zip(('applicant','sex','age','premium'),m.groups()):
                add(f'quote_{idx}_{field}',' '.join(value.split()),m[0].strip())


def extract(kind, pages, content):
    result = []
    seen = set()
    for page in pages:
        def add(key,value,excerpt):
            if (page['page'],key) in seen or not value.strip():
                return
            seen.add((page['page'],key))
            result.append(dict(field=key,value=value.strip()[:200],excerpt=excerpt[:450],
                               page=page['page'],method=page['method']))
        if kind == ID:
            extra = detail(content,page['page'],page.get('lines',[]))
            identity(page['text'],extra,add)
            if extra:
                page['text'] += '\nSegunda lectura OCR\n'+extra
        elif kind in {LETTER,OLD_LETTER}:
            letter(page['text'],page.get('lines',[]),add)
        elif kind == QUOTE:
            quote(page['text'],add)
    return result


def indicators(pages, candidates):
    text = '\n'.join(p['text'] for p in pages)
    fields = {c['field'] for c in candidates}
    edges = any(l['x'] <= .003 or l['y'] <= .003 or l['x']+l['width'] >= .997 or l['y']+l['height'] >= .997
                for p in pages for l in p.get('lines', []))
    return {
        'front': bool(re.search('CREDENCIAL PARA VOTAR|INSTITUTO NACIONAL ELECTORAL', text, re.I)),
        'back': 'idmex' in fields,
        'mark': bool(re.search(r'COTEJAD[AO]\s+(?:CON(?:TRA)?\s+)?(?:EL\s+)?ORI', text, re.I)),
        'edge': edges,
        'address': {'address','postal_code'} <= fields,
        'unread': [key for key in ('full_name','sex','address','postal_code','validity','birth_date','idmex') if key not in fields]
    }
