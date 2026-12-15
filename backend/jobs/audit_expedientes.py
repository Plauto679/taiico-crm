"""Local launchd entry point. Mail requires the production scheduler flag."""
import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from services.expediente_audit import run

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--mail-from-date',help='Activate scheduled delivery from this ISO date')
    args = parser.parse_args()
    logging.getLogger('pypdf').setLevel(logging.CRITICAL)
    try:
        run()
        if args.mail_from_date:
            from services.expediente_mail import dispatch
            dispatch(args.mail_from_date)
    except Exception as exc:
        print('Error de auditoría:',type(exc).__name__, file=sys.stderr)
        sys.exit(1)
