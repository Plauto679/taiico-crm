"""Local, redacted MetLife session timeline. Never log a page URL or form data."""
import json
import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2] / ".runtime" / "metlife-session"


def record(event, *, pid=None):
    if os.getenv("PYTEST_CURRENT_TEST"):
        return
    try:
        now = datetime.now(ZoneInfo("America/Mexico_City"))
        ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
        line = {"at": now.isoformat(timespec="seconds"), "event": event, "pid": pid or os.getpid()}
        path = ROOT / f"{now:%Y-%m}.jsonl"
        with open(path, "a", opener=lambda name, flags: os.open(name, flags, 0o600)) as out:
            out.write(json.dumps(line) + "\n")
    except (OSError, ValueError, KeyError):
        # Monitoring must never block the operational pipeline.
        pass
