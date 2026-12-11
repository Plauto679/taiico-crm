"""Import only collection statuses/details and persistent observations; dry run by default."""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys
import unicodedata
from uuid import NAMESPACE_URL, uuid5

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from openpyxl import load_workbook
from database import AuditLog, SessionLocal, engine
from services.auth import get_access_profile
from services import collection_follow_ups as history, collection_observations as notes
from services.metlife_collection_base import collection_base


def text(value):
    return '' if value is None else str(value).strip()


def normalized(value):
    return ''.join(c for c in unicodedata.normalize('NFD', text(value)).upper() if c.isalnum())


def policy_key(value):
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    number = text(value)
    return number.lstrip('0') or '0' if number.isdigit() else number


def read_rows(path):
    workbook = load_workbook(path, read_only=True, data_only=True)
    required = ['poliza','contratante','estatusdeseguimiento','otrosdetalledelestatus','columna1']
    found = []
    try:
        for sheet in workbook:
            columns = None
            for index, row in enumerate(sheet.iter_rows(values_only=True), 1):
                if columns is None:
                    headers = {normalized(v).lower(): i for i,v in enumerate(row) if v is not None}
                    if not set(required) <= headers.keys():
                        continue
                    columns = headers
                    continue
                if not any(v is not None for v in row):
                    continue
                def value(key): return row[columns[key]]
                found.append({'sheet':sheet.title,'row':index,'source_policy':text(value('poliza')),
                    'policy_key':policy_key(value('poliza')), 'client_name':text(value('contratante')),
                    'status':text(value('estatusdeseguimiento')), 'detail':text(value('otrosdetalledelestatus')),
                    'observations':text(value('columna1'))})
    finally:
        workbook.close()
    if not found:
        raise ValueError('No se encontró una tabla con las columnas solicitadas.')
    return found


def build_plan(rows, portfolio, *, insurer='Metlife', branch='VIDA'):
    index = defaultdict(list)
    for policy in portfolio:
        index[policy_key(policy['# de Póliza'])].append(policy)
    duplicates = Counter(row['policy_key'] for row in rows)
    planned, errors = [], []
    for row in rows:
        item = dict(row)
        candidates = index[row['policy_key']]
        if duplicates[row['policy_key']] != 1:
            errors.append({'row':row['row'],'reason':'duplicate_source_policy'})
        elif len(candidates) != 1:
            errors.append({'row':row['row'],'reason':'missing_or_ambiguous_policy','matches':len(candidates)})
        elif normalized(candidates[0].get('Contratante')) != normalized(row['client_name']):
            errors.append({'row':row['row'],'reason':'client_name_mismatch'})
        elif row['status'] and row['status'] not in history.FOLLOW_UP_STATUSES:
            errors.append({'row':row['row'],'reason':'unknown_status'})
        elif row['detail'] and not row['status']:
            errors.append({'row':row['row'],'reason':'detail_without_status'})
        elif len(row['observations']) > 10000:
            errors.append({'row':row['row'],'reason':'observations_too_long'})
        else:
            item['policy_number'] = candidates[0]['# de Póliza']
            if row['status']:
                item['follow_up'] = history.FollowUpInput(insurer=insurer, branch=branch,
                    policy_number=item['policy_number'], channel='Otro', outcome=row['status'], comment=row['detail']).model_dump()
            planned.append(item)
    return {'rows':planned,'errors':errors,'summary':{'source_rows':len(rows),'matched':len(planned),
        'followups':sum(bool(r.get('follow_up')) for r in planned),
        'observations':sum(bool(r['observations']) for r in planned),
        'blank_rows_unchanged':sum(not r['status'] and not r['detail'] and not r['observations'] for r in planned)}}


def apply_plan(db, plan, *, source_hash, source_name, profile, insurer='Metlife', branch='VIDA'):
    if not profile.can_operate('cobranza'):
        raise ValueError('El usuario no puede operar Cobranza.')
    if plan['errors']:
        raise ValueError('El cruce contiene errores; no se aplicó ninguna fila.')
    batch_id = str(uuid5(NAMESPACE_URL, f'collection_excel_import:{source_hash}:{insurer}:{branch}'))
    receipt = db.get(AuditLog, batch_id)
    if receipt:
        return {**receipt.changes_json['summary'], 'already_applied':True}
    allowed = history.visible_policies(insurer, branch, profile)
    if any(r['policy_number'] not in allowed for r in plan['rows']):
        raise ValueError('Cambió el acceso a las pólizas; vuelve a validar el archivo.')
    for row in plan['rows']:
        if not row['observations']:
            continue
        existing = notes.current(db, insurer, branch, row['policy_number'])
        if existing and existing.changes_json['text'] and existing.changes_json['text'] != row['observations']:
            raise ValueError(f"La fila {row['row']} ya tiene observaciones diferentes; no se sobrescribieron.")
    for row in plan['rows']:
        provenance = {'type':'collection_excel_import','source_sha256':source_hash,'filename':source_name,
            'sheet':row['sheet'],'row':row['row'],'batch_id':batch_id}
        if row.get('follow_up'):
            values = row['follow_up']
            db.add(AuditLog(id=str(uuid5(NAMESPACE_URL, f"{batch_id}:{row['sheet']}:{row['row']}:followup")),
                username=profile.username, module='cobranza', action=history.ACTION, entity_type='collection_policy',
                entity_id=history.entity_key(insurer, branch, row['policy_number']), http_method='IMPORT',
                endpoint='import_collection_follow_ups', status_code=201, outcome='exitoso',
                changes_json={**values,'provenance':provenance}))
        if row['observations']:
            previous = notes.current(db, insurer, branch, row['policy_number'])
            notes.save_in_session(db, insurer=insurer, branch=branch, policy_number=row['policy_number'],
                text=row['observations'], revision=previous.id if previous else None,
                username=profile.username, provenance=provenance)
    db.add(AuditLog(id=batch_id, username=profile.username, module='cobranza', action='collection_excel_import',
        entity_type='collection_import', entity_id=source_hash, http_method='IMPORT', endpoint='import_collection_follow_ups',
        status_code=201, outcome='exitoso', changes_json={'source_sha256':source_hash,'filename':source_name,
            'summary':plan['summary'],'insurer':insurer,'branch':branch}))
    db.flush()
    return {**plan['summary'], 'already_applied':False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('workbook', type=Path)
    parser.add_argument('--username', required=True)
    parser.add_argument('--report-dir', type=Path, required=True)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    profile = get_access_profile(args.username)
    if not profile.can_operate('cobranza'):
        raise ValueError('El usuario no puede operar Cobranza.')
    content_hash = sha256(args.workbook.read_bytes()).hexdigest()
    rows = read_rows(args.workbook)
    plan = build_plan(rows, collection_base('VIDA',None,None,profile,include_portal=False))
    args.report_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    args.report_dir.chmod(0o700)
    (args.report_dir/'plan.json').write_text(json.dumps(plan,ensure_ascii=False,indent=2))
    result = {**plan['summary'],'errors':plan['errors'],'applied':False}
    if args.apply:
        if plan['errors']:
            raise ValueError('Corrige el cruce antes de aplicar. Consulta plan.json.')
        backup = args.report_dir/'before.sqlite3'
        if not backup.exists():
            if engine.dialect.name != 'sqlite':
                raise ValueError('Este importador requiere respaldo SQLite antes de aplicar.')
            source = engine.raw_connection()
            try:
                with sqlite3.connect(backup) as destination:
                    source.driver_connection.backup(destination)
                backup.chmod(0o600)
            finally:
                source.close()
        with SessionLocal.begin() as db:
            result = {**apply_plan(db,plan,source_hash=content_hash,source_name=args.workbook.name,profile=profile), 'applied':True}
    (args.report_dir/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
    print(json.dumps(result,ensure_ascii=False))


if __name__ == '__main__':
    main()
