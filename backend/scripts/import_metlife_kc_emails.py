"""Import extracted KC email rows; dry run by default, with backup and audit on apply."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def policy_key(value):
    text = str(value or '').strip()
    return (text.lstrip('0') or '0') if text.isdigit() else text.upper()


def valid_email(value):
    if len(value) > 254 or '..' in value:
        return False
    return bool(re.fullmatch(
        r"[a-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[a-z0-9!#$%&'*+/=?^_`{|}~-]+)*"
        r"@[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+",
        value,
    ))


def build_plan(rows, policies, clients):
    index = defaultdict(set)
    for policy in policies:
        if policy['insurer_id'] != 'metlife':
            continue
        for number in (policy['policy_number'], (policy.get('metadata') or {}).get('current_policy_number')):
            if number:
                index[policy_key(number)].add(policy['client_id'])

    # Conflicts anywhere in the same source policy chain disqualify that chain.
    source_emails = defaultdict(set)
    for row in rows:
        email = str(row.get('EMAILDES') or '').strip().casefold()
        if email:
            for number in (row.get('NPOLIZA'), row.get('NPOLORG')):
                if number:
                    source_emails[policy_key(number)].add(email)

    candidates = defaultdict(list)
    blocked = set()
    details = []
    for row in rows:
        email = str(row.get('EMAILDES') or '').strip().casefold()
        current = policy_key(row.get('NPOLIZA'))
        original = policy_key(row.get('NPOLORG'))
        ids = index[current] | index[original]
        record = dict(source_row=row['source_row'], policy=row.get('NPOLIZA'),
                      original_policy=row.get('NPOLORG'), email=email,
                      client_ids=sorted(ids), match='current' if index[current] else 'original')
        if not email:
            record['status'] = 'blank_source'
        elif not valid_email(email):
            record['status'] = 'invalid_email'
            blocked.update(ids)
        elif not ids:
            record['status'] = 'unmatched_policy'
        elif len(ids) != 1:
            record['status'] = 'ambiguous_client'
            blocked.update(ids)
        elif any(len(source_emails[key]) > 1 for key in (current, original) if key):
            record['status'] = 'conflicting_source_emails'
            blocked.update(ids)
        else:
            record['status'] = 'candidate'
            candidates[next(iter(ids))].append(record)
        details.append(record)

    changes = []
    for cid, records in candidates.items():
        emails = {r['email'] for r in records}
        if cid in blocked or len(emails) != 1:
            for record in records:
                record['status'] = 'conflicting_client_evidence'
            continue
        client = clients[cid]
        email = next(iter(emails))
        before = client.get('email')
        same = str(before or '').strip().casefold() == email
        for record in records:
            record['status'] = 'already_current' if same else 'update'
        if not same:
            changes.append(dict(client_id=cid, name=client['full_name'], before=before,
                                after=email, metadata_before=client.get('metadata') or {},
                                source_rows=[r['source_row'] for r in records],
                                policy_numbers=sorted({str(r['policy']) for r in records})))
    return dict(changes=changes, rows=details, summary=dict(
        source_rows=len(rows), row_statuses=dict(Counter(r['status'] for r in details)),
        clients_to_update=len(changes),
        emails_added=sum(not str(c['before'] or '').strip() for c in changes),
        emails_replaced=sum(bool(str(c['before'] or '').strip()) for c in changes),
        clients_already_current=len({cid for r in details if r['status']=='already_current' for cid in r['client_ids']}),
    ))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source_json', type=Path)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    source = json.loads(args.source_json.read_text())
    if hashlib.sha256(Path(source['source']).read_bytes()).hexdigest() != source['sha256']:
        raise RuntimeError('Source workbook changed after extraction')

    from database import AuditLog, Client, Policy, SessionLocal, engine
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    output = args.source_json.parent / stamp
    output.mkdir(parents=True, exist_ok=False)
    if args.apply:
        if engine.url.get_backend_name() != 'sqlite':
            raise RuntimeError('This controlled import requires a SQLite backup')
        backup_path = output / 'before.sqlite3'
        with sqlite3.connect(engine.url.database) as current, sqlite3.connect(backup_path) as backup:
            current.backup(backup)
        backup_path.chmod(0o600)

    with SessionLocal() as db:
        if args.apply:
            from sqlalchemy import text
            db.execute(text('BEGIN IMMEDIATE'))
        objects = {c.id:c for c in db.query(Client).all()}
        clients = {cid:dict(full_name=c.full_name, email=c.email, metadata=c.metadata_json) for cid,c in objects.items()}
        policies = [dict(policy_number=p.policy_number, client_id=p.client_id,
                         insurer_id=p.insurer_id, metadata=p.metadata_json)
                    for p in db.query(Policy).filter(Policy.insurer_id=='metlife')]
        report = build_plan(source['rows'], policies, clients)
        report.update(source=source['source'], sha256=source['sha256'], sheet=source['sheet'], applied=False)
        report_path = output / 'report.json'
        report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2))
        report_path.chmod(0o600)
        if args.apply:
            for change in report['changes']:
                client = objects[change['client_id']]
                client.email = change['after']
                client.metadata_json = {**(client.metadata_json or {}),
                    'email_source':'metlife_kc_workbook', 'email_source_file':Path(source['source']).name,
                    'email_source_sha256':source['sha256'], 'email_source_rows':change['source_rows'],
                    'email_imported_at':stamp}
                db.add(AuditLog(username='codex:user-authorized-import', module='clientes',
                    action='update_email_metlife_kc', entity_type='client', entity_id=client.id,
                    http_method='SCRIPT', endpoint='scripts/import_metlife_kc_emails.py',
                    status_code=200, outcome='success', changes_json={
                        'email':{'before':change['before'],'after':change['after']},
                        'source_file':Path(source['source']).name, 'sha256':source['sha256'],
                        'source_rows':change['source_rows'], 'batch':stamp}))
            db.commit()
            db.expire_all()
            assert all(db.get(Client,c['client_id']).email == c['after'] for c in report['changes'])
            assert db.query(AuditLog).filter(AuditLog.action=='update_email_metlife_kc',
                AuditLog.changes_json['batch'].as_string()==stamp).count() == len(report['changes'])
            report['applied'] = True
            report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2))
        print(json.dumps(dict(report=str(report_path.resolve()), applied=report['applied'], **report['summary']),ensure_ascii=False))


if __name__ == '__main__':
    main()
