from __future__ import annotations

import argparse
import fcntl
import json
import sys
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPOSITORY_ROOT = BACKEND_DIR.parent
sys.path.insert(0, str(BACKEND_DIR))
load_dotenv(BACKEND_DIR / '.env')

from services.automatic_mails import automation_config, local_now_for, schedule_matches, schedule_period_key
from services.renewal_portfolio_report import load_report, load_aarco_report, report_html, report_csv, deliver_report
from jobs.send_pending_report import read_state, write_state

AUTOMATION_ID = 'renewal_portfolio_weekly'


def run(*, dry_run: bool = False, aarco: bool = False, sura: bool = False) -> int:
    if aarco and sura:raise ValueError('Selecciona una sola aseguradora')
    from services import sura_renewal_report
    render_html = sura_renewal_report.report_html if sura else report_html
    render_csv = sura_renewal_report.report_csv if sura else report_csv
    deliver = sura_renewal_report.deliver_report if sura else deliver_report
    automation_id = "renewal_sura_weekly" if sura else "renewal_aarco_weekly" if aarco else AUTOMATION_ID
    config = automation_config(automation_id)
    now = local_now_for(automation_id)
    period = schedule_period_key(config, now)
    folder = REPOSITORY_ROOT / '.runtime' / ('renewal-sura-reports' if sura else 'renewal-aarco-reports' if aarco else 'renewal-portfolio-reports')
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / 'state.lock').open('a+') as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        state_file = folder / 'state.json'
        state = read_state(state_file)
        due = schedule_matches(config, now) and period not in state
        if not due and not dry_run:
            return 0
        report = sura_renewal_report.load_report(now.date()) if sura else load_aarco_report(now.date()) if aarco else load_report(now.date())
        if dry_run:
            (folder / 'preview.html').write_text(render_html(report))
            print(json.dumps({'due': due, 'now': now.isoformat(), 'recipients': config['recipients'], 'counts': report['counts'], 'count': report['count']}, ensure_ascii=False))
            return 0
        # Persist the exact report and claim the period before SMTP. An ambiguous
        # delivery is reviewed manually, never automatically sent a second time.
        (folder / f'{period}.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
        (folder / f'{period}.html').write_text(render_html(report))
        (folder / f'{period}.csv').write_bytes(render_csv(report))
        state[period] = {'status': 'sending', 'started_at': now.isoformat(), 'recipients': config['recipients'], 'counts': report['counts']}
        write_state(state_file, state)
        try:
            deliver(report, config)
        except Exception as exc:
            state[period].update(status='delivery_uncertain', error=str(exc))
            write_state(state_file, state)
            raise
        state[period].update(status='sent', sent_at=local_now_for(automation_id).isoformat())
        write_state(state_file, state)
        print(f"Informe de renovaciones enviado: {report['count']} pólizas, periodo {period}")
    return 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--aarco', action='store_true')
    parser.add_argument('--sura', action='store_true')
    args = parser.parse_args()
    raise SystemExit(run(dry_run=args.dry_run, aarco=args.aarco, sura=args.sura))
