"""Read-only pilot audit. Emit aggregate coverage, never names, addresses or credentials."""
from collections import Counter
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from database import SessionLocal, Client, UserMailConfiguration, Policy, func
from services import auth, whatsapp_channel
from services.contact_scope import eligible, portfolio_index, DIRECT_CODES
from services.contact_history import phone, collection_events
from services.collection_follow_ups import events_query


def report(db):
    profile = auth.AccessProfile('audit', 'admin', auth.PROMOTORIAS, '', (),
                                 {'contacto': 'lectura', 'clientes': 'lectura'})
    allowed = eligible(db, profile)
    contacts = {v['client_id']: v for v in allowed.values()}
    directory = db.query(Client.email, Client.phone).all()
    phones = Counter(phone(p) for _, p in directory if phone(p))
    emails = Counter(e.strip().casefold() for e, _ in directory if e and e.strip())
    mailboxes = db.query(UserMailConfiguration.username, UserMailConfiguration.email_address,
                         UserMailConfiguration.last_verified_at).all()
    channel = whatsapp_channel.channel_status()
    try:
        users = auth._read_user_directory(auth._read_users_snapshot())[1].values()
        access = Counter(p.permission_for('contacto') for p in users if p.is_admin)
    except (OSError, ValueError):
        access = None
    return {
        'insurers': dict(db.query(Policy.insurer_id, func.count()).group_by(Policy.insurer_id).all()),
        'pilot_codes': sorted(DIRECT_CODES),
        'delivery_exception_excluded': sum(code == '16190' for _, code, _ in portfolio_index().values()),
        'eligible_policies': Counter(i['branch'] for i in allowed.values()),
        'eligible_clients': len(contacts),
        'with_phone': sum(bool(phone(c['phone'])) for c in contacts.values()),
        'with_email': sum('@' in c['email'] for c in contacts.values()),
        'shared_phones_directory': sum(count > 1 for count in phones.values()),
        'shared_email_fields_directory': sum(count > 1 for count in emails.values()),
        'collection_total': events_query(db).count(),
        'collection_visible': sum(1 for _ in collection_events(db, allowed)),
        'admin_snapshot': access,
        'mail_configurations': len(mailboxes),
        'smtp_verified': sum(bool(t) for _, _, t in mailboxes),
        'login_matches_mailbox': sum(u.casefold()==e.casefold() for u,e,_ in mailboxes),
        'whatsapp_ready': channel['ready'],
        'whatsapp_test_mode': channel['test_mode'],
    }


if __name__ == '__main__':
    with SessionLocal() as session:
        print(json.dumps(report(session), indent=2))
