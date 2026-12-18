import fcntl
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from jobs import watch_metlife_chrome as watcher


class WatchTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.profile = Path(temp.name)
        for obj, attr, value in (
            (watcher.portal, "stable_chrome_profile_dir", self.profile),
            (watcher.portal, "chrome_server_ready", True),
            (watcher.portal, "ensure_persistent_chrome", None),
            (watcher, "profile_pid", 152),
            (watcher, "paused", False),
            (watcher, "tab_state", "portal_tab"),
            (watcher, "inspect_paused_form", "trust_option_checked"),
            (watcher, "record", None),
        ):
            p = patch.object(obj, attr, return_value=value)
            setattr(self, attr, p.start())
            self.addCleanup(p.stop)

    def test_running_batch_is_passive(self):
        self.assertEqual(watcher.check({"browser_pid":152})["page"], "portal_tab")
        self.ensure_persistent_chrome.assert_not_called()
        self.inspect_paused_form.assert_not_called()
        self.record.assert_not_called()

    def test_missing_browser_starts_idle_without_login(self):
        self.chrome_server_ready.return_value = False
        self.profile_pid.side_effect = [None, None, 153]
        self.assertEqual(watcher.check({"browser_pid":152})["browser_pid"], 153)
        self.record.assert_called_once_with("chrome_missing", pid=152)
        self.ensure_persistent_chrome.assert_called_once_with(self.profile, idle_start=True)

    def test_busy_port_or_profile_never_opens_duplicate(self):
        for ready, pid in [(False, 152), (True, None)]:
            self.chrome_server_ready.return_value = ready
            self.profile_pid.return_value = pid
            self.assertEqual(watcher.check({})["browser"], "profile_or_port_busy")
        self.ensure_persistent_chrome.assert_not_called()

    def test_locked_profile_is_never_modified(self):
        self.paused.return_value = True
        with (self.profile / ".taiico-portal-operation.lock").open("a+") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            self.assertEqual(watcher.check({})["action"], "deferred_busy")
        self.inspect_paused_form.assert_not_called()

    def test_paused_login_may_inspect_trust_option(self):
        self.paused.return_value = True
        self.assertEqual(watcher.check({})["trust"], "trust_option_checked")
        self.inspect_paused_form.assert_called_once()

    def test_visible_official_option_only(self):
        page = MagicMock()
        page.url = "https://federate.sso.metlife.com.example.org/"
        self.assertEqual(watcher.trust_option(page), "outside_sso")
        page.get_by_role.assert_not_called()
        page.url = "https://federate.sso.metlife.com/"
        box = page.get_by_role.return_value
        box.count.return_value = 1
        box.is_checked.side_effect = [False, True]
        self.assertEqual(watcher.trust_option(page), "trust_option_checked")
        box.check.assert_called_once()
        for label in ["Acepto términos", "Recordar contraseña", "Mantener sesión iniciada"]:
            self.assertFalse(watcher.TRUST.fullmatch(label))
        for label in ["Recordar este dispositivo", "Confiar en este equipo durante 30 días", "Remember this browser"]:
            self.assertTrue(watcher.TRUST.fullmatch(label))
