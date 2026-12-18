"""macOS LaunchAgent. No portal requests, cookie access, login or keep-alive."""
from datetime import datetime, timedelta, timezone
from collections import Counter
import fcntl
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
if __name__ == "__main__":
    load_dotenv(BACKEND / ".env", override=True)

from adapters import metlife_gmm_portal as portal
from services.metlife_session_events import ROOT, record

TRUST = re.compile(
    r"^(?:Recordar este (?:dispositivo|navegador|equipo)|Confiar en este (?:dispositivo|navegador|equipo)|"
    r"(?:Trust|Remember) this (?:device|browser))(?: (?:por|durante|for) \d{1,3} (?:días|days))?[.]?$", re.I
)


def profile_pid(profile):
    rows = subprocess.check_output(["/bin/ps", "-axo", "pid=,command="], text=True)
    for row in rows.splitlines():
        fields = row.split(None, 1)
        if len(fields) != 2:
            continue
        pid, command = fields
        if (command.startswith(str(portal.DEFAULT_CHROME_PATH) + " ")
                and f" --user-data-dir={profile} " in command + " "
                and f" --remote-debugging-port={portal.chrome_cdp_port()} " in command + " "):
            return int(pid)
    return None


def tab_state():
    with urllib.request.urlopen(portal.chrome_cdp_url() + "/json/list", timeout=2) as response:
        pages = [p for p in json.load(response) if p.get("type") == "page"]
    # An abandoned SSO tab must not shadow a newer working client tab.
    if any(p.get("url", "").startswith("https://agentes.metlife.mx/app/") for p in pages):
        return "portal_tab"
    sso = [p for p in pages if p.get("url", "").startswith("https://federate.sso.metlife.com/")]
    if any("método de autenticación" in p.get("title", "").lower() for p in sso):
        return "verification_selection"
    if any("caducada" in p.get("title", "").lower() for p in sso):
        return "expired_page"
    if sso:
        return "sso_tab"
    return "no_session_evidence"


def trust_option(page):
    if not page.url.startswith("https://federate.sso.metlife.com/"):
        return "outside_sso"
    box = page.get_by_role("checkbox", name=TRUST)
    if box.count() != 1 or not box.is_visible() or not box.is_enabled():
        return "trust_option_not_visible"
    if not box.is_checked():
        box.check(timeout=1500)
    return "trust_option_checked" if box.is_checked() else "trust_option_unconfirmed"


def inspect_paused_form():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser = pw.chromium.connect_over_cdp(portal.chrome_cdp_url(), timeout=3000)
        candidates = [p for p in browser.contexts[0].pages
                      if p.url.startswith("https://federate.sso.metlife.com/")
                      and p.locator("#passcode").is_visible()
                      and p.evaluate("document.visibilityState === 'visible'")]
        if len(candidates) == 1:
            return trust_option(candidates[0])
        return "awaiting_visible_code_form"


def paused():
    path = os.getenv("RENEWAL_AGENT_AUTOMATION_STATE_FILE") or BACKEND.parent / ".runtime/renewal-agent-state.json"
    return read(Path(path).expanduser()).get("status") == "waiting_for_operator"


def read(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def check(previous):
    profile = portal.stable_chrome_profile_dir()
    pid = profile_pid(profile)
    ready = portal.chrome_server_ready()
    state = {"browser_pid": pid, "checked_at": int(time.time())}
    if previous.get("browser_pid") and previous["browser_pid"] != pid:
        record("chrome_process_changed" if pid else "chrome_missing", pid=previous["browser_pid"])
    if ready and pid:
        state["browser"] = "available"
        state["page"] = tab_state()
    elif ready or pid or (profile / "SingletonLock").exists():
        state["browser"] = "profile_or_port_busy"
        return state
    else:
        state["browser"] = "absent"
    waiting = paused()
    if ready and not waiting:
        return state
    profile.mkdir(parents=True, exist_ok=True)
    with (profile / ".taiico-portal-operation.lock").open("a+") as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            state["action"] = "deferred_busy"
            return state
        if not ready:
            # The adapter serializes starts and enforces its own launch cooldown.
            if not portal.chrome_server_ready() and not profile_pid(profile):
                portal.ensure_persistent_chrome(profile, idle_start=not waiting)
                state.update(browser="available", browser_pid=profile_pid(profile), action="reopened")
        elif waiting and paused():
            state["trust"] = inspect_paused_form()
    return state


def boot_time():
    raw = subprocess.check_output(["/usr/sbin/sysctl", "-n", "kern.boottime"], text=True)
    return int(re.search(r"sec = (\d+)", raw).group(1))


def report():
    """Local history only. An observation interval is not a session lifetime."""
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    events = []
    for path in sorted(ROOT.glob("????-??.jsonl"))[-2:]:
        for line in path.read_text().splitlines():
            try:
                item = json.loads(line)
                if datetime.fromisoformat(item["at"]) >= since:
                    events.append(item)
            except (ValueError, KeyError):
                continue
    print("Últimas 24 horas")
    for name, count in Counter(e["event"] for e in events).items():
        times = [e["at"] for e in events if e["event"] == name]
        print(name, count, min(times), max(times))
    print("Estado del supervisor", read(ROOT / "status.json"))
    return 0


def main():
    os.umask(0o077)
    ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = ROOT / "status.json"
    previous = read(path)
    try:
        boot = boot_time()
        if previous.get("boot") and previous["boot"] != boot:
            record("mac_reboot")
        state = check(previous)
        state["boot"] = boot
    except Exception as exc:
        state = {**previous, "checked_at": int(time.time()), "action": "check_failed",
                 "error": type(exc).__name__}
    for key in ("browser", "page", "action", "trust"):
        if state.get(key) and state[key] != previous.get(key):
            record(state[key], pid=state.get("browser_pid"))
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(state) + "\n")
    temp.replace(path)
    return int("error" in state)


if __name__ == "__main__":
    raise SystemExit(report() if sys.argv[1:] == ["--report"] else main())
