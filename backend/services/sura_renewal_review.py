"""Read-only SURA reconciliation; never updates client/policy or delivery state."""
import csv
import io
import re
from collections import Counter
from pathlib import Path
from pypdf import PdfReader
from services.sura_renewals import full_key, verify_pdf

FIELDS = ['poliza_sura', 'contratante_sura', 'inicio_sura', 'fin_sura', 'resultado',
          'poliza_crm', 'cliente_crm', 'inicio_crm', 'fin_crm', 'rfc_crm',
          'rfc_coincide_pdf', 'nombre_coincide', 'dias_diferencia', 'detalle', 'archivo']


def candidates(policies, key):
    number = full_key(key).split('-')[-1]
    return [p for p in policies if any(str(v).strip().lstrip('0') in {number, key} for v in
            [p.policy_number, (p.metadata_json or {}).get('current_policy_number', ''),
             (p.metadata_json or {}).get('sura_full_policy_number', '')])]


def name_tokens(value):
    from services.renewal_portfolio_report import normalized
    return sorted(re.findall(r'[a-z0-9]+', normalized(value)))


def compare(entry, content, policies, filename):
    base = dict(poliza_sura=entry['key'], contratante_sura=entry['contractor'],
                inicio_sura=str(entry['start']), fin_sura=str(entry['end']), archivo=filename)
    matches = candidates(policies, entry['key'])
    if not content.startswith(b'%PDF-'):
        return [{**base, 'resultado': 'PDF inválido', 'detalle': 'No se recibió un PDF.'}]
    reader = PdfReader(io.BytesIO(content))
    if not reader.pages:
        raise ValueError('PDF sin páginas.')
    if not matches:
        return [{**base, 'resultado': 'Sin candidato CRM', 'detalle': 'No hay coincidencia por número; no se vinculó por nombre.'}]
    result = []
    for p in matches:
        rfc = (p.client.rfc or '').strip().upper() if p.client else ''
        valid, detail = False, ''
        try:
            verify_pdf(content, entry['key'], rfc, entry['start'], entry['end'])
            valid = True
        except ValueError as exc:
            detail = str(exc)
        explicit = (p.metadata_json or {}).get('sura_full_policy_number')
        if explicit and full_key(explicit) != entry['key']:
            valid, detail = False, 'La oficina/ramo previamente registrada difiere del PDF.'
        same_name = bool(p.client and name_tokens(p.client.full_name) == name_tokens(entry['contractor']))
        delta = (entry['start'] - p.effective_end_date).days
        status = ('Varios candidatos CRM' if len(matches) > 1 else
                  'Identidad pendiente' if not valid else
                  'Nombre pendiente' if not same_name else
                  'Correspondencia corroborada' if delta == 0 else 'Vigencia discrepante')
        result.append({**base, 'resultado': status, 'poliza_crm': p.policy_number,
                       'cliente_crm': p.client.full_name if p.client else '',
                       'inicio_crm': str(p.effective_start_date), 'fin_crm': str(p.effective_end_date),
                       'rfc_crm': rfc, 'rfc_coincide_pdf': 'Sí' if valid else 'No confirmado',
                       'nombre_coincide': 'Sí' if same_name else 'No', 'dias_diferencia': delta,
                       'detalle': detail or ('Inicio del documento menos vencimiento CRM; no se corrigieron fechas ni se marcaron envíos.')})
    return result


def csv_bytes(rows):
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=FIELDS, extrasaction='ignore')
    writer.writeheader()
    for row in rows:
        writer.writerow({key: ("'" + str(value) if str(value).lstrip().startswith(('=', '+', '-', '@')) else value)
                         for key, value in row.items() if key in FIELDS})
    return stream.getvalue().encode('utf-8-sig')


def summary(rows):
    counts = Counter(row['resultado'] for row in rows)
    return '\n'.join(f'{name}: {count}' for name, count in sorted(counts.items()))
