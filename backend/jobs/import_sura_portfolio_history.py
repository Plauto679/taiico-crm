"""Load the September 2025 historical portfolio without creating clients or deliveries."""
import argparse
import hashlib
import html
import io
from datetime import datetime
from pathlib import Path

from database import SessionLocal, SuraPortfolioHistory
from parsers.sura_emision import parse_workbook
from services.sura_emision import applied_loads, policies_from
from services.sura_document_registry import with_documents


def import_archive(db, path, *, apply=False):
    data = path.read_bytes()
    if hashlib.md5(data).hexdigest() != 'fbd0dbb94f1b400d3c525fafc90d96f6':
        raise ValueError('No corresponde al concentrado SURA validado de septiembre 2025')
    parsed = parse_workbook(io.BytesIO(data))
    source = {'filename': path.name, 'sha256': hashlib.sha256(data).hexdigest(),
              'loaded_at': datetime.utcnow().isoformat() + 'Z'}
    existing = with_documents(db, policies_from(applied_loads(db)))
    saved = {r.policy_id: r.summary for r in db.query(SuraPortfolioHistory)}
    new = []
    for row in parsed['policies']:
        if row['id'] in saved:
            if saved[row['id']]['source']['sha256'] != source['sha256']:
                raise ValueError('Ya existe otra fuente histórica para esta póliza')
            continue
        if row['common'].get('AGENTE'):
            row['common']['AGENTE'] = ' '.join(html.unescape(row['common']['AGENTE']).split())
        if 'AGENTE' in row['varying']:
            row['varying']['AGENTE'] = [' '.join(html.unescape(v).split()) for v in row['varying']['AGENTE'] if v]
        row.update(historical=True, source=source)
        new.append(SuraPortfolioHistory(policy_id=row['id'], summary=row))
    print('Archivo', len(parsed['policies']), 'agentes', len({c for p in parsed['policies'] for c in p['agent_codes']}),
          'coincidencias', sum(r['id'] in existing for r in parsed['policies']), 'altas históricas', len(new))
    if apply:
        db.add_all(new)
        db.commit()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('path', type=Path)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    with SessionLocal() as db:
        import_archive(db, args.path, apply=args.apply)
