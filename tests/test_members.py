import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication

from zerotiertray import roster, system
from zerotiertray.config import Config
from zerotiertray.tray import ZeroTierTray, member_line
from zerotiertray.zt import ZeroTierMonitor, mac_for

NWID = "d008c4e96089caa1"
ME = "1722444680"


def peer(addr, latency=12, path=True, role="LEAF"):
    paths = [{"active": True, "preferred": True, "address": "198.51.100.7/9993"}] if path else []
    return {"address": addr, "role": role, "latency": latency if path else -1,
            "paths": paths, "version": "1.16.2", "tunneled": False}


class NormaliseTest(unittest.TestCase):
    def test_v1_member(self):
        got = roster.normalise_v1([{
            "id": f"{NWID}-c0cbbae7e7", "nodeId": "c0cbbae7e7", "name": "box",
            "config": {"authorized": True, "ipAssignments": ["10.77.0.111"]},
            "lastSeen": 1797733000000, "clientVersion": "1.16.2", "hidden": False}])
        rec = got["c0cbbae7e7"]
        self.assertEqual(rec["name"], "box")
        self.assertEqual(rec["ips"], ["10.77.0.111"])
        self.assertEqual(rec["last_seen"], 1797733000.0)
        self.assertTrue(rec["authorized"])

    def test_v1_falls_back_to_id_and_lastonline(self):
        got = roster.normalise_v1([{"id": f"{NWID}-aaaaaaaaaa", "lastOnline": 5000,
                                    "config": {"authorized": False}}])
        self.assertEqual(got["aaaaaaaaaa"]["last_seen"], 5.0)
        self.assertFalse(got["aaaaaaaaaa"]["authorized"])

    def test_v2_member(self):
        got = roster.normalise_v2([{
            "deviceId": "99658c6d2c", "name": "phone", "status": "authorized",
            "ipv4Assignments": ["10.77.0.124"], "ipv6Assignments": ["fd00::1"],
            "lastSeenTime": "2026-12-19T12:00:00Z", "agentVersion": "1.16.2"}])
        rec = got["99658c6d2c"]
        self.assertEqual(rec["ips"], ["10.77.0.124", "fd00::1"])
        self.assertGreater(rec["last_seen"], 1.7e9)

    def test_v2_zero_date_is_never(self):
        got = roster.normalise_v2([{"deviceId": "99658c6d2c",
                                    "lastSeenTime": "0001-01-01T00:00:00Z"}])
        self.assertEqual(got["99658c6d2c"]["last_seen"], 0.0)

    def test_controller_member(self):
        rec = roster.normalise_controller({
            "address": "c0cbbae7e7", "authorized": True, "name": "node-b",
            "ipAssignments": ["10.77.0.111"], "vMajor": 1, "vMinor": 16, "vRev": 2})
        self.assertEqual(rec["version"], "1.16.2")
        self.assertEqual(rec["name"], "node-b")

    def test_garbage_is_ignored(self):
        self.assertEqual(roster.normalise_v1("nope"), {})
        self.assertEqual(roster.normalise_v2([1, None, {"deviceId": "x"}]), {})
        self.assertIsNone(roster.normalise_controller([]))

    def test_fmt_ago(self):
        self.assertEqual(roster.fmt_ago(0), "")
        self.assertEqual(roster.fmt_ago(1000, 1030), "just now")
        self.assertEqual(roster.fmt_ago(1000, 1000 + 600), "10 min ago")
        self.assertEqual(roster.fmt_ago(1000, 1000 + 3 * 3600), "3 h ago")


class TokenFileTest(unittest.TestCase):
    def test_written_private_and_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "central-token"
            with patch.object(roster, "CENTRAL_TOKEN_FILE", path):
                self.assertTrue(roster.write_central_token("  abc  "))
                self.assertEqual(roster.read_central_token(), "abc")
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                roster.write_central_token("")
                self.assertFalse(path.exists())
                self.assertEqual(roster.read_central_token(), "")


class MembersTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.jobs = patch.object(system, "run_async")
        self.jobs.start()
        self.addCleanup(self.jobs.stop)
        self.monitor = m = ZeroTierMonitor(Config())
        m.status = {"address": ME, "online": True}
        m.running = True
        m.networks = [{"nwid": NWID, "name": "lab", "status": "OK",
                       "portDeviceName": "zt0", "assignedAddresses": ["10.77.0.130/24"]}]

    def members(self):
        return {x["address"]: x for x in self.monitor.members_of(self.monitor.networks[0])}

    def settle(self):
        self.monitor._members = {}
        return self.members()

    def test_no_peers_no_roster_is_empty(self):
        self.assertEqual(self.settle(), {})

    def test_peer_with_path_is_online(self):
        self.monitor.peers = [peer("c0cbbae7e7")]
        got = self.settle()["c0cbbae7e7"]
        self.assertTrue(got["online"] and got["reachable"])
        self.assertEqual(got["source"], "peer")

    def test_listed_peer_without_path_is_online_relayed(self):
        self.monitor.peers = [peer("c0cbbae7e7", path=False)]
        got = self.settle()["c0cbbae7e7"]
        self.assertTrue(got["online"])
        self.assertFalse(got["reachable"])
        self.assertIn("online", member_line(got))

    def test_roots_self_and_controller_hidden(self):
        self.monitor.peers = [peer("778cde7190", role="PLANET"), peer(ME), peer("d008c4e960")]
        self.assertEqual(self.settle(), {})

    def test_central_roster_lists_everyone(self):
        now = time.time()
        m = self.monitor
        m.peers = [peer("c0cbbae7e7")]
        m._roster[NWID] = {
            "c0cbbae7e7": roster._record("c0cbbae7e7", name="b", ips=["10.77.0.111"], last_seen=now),
            "aaaaaaaaaa": roster._record("aaaaaaaaaa", name="laptop", ips=["10.77.0.50"],
                                         last_seen=now - 7200),
            "bbbbbbbbbb": roster._record("bbbbbbbbbb", name="phone", ips=["10.77.0.51"],
                                         last_seen=now - 30),
            "cccccccccc": roster._record("cccccccccc", authorized=False, last_seen=now),
            "dddddddddd": roster._record("dddddddddd", hidden=True, last_seen=now),
            ME: roster._record(ME, name="me", last_seen=now),
        }
        m.roster_source[NWID] = "central"
        got = self.settle()
        self.assertEqual(set(got), {"c0cbbae7e7", "aaaaaaaaaa", "bbbbbbbbbb"})
        self.assertEqual(got["c0cbbae7e7"]["name"], "b")
        self.assertTrue(got["bbbbbbbbbb"]["online"])
        self.assertFalse(got["bbbbbbbbbb"]["reachable"])
        self.assertFalse(got["aaaaaaaaaa"]["online"])
        self.assertEqual(got["aaaaaaaaaa"]["ip"], "10.77.0.50")
        self.assertIn("offline, seen 2 h ago", member_line(got["aaaaaaaaaa"]))
        self.assertEqual(m.member_count(), 2)
        order = [x["address"] for x in m.members_of(m.networks[0])]
        self.assertEqual(order[-1], "aaaaaaaaaa")          # offline last

    def test_controller_roster_online_follows_peers(self):
        m = self.monitor
        m.status["address"] = "d008c4e960"                  # we are the controller
        m.peers = [peer("c0cbbae7e7", path=False)]
        m._roster[NWID] = {
            "c0cbbae7e7": roster._record("c0cbbae7e7", name="b"),
            "99658c6d2c": roster._record("99658c6d2c", name="c"),
        }
        m.roster_source[NWID] = "controller"
        got = self.settle()
        self.assertTrue(got["c0cbbae7e7"]["online"])
        self.assertFalse(got["99658c6d2c"]["online"])

    def test_member_that_went_quiet_is_remembered_then_forgotten(self):
        m = self.monitor
        m.peers = [peer("c0cbbae7e7")]
        m._neigh = {mac_for(NWID, "c0cbbae7e7"): "10.77.0.111"}
        m._ip_cache.update(m._neigh)
        t0 = 1_800_000_000.0
        with patch("time.time", return_value=t0):
            self.assertTrue(self.settle()["c0cbbae7e7"]["online"])
        m.peers, m._neigh = [], {}                          # peer aged out, ARP expired
        with patch("time.time", return_value=t0 + 600):
            got = self.settle()["c0cbbae7e7"]
            self.assertFalse(got["online"])
            self.assertEqual(got["ip"], "10.77.0.111")      # kept from the cache
            self.assertIn("offline, seen 10 min ago", member_line(got))
        with patch("time.time", return_value=t0 + 2 * 3600):
            self.assertEqual(self.settle(), {})

    def test_two_networks_need_a_mac_match(self):
        m = self.monitor
        m.networks.append({"nwid": "abcdef0123456789", "status": "OK", "portDeviceName": "zt1"})
        m.peers = [peer("c0cbbae7e7"), peer("99658c6d2c")]
        m._neigh = {mac_for(NWID, "c0cbbae7e7"): "10.77.0.111"}
        self.assertEqual(set(self.settle()), {"c0cbbae7e7"})

    def test_ping_listed_targets_online_members_without_path(self):
        now = time.time()
        m = self.monitor
        m.peers = [peer("c0cbbae7e7")]
        m._roster[NWID] = {
            "c0cbbae7e7": roster._record("c0cbbae7e7", ips=["10.77.0.111"], last_seen=now),
            "bbbbbbbbbb": roster._record("bbbbbbbbbb", ips=["10.77.0.51", "fd00::5"], last_seen=now),
            "aaaaaaaaaa": roster._record("aaaaaaaaaa", ips=["10.77.0.50"], last_seen=now - 7200),
        }
        m.roster_source[NWID] = "central"
        self.settle()
        with patch.object(m.scanner, "start", return_value=True) as start:
            m._ping_listed(NWID)
        start.assert_called_once()
        self.assertEqual(start.call_args[0][1], {"zt0": ["10.77.0.51"]})


class MenuTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_menu_and_settings_show_names(self):
        with patch.object(system, "run_async"):
            m = ZeroTierMonitor(Config())
            m.status = {"address": ME, "online": True}
            m.running = m.installed = m.api_ok = True
            m.api.token = "test"
            m.networks = [{"nwid": NWID, "name": "lab", "status": "OK",
                           "portDeviceName": "zt0", "assignedAddresses": ["10.77.0.130/24"]}]
            m._roster[NWID] = {"bbbbbbbbbb": roster._record(
                "bbbbbbbbbb", name="phone", ips=["10.77.0.51"], last_seen=time.time())}
            m.roster_source[NWID] = "central"
            m._settle()
            tray = ZeroTierTray(m.cfg, m)
            tray.rebuild_menu()
            texts = []

            def walk(menu):
                for act in menu.actions():
                    texts.append(act.text())
                    if act.menu():
                        walk(act.menu())
            walk(tray.menu)
            self.assertTrue(any(t.startswith("Members (1 of 1 online)") for t in texts), texts)
            self.assertTrue(any("phone" in t and "10.77.0.51" in t for t in texts), texts)

            tray.open_settings()
            dlg = tray.settings_dialog
            dlg._refresh_live()
            table = dlg.member_table
            self.assertEqual(table.rowCount(), 1)
            self.assertEqual(table.item(0, 0).text(), "phone")
            self.assertEqual(table.item(0, 3).text(), "online")
            dlg.close()


if __name__ == "__main__":
    unittest.main()
