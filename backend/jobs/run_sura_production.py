"""Daily production intake and delivery of current SURA renewals."""
import sys
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
import fcntl
import json

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jobs.run_sura_renewal_agent import ROOT, save
from jobs.run_sura_review import run_review
from jobs.register_sura_documents import run as register
from jobs.send_sura_registered_renewals import run as deliver


def run():
    ROOT.mkdir(parents=True, exist_ok=True)
    with (ROOT / 'production.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        now = datetime.now(ZoneInfo('America/Mexico_City'))
        day = now.date().isoformat()
        marker = ROOT / f'production-{day}.json'
        if marker.exists():
            print('Producción de hoy ya ejecutada; no se repite.')
            return
        result = run_review(now=now, root=ROOT, save=save, notify=False)
        if result:
            raise RuntimeError('La descarga SURA quedó incompleta; revisar el registro antes de continuar')
        folder = ROOT / 'review' / day
        state=json.loads((folder / 'state.json').read_text())
        if state.get('fatal') or state.get('status') != 'completed':
            raise RuntimeError('Inventario diario incompleto; no se inicia el envío')
        register(folder, True)
        deliver(True)
        save(marker, {'completed_at': datetime.now(ZoneInfo('America/Mexico_City')).isoformat()})


if __name__ == '__main__':
    run()
