"""SURA emission reader: one normalized record per full policy identifier."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import hashlib
import json
import unicodedata
from zipfile import ZipFile

from openpyxl import load_workbook

VERSION = 'sura-emision-v2'
REQUIRED = {'OFICINA', 'RAMO', 'POLIZA', 'INICIO VIGENCIA', 'FIN VIGENCIA',
            'CONTRATANTE', 'TIPO DE RAMO', 'EMISION NETA', 'PRIMA ANUALIZADA'}


def heading(value):
    return ''.join(c for c in unicodedata.normalize('NFKD', str(value or '').strip().upper())
                   if not unicodedata.combining(c))


def identifier(value):
    if value is None or isinstance(value, bool):
        return ''
    if isinstance(value, (float, int)):
        return str(int(value)) if float(value).is_integer() else str(value)
    return str(value).strip()


def serial(value):
    return value.isoformat() if isinstance(value, (date, datetime)) else value


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def as_date(value):
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y'):
        try:
            return datetime.strptime(str(value).strip(), fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError('Fecha de vigencia inválida')


def amount(value):
    if value is None or value == '':
        return None
    try:
        result = Decimal(str(value).replace('$', '').replace(',', '').strip())
        if not result.is_finite():
            raise InvalidOperation
        return str(result)
    except InvalidOperation as exc:
        raise ValueError('Importe inválido') from exc


def parse_workbook(path):
    # Bound decompression before openpyxl sees an uploaded ZIP container.
    with ZipFile(path) as archive:
        if sum(i.file_size for i in archive.infolist()) > 250 * 1024 * 1024:
            raise ValueError('El contenido del Excel supera 250 MB')
    workbook = load_workbook(path, read_only=True, data_only=True)
    groups = defaultdict(list)
    sheets = []
    skipped = []
    row_count = 0
    try:
        for sheet in workbook:
            iterator = sheet.iter_rows(values_only=True)
            columns = None
            # The official report can have a title block before its headings.
            for header_row, values in enumerate(iterator, 1):
                normalized = [heading(v) for v in values]
                if REQUIRED <= set(normalized):
                    counts = Counter()
                    columns = []
                    for index, (label, key) in enumerate(zip(values, normalized), 1):
                        counts[key] += 1
                        columns.append({'column': index, 'label': str(label or ''),
                                        'key': (key if counts[key] == 1 else f'{key} #{counts[key]}') or f'COLUMNA {index}'})
                    if any(counts[key] > 1 for key in REQUIRED):
                        raise ValueError(f'{sheet.title}: encabezado obligatorio duplicado')
                    break
                if header_row >= 20:
                    break
            if columns is None:
                skipped.append(sheet.title)
                continue
            sheets.append({'sheet': sheet.title, 'header_row': header_row, 'columns': columns})
            for row_number, values in enumerate(iterator, header_row + 1):
                if not any(v is not None for v in values):
                    continue
                row = {col['key']: serial(v) for col, v in zip(columns, values)}
                parts = tuple(identifier(row.get(k)) for k in ('OFICINA', 'RAMO', 'POLIZA'))
                # Do not silently discard footers, incomplete identities or totals.
                if not all(parts):
                    raise ValueError(f'{sheet.title}, fila {row_number}: falta oficina, ramo o póliza')
                try:
                    start, end = (as_date(values[next(i for i,c in enumerate(columns) if c['key'] == key)])
                                  for key in ('INICIO VIGENCIA', 'FIN VIGENCIA'))
                    net, annual = amount(row.get('EMISION NETA')), amount(row.get('PRIMA ANUALIZADA'))
                except ValueError as exc:
                    raise ValueError(f'{sheet.title}, fila {row_number}: {exc}') from exc
                key = digest([*parts, start, end])
                groups[key].append({'sheet': sheet.title, 'row': row_number, 'values': row,
                                    'office': parts[0], 'branch': parts[1], 'policy_number': parts[2],
                                    'start_date': start, 'end_date': end,
                                    'warnings': ['Fin de vigencia anterior al inicio'] if end < start else [],
                                    'risk_type': str(row.get('TIPO DE RAMO') or '').strip() or 'Sin clasificar',
                                    'net_emission': net, 'annual_premium': annual,
                                    'fingerprint': digest(row)})
                row_count += 1
                if row_count > 100000:
                    raise ValueError('El reporte supera 100.000 líneas')
        if not groups:
            raise ValueError('No se encontró una hoja de emisión SURA con los encabezados requeridos')
        raw = {'version': VERSION, 'sheets': sheets, 'skipped_sheets': skipped,
               'periods': [{'id': key, 'lines': lines} for key, lines in groups.items()]}
        stats = statistics(raw)
        policies = consolidate_policies(raw)
        stats.update(consolidated_rows=stats['source_rows'] - len(policies))
        return {'version': VERSION, 'sheets': sheets, 'skipped_sheets': skipped,
                'policies': policies, 'stats': stats}
    finally:
        workbook.close()


def summarize(period):
    lines = period['lines']
    first = lines[0]  # Only fields guaranteed equal by the grouping key.
    variants = {}
    for line in lines:
        for key, value in line['values'].items():
            values = variants.setdefault(key, [])
            if value not in values:
                values.append(value)
    common = {k: v[0] for k, v in variants.items() if len(v) == 1 and v[0] not in (None, '')}
    varying = {k: v for k, v in variants.items() if len(v) > 1}
    return {'id': period['id'], 'policy_key': ' / '.join(first[k] for k in ('office', 'branch', 'policy_number')),
            **{k: first[k] for k in ('office', 'branch', 'policy_number', 'start_date', 'end_date')},
            'contractors': [str(v) for v in variants.get('CONTRATANTE', []) if v not in (None, '')],
            'risk_types': sorted({line['risk_type'] for line in lines}),
            'agent_codes': [identifier(v) for v in variants.get('CVE. AGENTE', [])],
            'statuses': [str(v) for v in variants.get('ESTATUS', []) if v not in (None, '')], 'line_count': len(lines),
            'warnings': sorted({warning for line in lines for warning in line['warnings']}),
            'duplicate_lines': len(lines) - len({line['fingerprint'] for line in lines}),
            'common': common, 'varying': varying}


def statistics(parsed):
    if 'stats' in parsed:
        return dict(parsed['stats'])
    summaries = [summarize(p) for p in parsed['periods']]
    return {'source_rows': sum(p['line_count'] for p in summaries),
            'policies': len({(p['office'], p['branch'], p['policy_number']) for p in summaries}),
            'periods': len(summaries), 'duplicate_lines': sum(p['duplicate_lines'] for p in summaries),
            'risk_types': sorted({r for p in summaries for r in p['risk_types']}),
            'unclassified_lines': sum(l['risk_type'] == 'Sin clasificar' for p in parsed['periods'] for l in p['lines']),
            'invalid_date_lines': sum(bool(l['warnings']) for p in parsed['periods'] for l in p['lines']),
            'skipped_sheets': parsed['skipped_sheets']}


def consolidate_policies(parsed):
    """Also adapts v1 archives without mutating historical evidence.

    Risks, varying values and historical dates are attributes, never policy rows.
    The longest-ending valid reported period supplies the displayed maturity;
    filtering is performed AFTER consolidation, so old periods do not resurrect
    a policy in a historical renewal window.
    """
    if 'policies' in parsed:
        return parsed['policies']
    grouped = defaultdict(list)
    for period in parsed['periods']:
        for line in period['lines']:
            grouped[(line['office'], line['branch'], line['policy_number'])].append(line)
    result = []
    for key, lines in grouped.items():
        summary = summarize({'id': digest(key), 'lines': lines})
        periods = sorted({(line['start_date'], line['end_date']) for line in lines})
        valid = [p for p in periods if p[0] <= p[1]]
        start, end = max(valid or periods, key=lambda p: (p[1], p[0]))
        summary.update(start_date=start, end_date=end, valid_dates=bool(valid),
                       reported_periods=[{'start_date': a, 'end_date': b} for a, b in periods])
        risk_details = {}
        for risk in summary['risk_types']:
            fields = summarize({'id': summary['id'], 'lines': [line for line in lines if line['risk_type'] == risk]})
            risk_details[risk] = {'common': fields['common'], 'varying': fields['varying']}
        summary['risk_details'] = risk_details
        # Keep references to the archived original, not repeated normalized rows.
        references = defaultdict(list)
        for line in lines:
            references[line['sheet']].append(line['row'])
        summary['references'] = dict(references)
        result.append(summary)
    return result
