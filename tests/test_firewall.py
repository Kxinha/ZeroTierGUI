import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication

from zerotiertray import system
from zerotiertray.config import Config
from zerotiertray.tray import ZeroTierTray
from zerotiertray.zt import ZeroTierMonitor


class FirewallStatusTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.commands = []
        self.jobs = patch.object(system, "run_async", side_effect=self.record)
        self.jobs.start()
        self.addCleanup(self.jobs.stop)
        self.monitor = ZeroTierMonitor(Config())
        self.monitor.installed = True
        self.tray = ZeroTierTray(self.monitor.cfg, self.monitor)
        self.tray.open_settings()
        self.dialog = self.tray.settings_dialog
        self.dialog.tabs.setCurrentIndex(3)
        self.addCleanup(self.dialog.close)

    def record(self, program, args, callback, *rest):
        if program == "firewall-cmd":
            self.commands.append((args, callback))

    def poll(self):
        for elapsed in (0, 21, 42, 300):
            with patch("time.monotonic", return_value=1000 + elapsed):
                self.monitor.changed.emit()
                self.tray.menu.aboutToShow.emit()
                self.tray.menu.aboutToHide.emit()
                self.app.processEvents()

    def test_polling_and_opening_the_ui_never_query_firewalld(self):
        self.poll()
        self.assertEqual([args for args, _ in self.commands], [])

    def answer(self, args, output="", code=0):
        self.assertEqual(len(self.commands), 1)
        actual, callback = self.commands.pop()
        self.assertEqual(actual, args)
        callback(code, output, "")

    def check_zone(self, default="public"):
        self.dialog.btn_fw_check.click()
        self.assertFalse(self.dialog.btn_fw_check.isEnabled())
        self.dialog.btn_fw_check.click()
        self.answer(["--get-default-zone"], default)
        self.answer(["--get-zones"], "home public")

    def test_explicit_check_uses_selected_zone_and_caches_until_another_click(self):
        self.check_zone()
        self.answer(["--zone=public", "--list-ports"], "9993/udp")
        self.assertTrue(self.monitor.firewall_open())
        self.assertTrue(self.dialog.btn_fw_close.isEnabled())
        self.assertFalse(self.dialog.btn_fw_open.isEnabled())
        self.dialog.fw_zone.setCurrentIndex(self.dialog.fw_zone.findData("home"))
        self.poll()
        self.assertFalse(self.dialog.btn_fw_close.isEnabled())
        self.assertEqual(self.commands, [])
        self.check_zone()
        self.answer(["--zone=home", "--list-ports"], "9993/tcp")
        self.assertTrue(self.dialog.btn_fw_open.isEnabled())
        self.assertFalse(self.dialog.btn_fw_close.isEnabled())
        self.poll()
        self.assertEqual(self.commands, [])

    def test_denial_waits_for_explicit_retry_and_changes_keep_the_privileged_helper(self):
        self.check_zone()
        self.answer(["--zone=public", "--list-ports"], code=1)
        self.poll()
        self.assertIsNone(self.monitor.firewall_open())
        self.assertIn("Could not read", self.dialog.lbl_fw.text())
        self.assertEqual(self.commands, [])
        self.check_zone()
        self.answer(["--zone=public", "--list-ports"])
        with patch.object(system.Privileged, "run", return_value=True) as privileged:
            self.dialog.btn_fw_open.click()
            privileged.assert_called_once_with(["firewall", "open", "public"])
        self.tray.priv.started.emit("firewall open public")
        self.assertIsNone(self.monitor.firewall_open())
        self.poll()
        self.assertEqual(self.commands, [])

    def test_failed_default_or_zone_lookup_stops_the_request(self):
        self.dialog.btn_fw_check.click()
        self.answer(["--get-default-zone"], code=127)
        self.poll()
        self.assertEqual(self.commands, [])
        self.dialog.btn_fw_check.click()
        self.answer(["--get-default-zone"], "public")
        self.answer(["--get-zones"], code=1)
        self.poll()
        self.assertEqual(self.commands, [])
        self.assertTrue(self.dialog.btn_fw_check.isEnabled())
