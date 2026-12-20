"""The settings window: everything the tray can do, without touching a terminal."""

from __future__ import annotations

import getpass

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import autostart, icons, roster, update_ui, updates, zt
from . import __version__
from .config import APP_NAME

def _scroll(inner: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QScrollArea.NoFrame)
    area.setWidget(inner)
    return area


def _hint(text: str) -> QLabel:
    lab = QLabel(text)
    lab.setWordWrap(True)
    lab.setStyleSheet("color: palette(mid);")
    return lab


class SettingsDialog(QDialog):
    applied = Signal()

    def __init__(self, cfg, monitor, priv, checker, parent=None) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self.monitor = monitor
        self.priv = priv
        self.updates = checker
        self.setWindowTitle(f"{APP_NAME} settings")
        self.setWindowIcon(icons.app_icon())
        self.resize(880, 720)

        self.tabs = tabs = QTabWidget(self)
        tabs.addTab(self._build_networks(), "Networks")
        self.members_tab = self._build_members()
        tabs.addTab(self.members_tab, "Members")
        tabs.addTab(self._build_behaviour(), "Behaviour")
        self.service_tab = self._build_service()
        tabs.addTab(self.service_tab, "Service")
        tabs.currentChanged.connect(lambda _i: self._refresh_live())

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Apply |
            QDialogButtonBox.Cancel | QDialogButtonBox.RestoreDefaults)
        buttons.accepted.connect(self._ok)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.Apply).clicked.connect(self._apply)
        buttons.button(QDialogButtonBox.RestoreDefaults).clicked.connect(self._restore)

        root = QVBoxLayout(self)
        root.addWidget(tabs)
        root.addWidget(buttons)

        monitor.fw.changed.connect(self._sync_zones)
        monitor.changed.connect(self._refresh_live)
        monitor.scanner.finished.connect(self._scan_done)
        self._table_rows: dict[int, list] = {}
        self.load_from_config()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._refresh_live()

    def _build_networks(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)

        join = QGroupBox("Join a network")
        jform = QHBoxLayout(join)
        self.join_edit = QLineEdit()
        self.join_edit.setPlaceholderText("16 hexadecimal characters, e.g. 08752e18b160f353")
        self.join_edit.setMaxLength(19)
        self.join_edit.returnPressed.connect(self._do_join)
        jform.addWidget(self.join_edit, 1)
        self.join_button = QPushButton("Join")
        self.join_button.clicked.connect(self._do_join)
        jform.addWidget(self.join_button)
        lay.addWidget(join)

        self.net_table = QTableWidget(0, 6)
        self.net_table.setHorizontalHeaderLabels(
            ["Name", "Network ID", "Status", "Address", "Interface", "Type"])
        _tidy_table(self.net_table)
        self.net_table.itemSelectionChanged.connect(self._sync_net_buttons)
        lay.addWidget(self.net_table, 1)

        row = QHBoxLayout()
        self.leave_button = QPushButton("Leave the selected network")
        self.leave_button.clicked.connect(self._do_leave)
        row.addWidget(self.leave_button)
        self.copy_nwid_button = QPushButton("Copy its ID")
        self.copy_nwid_button.clicked.connect(self._copy_nwid)
        row.addWidget(self.copy_nwid_button)
        row.addStretch(1)
        lay.addLayout(row)

        flags = QGroupBox("Settings for the selected network")
        fform = QVBoxLayout(flags)
        self._flag_boxes: dict[str, QCheckBox] = {}
        for key, label, tip in zt.NETWORK_FLAGS:
            box = QCheckBox(label)
            box.setToolTip(tip)
            box.clicked.connect(lambda checked, k=key: self._do_flag(k, checked))
            self._flag_boxes[key] = box
            fform.addWidget(box)
        fform.addWidget(_hint(
            "These are the same switches as zerotier-cli set <network> allowX=. "
            "They take effect immediately - there is nothing to apply."))
        lay.addWidget(flags)
        return page

    def _selected_network(self) -> dict | None:
        rows = {i.row() for i in self.net_table.selectedIndexes()}
        if not rows:
            return None
        nets = self.monitor.networks
        row = sorted(rows)[0]
        return nets[row] if 0 <= row < len(nets) else None

    def _sync_net_buttons(self) -> None:
        net = self._selected_network()
        for button in (self.leave_button, self.copy_nwid_button):
            button.setEnabled(net is not None)
        for key, box in self._flag_boxes.items():
            box.setEnabled(net is not None)
            box.blockSignals(True)
            box.setChecked(bool(net.get(key, False)) if net else False)
            box.blockSignals(False)

    def _do_join(self) -> None:
        nwid = self.join_edit.text().strip().lower().replace(" ", "")
        if not zt.valid_nwid(nwid):
            self._warn("That is not a network ID",
                       "A ZeroTier network ID is exactly 16 hexadecimal "
                       "characters, like 08752e18b160f353.")
            return

        def done(ok: bool, err: str) -> None:
            if ok:
                self.join_edit.clear()
                self._refresh_live()
            else:
                self._warn("Could not join", err)

        self.monitor.join(nwid, done)

    def _do_leave(self) -> None:
        net = self._selected_network()
        if not net:
            return
        name = net.get("name") or net.get("nwid")
        if self.cfg.get("confirm_leave", True) and QMessageBox.question(
                self, APP_NAME,
                f"Leave \"{name}\"?\n\nThe interface and its address go away.") \
                != QMessageBox.Yes:
            return

        def done(ok: bool, err: str) -> None:
            if ok:
                self._refresh_live()
            else:
                self._warn("Could not leave", err)

        self.monitor.leave(net.get("nwid", ""), done)

    def _copy_nwid(self) -> None:
        net = self._selected_network()
        if net:
            from PySide6.QtWidgets import QApplication
            QApplication.clipboard().setText(net.get("nwid", ""))

    def _do_flag(self, key: str, checked: bool) -> None:
        net = self._selected_network()
        if not net:
            return

        def done(ok: bool, err: str) -> None:
            if not ok:
                self._warn("Could not change that setting", err)
            self._refresh_live()

        self.monitor.set_flag(net.get("nwid", ""), key, checked, done)

    # --------------------------------------------------------------- members
    def _build_members(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.addWidget(_hint(
            "Everyone on your networks. zerotier-one itself only knows the members "
            "it has exchanged packets with, so the tray pings your own subnet now "
            "and then to meet the others. For the complete list - names, and who "
            "is online even without a path to you - add a ZeroTier Central API "
            "token below. Networks this machine is the controller of are listed "
            "in full without one."))

        self.member_table = QTableWidget(0, 9)
        self.member_table.setHorizontalHeaderLabels(
            ["Name", "Address", "Node", "Status", "Latency", "Path", "Version",
             "Endpoint", "Network"])
        _tidy_table(self.member_table)
        lay.addWidget(self.member_table, 1)

        row = QHBoxLayout()
        self.scan_button = QPushButton("Scan the subnet for members")
        self.scan_button.clicked.connect(self._do_scan)
        row.addWidget(self.scan_button)
        self.show_roots = QCheckBox("Also list ZeroTier's own roots and controllers")
        row.addWidget(self.show_roots)
        row.addStretch(1)
        lay.addLayout(row)

        self.resolve_ips = QCheckBox(
            "Look up member addresses in the neighbour table")
        lay.addWidget(self.resolve_ips)

        disc_row = QHBoxLayout()
        self.auto_discover = QCheckBox("Ping my own subnets every")
        disc_row.addWidget(self.auto_discover)
        self.auto_discover_minutes = QSpinBox()
        self.auto_discover_minutes.setRange(1, 120)
        self.auto_discover_minutes.setSuffix(" min")
        disc_row.addWidget(self.auto_discover_minutes)
        disc_row.addWidget(QLabel("so online members show up"))
        disc_row.addStretch(1)
        lay.addLayout(disc_row)
        self.auto_discover.toggled.connect(self.auto_discover_minutes.setEnabled)

        central = QGroupBox("ZeroTier Central (the full member list)")
        cl = QVBoxLayout(central)
        cl.addWidget(_hint(
            "Create an API token at my.zerotier.com, on the Account page, or "
            "an API key for the new central.zerotier.com, and "
            "paste it here. It only reads the member lists of the networks you "
            "have joined, and is kept in its own file readable only by you."))
        trow = QHBoxLayout()
        self.central_token = QLineEdit()
        self.central_token.setEchoMode(QLineEdit.Password)
        self.central_token.setPlaceholderText("API token")
        trow.addWidget(self.central_token, 1)
        self.btn_central_save = QPushButton("Save token")
        self.btn_central_save.clicked.connect(self._save_central)
        trow.addWidget(self.btn_central_save)
        self.btn_central_clear = QPushButton("Remove")
        self.btn_central_clear.clicked.connect(self._clear_central)
        trow.addWidget(self.btn_central_clear)
        cl.addLayout(trow)
        self.lbl_central = QLabel()
        self.lbl_central.setWordWrap(True)
        cl.addWidget(self.lbl_central)
        lay.addWidget(central)

        limit_row = QHBoxLayout()
        limit_row.addWidget(QLabel("Members to list in the tray menu"))
        self.member_limit = QSpinBox()
        self.member_limit.setRange(1, 200)
        limit_row.addWidget(self.member_limit)
        limit_row.addStretch(1)
        lay.addLayout(limit_row)
        return page

    def _save_central(self) -> None:
        token = self.central_token.text().strip()
        if not token:
            return
        if not roster.write_central_token(token):
            self._warn("Could not save the token",
                       f"Writing {roster.CENTRAL_TOKEN_FILE} failed.")
            return
        self.central_token.clear()
        self.monitor.reload_central()
        self.monitor.poll_roster()
        self._sync_central()

    def _clear_central(self) -> None:
        roster.write_central_token("")
        self.monitor.reload_central()
        self.monitor.poll_roster()
        self._sync_central()

    def _sync_central(self) -> None:
        mon = self.monitor
        self.btn_central_clear.setEnabled(mon.central.ready)
        if not mon.central.ready:
            self.lbl_central.setText("No token saved.")
            return
        lines = []
        for net in mon.networks:
            nwid = net.get("nwid", "")
            label = net.get("name") or nwid
            if mon.roster_source.get(nwid) == "controller":
                lines.append(f"{label}: this machine is its controller.")
            elif nwid in mon.roster_error:
                lines.append(f"{label}: {mon.roster_error[nwid]}")
            elif mon.roster_source.get(nwid) == "central":
                n = mon.listed_count(nwid)
                api = "new API" if mon.central.flavour == "v2" else "legacy API"
                lines.append(f"{label}: {n} other members listed by ZeroTier Central ({api}).")
            else:
                lines.append(f"{label}: asking ZeroTier Central...")
        self.lbl_central.setText("Token saved. " + (" ".join(lines) if lines else
                                                    "Join a network to use it."))

    def _do_scan(self) -> None:
        nets = [n for n in self.monitor.networks if n.get("assignedAddresses")]
        if not nets:
            self._warn("Nothing to scan",
                       "No joined network has given this machine an address yet.")
            return
        self.monitor.scanner.start(nets)
        self._sync_scan_button()

    def _scan_done(self, _probed: int, _label: str) -> None:
        self._sync_scan_button()
        self._refresh_live()

    def _sync_scan_button(self) -> None:
        busy = self.monitor.scanner.busy
        self.scan_button.setEnabled(not busy)
        self.scan_button.setText("Scanning..." if busy else "Scan the subnet for members")

    # ------------------------------------------------------------- behaviour
    def _build_behaviour(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)

        tray_box = QGroupBox("The tray icon")
        form = QFormLayout(tray_box)
        self.click_action = QComboBox()
        self.click_action.addItem("Open the menu", "menu")
        self.click_action.addItem("Open settings", "settings")
        self.click_action.addItem("Start or stop the service", "toggle")
        self.click_action.addItem("Do nothing", "nothing")
        self.click_action.setToolTip(
            "On Wayland a program cannot pop a menu up by the icon on its own, so "
            "\"Open the menu\" opens this window there; right click always "
            "shows the menu.")
        form.addRow("Left click", self.click_action)

        self.show_addresses = QCheckBox(
            "Show my addresses at the top of the menu")
        self.show_addresses.setToolTip(
            "The ZeroTier address and the public address, each one click to "
            "copy, plus a submenu with every address this machine answers on.")
        form.addRow("", self.show_addresses)
        self.tooltip_details = QCheckBox("Put the whole status in the tooltip")
        form.addRow("", self.tooltip_details)
        self.tray_autostart = QCheckBox("Start this tray when I log in")
        form.addRow("", self.tray_autostart)
        self.start_service_with_tray = QCheckBox(
            "Start the ZeroTier service when this tray starts")
        self.start_service_with_tray.setToolTip(
            "Asks for a password each time. Enabling the unit at boot, on the "
            "Service tab, does the same thing without one.")
        form.addRow("", self.start_service_with_tray)
        lay.addWidget(tray_box)

        confirm = QGroupBox("Ask before")
        cform = QVBoxLayout(confirm)
        self.confirm_stop = QCheckBox("Stopping the service")
        cform.addWidget(self.confirm_stop)
        self.confirm_leave = QCheckBox("Leaving a network")
        cform.addWidget(self.confirm_leave)
        lay.addWidget(confirm)

        notif = QGroupBox("Notifications")
        nform = QVBoxLayout(notif)
        self.notifications_enabled = QCheckBox("Show notifications at all")
        self.notifications_enabled.toggled.connect(self._sync_notif_enabled)
        nform.addWidget(self.notifications_enabled)
        self.notify_on_service = QCheckBox("The service started, stopped or failed")
        nform.addWidget(self.notify_on_service)
        self.notify_on_network = QCheckBox("A network came up or went down")
        nform.addWidget(self.notify_on_network)
        self.notify_on_member = QCheckBox("Someone joined or left a network")
        nform.addWidget(self.notify_on_member)
        self.notify_on_denied = QCheckBox("A controller refused this machine")
        nform.addWidget(self.notify_on_denied)
        lay.addWidget(notif)

        poll = QGroupBox("How often to look")
        pform = QFormLayout(poll)
        self.status_poll = QSpinBox()
        self.status_poll.setRange(500, 60000)
        self.status_poll.setSingleStep(500)
        self.status_poll.setSuffix(" ms")
        pform.addRow("Status and networks", self.status_poll)
        self.peer_poll = QSpinBox()
        self.peer_poll.setRange(1000, 120000)
        self.peer_poll.setSingleStep(500)
        self.peer_poll.setSuffix(" ms")
        pform.addRow("Members", self.peer_poll)
        self.service_poll = QSpinBox()
        self.service_poll.setRange(1000, 120000)
        self.service_poll.setSingleStep(500)
        self.service_poll.setSuffix(" ms")
        pform.addRow("The systemd unit", self.service_poll)
        lay.addWidget(poll)

        lay.addStretch(1)
        return _scroll(page)

    def _sync_notif_enabled(self) -> None:
        on = self.notifications_enabled.isChecked()
        for box in (self.notify_on_service, self.notify_on_network,
                    self.notify_on_member, self.notify_on_denied):
            box.setEnabled(on)

    # --------------------------------------------------------------- service
    def _build_service(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)

        node = QGroupBox("This node")
        nform = QFormLayout(node)
        self.lbl_node = self._copyable_row(nform, "Node ID")
        self.lbl_my_ip = self._copyable_row(nform, "My ZeroTier address")
        self.lbl_public = self._copyable_row(nform, "Public address")
        self.lbl_public6 = self._copyable_row(nform, "Public IPv6")
        self.lbl_lan = self._copyable_row(nform, "On this machine")
        self.lbl_version = QLabel("-")
        nform.addRow("Version", self.lbl_version)
        self.lbl_online = QLabel("-")
        nform.addRow("Reachable roots", self.lbl_online)
        self.lbl_ports = QLabel("-")
        nform.addRow("Listening on", self.lbl_ports)
        copy_all = QPushButton("Copy every address")
        copy_all.clicked.connect(self._copy_all_addresses)
        row0 = QHBoxLayout()
        row0.addWidget(copy_all)
        row0.addStretch(1)
        nform.addRow("", row0)
        nform.addRow("", _hint(
            "The public address is what ZeroTier's own root servers report "
            "seeing you at, so finding it costs nothing and asks nobody."))
        lay.addWidget(node)

        svc = QGroupBox("The zerotier-one service")
        sform = QFormLayout(svc)
        self.lbl_unit = QLabel("-")
        sform.addRow("Unit", self.lbl_unit)
        row = QHBoxLayout()
        self.btn_start = QPushButton("Start")
        self.btn_start.clicked.connect(lambda: self._privileged(["start"]))
        self.btn_stop = QPushButton("Stop")
        self.btn_stop.clicked.connect(lambda: self._privileged(["stop"]))
        self.btn_restart = QPushButton("Restart")
        self.btn_restart.clicked.connect(lambda: self._privileged(["restart"]))
        for b in (self.btn_start, self.btn_stop, self.btn_restart):
            row.addWidget(b)
        row.addStretch(1)
        sform.addRow("", row)
        self.boot_box = QCheckBox("Start ZeroTier with the system")
        self.boot_box.clicked.connect(
            lambda checked: self._privileged(["enable" if checked else "disable"]))
        sform.addRow("", self.boot_box)
        sform.addRow("", _hint("Each of these asks for a password once, through "
                               "polkit."))
        lay.addWidget(svc)

        access = QGroupBox("Access to the local API")
        aform = QVBoxLayout(access)
        self.lbl_token = QLabel("-")
        self.lbl_token.setWordWrap(True)
        aform.addWidget(self.lbl_token)
        arow = QHBoxLayout()
        self.btn_grant = QPushButton("Grant access to this user")
        self.btn_grant.clicked.connect(self._do_grant)
        arow.addWidget(self.btn_grant)
        self.btn_revoke = QPushButton("Take it away again")
        self.btn_revoke.clicked.connect(self._do_revoke)
        arow.addWidget(self.btn_revoke)
        arow.addStretch(1)
        aform.addLayout(arow)
        aform.addWidget(_hint(
            "zerotier-one keeps its API token in a root-only file. Granting "
            "access puts a copy in your config directory, readable only by you, "
            "so joining, leaving and the live view stop asking for a password. "
            "It also lets zerotier-cli run without sudo, which is a real "
            "permission: anyone who can read your home directory could connect "
            "this machine to any ZeroTier network."))
        lay.addWidget(access)

        upd = QGroupBox("Updates")
        uform = QFormLayout(upd)
        uform.addRow("This tray", QLabel(f"version {__version__}"))
        self.lbl_update = QLabel("Not checked.")
        self.lbl_update.setWordWrap(True)
        uform.addRow("Latest release", self.lbl_update)
        urow = QHBoxLayout()
        self.btn_check_update = QPushButton("Check for updates")
        self.btn_check_update.clicked.connect(self._check_updates)
        urow.addWidget(self.btn_check_update)
        self.btn_update = QPushButton("Update now")
        self.btn_update.clicked.connect(self._install_update)
        self.btn_update.setVisible(self.updates.available)
        urow.addWidget(self.btn_update)
        urow.addStretch(1)
        uform.addRow("", urow)
        uform.addRow("", _hint(
            "Only when you press the button. Nothing checks on a timer, at "
            "startup or in the background, so in normal use this program makes "
            "no outbound request at all. The check is one unauthenticated GET "
            "to the project's releases endpoint; nothing about your node, your "
            "networks or your peers goes with it. Update now downloads the "
            "package, checks it against the release's SHA256SUMS and installs "
            "it, asking for your password once."))
        lay.addWidget(upd)

        fw = QGroupBox("Firewall")
        fform = QFormLayout(fw)
        self.fw_zone = QComboBox()
        self.fw_zone.addItem("(the default zone)", "")
        self.fw_zone.currentIndexChanged.connect(lambda _i: self._refresh_live())
        fform.addRow("Zone", self.fw_zone)
        self.lbl_fw = QLabel("-")
        self.lbl_fw.setWordWrap(True)
        fform.addRow("Status", self.lbl_fw)
        self.btn_fw_check = QPushButton("Check firewall status")
        self.btn_fw_check.setToolTip("Your system may ask for a password to read firewall rules.")
        self.btn_fw_check.clicked.connect(self._check_firewall)
        fform.addRow("", self.btn_fw_check)
        frow = QHBoxLayout()
        self.btn_fw_open = QPushButton("Allow the ZeroTier ports")
        self.btn_fw_open.clicked.connect(lambda: self._firewall(True))
        frow.addWidget(self.btn_fw_open)
        self.btn_fw_close = QPushButton("Remove them again")
        self.btn_fw_close.clicked.connect(lambda: self._firewall(False))
        frow.addWidget(self.btn_fw_close)
        frow.addStretch(1)
        fform.addRow("", frow)
        fform.addRow("", _hint(
            "ZeroTier works behind a firewall by relaying, which costs latency. "
            "Letting its UDP ports in on the zone that holds your real network "
            "card lets peers reach you directly instead. The change is written "
            "permanently and applied at once."))
        lay.addWidget(fw)

        lay.addStretch(1)
        return _scroll(page)

    def _copyable_row(self, form: QFormLayout, label: str) -> QLabel:
        """A value with its own Copy button, so an address is one click away.

        The button copies the bare value stashed on the label, never the
        annotated text beside it.
        """
        value = QLabel("-")
        value.setWordWrap(True)
        value.setTextInteractionFlags(Qt.TextSelectableByMouse)
        button = QPushButton("Copy")
        button.setFixedWidth(60)
        button.clicked.connect(lambda _c=False, w=value: self._copy_value(w))
        row = QHBoxLayout()
        row.addWidget(value, 1)
        row.addWidget(button)
        form.addRow(label, row)
        return value

    @staticmethod
    def _set_value(label: QLabel, shown: str, bare: str = "") -> None:
        label.setText(shown)
        label.setProperty("bare", bare)

    @staticmethod
    def _copy_value(label: QLabel) -> None:
        from PySide6.QtWidgets import QApplication
        text = label.property("bare") or label.text()
        if text and text != "-":
            QApplication.clipboard().setText(text)

    def _copy_all_addresses(self) -> None:
        from PySide6.QtWidgets import QApplication
        addrs = self.monitor.my_addresses()
        lines = [f"{a}\t{label} (ZeroTier)" for a, label in addrs["zerotier"]]
        lines += [f"{a}\tpublic" for a in addrs["public_v4"] + addrs["public_v6"]]
        lines += [f"{ip}\t{dev}" for ip, dev in addrs["lan"]]
        QApplication.clipboard().setText("\n".join(lines))

    def _check_updates(self) -> None:
        def answered(ok: bool, message: str) -> None:
            self.updates.checked.disconnect(answered)
            self.btn_check_update.setEnabled(True)
            self.btn_check_update.setText("Check for updates")
            self.lbl_update.setText(message)
            self.lbl_update.setStyleSheet(
                "font-weight: bold;" if ok and self.updates.available else "")
            self.btn_update.setVisible(self.updates.available)

        if not self.updates.check():
            return
        self.updates.checked.connect(answered)
        self.btn_check_update.setEnabled(False)
        self.btn_check_update.setText("Checking...")

    def _install_update(self) -> None:
        version = self.updates.latest
        dialog = update_ui.InstallDialog(
            self, APP_NAME, version, self.updates.page,
            lambda progress: updates.install(version, progress))
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        dialog.open()

    def _privileged(self, args: list[str]) -> None:
        if not self.priv.run(args):
            self._warn("One at a time",
                       "A password prompt for the last action is still open.")

    def _do_grant(self) -> None:
        if QMessageBox.question(
                self, APP_NAME,
                "Give this user a copy of the ZeroTier API token?\n\n"
                "Anyone who can read your home directory could then connect this "
                "machine to any ZeroTier network.") != QMessageBox.Yes:
            return
        self._privileged(["grant", getpass.getuser()])

    def _do_revoke(self) -> None:
        self._privileged(["revoke", getpass.getuser()])

    def _check_firewall(self) -> None:
        if not self.priv.busy:
            self.monitor.fw.check(self.fw_zone.currentData() or "")

    def _firewall(self, open_it: bool) -> None:
        zone = self.fw_zone.currentData() or self.monitor.fw.default_zone
        if not zone:
            self._warn("No zone", "firewalld did not report a usable zone.")
            return
        self._privileged(["firewall", "open" if open_it else "close", zone])

    # ------------------------------------------------------------ load/save
    def load_from_config(self) -> None:
        cfg = self.cfg
        self.show_roots.setChecked(bool(cfg.get("show_roots", False)))
        self.resolve_ips.setChecked(bool(cfg.get("resolve_member_ips", True)))
        self.auto_discover.setChecked(bool(cfg.get("auto_discover", True)))
        self.auto_discover_minutes.setValue(int(cfg.get("auto_discover_minutes", 5)))
        self.auto_discover_minutes.setEnabled(self.auto_discover.isChecked())
        self.member_limit.setValue(int(cfg.get("member_limit", 24)))

        _set_data(self.click_action, cfg.get("click_action"))
        self.show_addresses.setChecked(bool(cfg.get("show_addresses_in_menu", True)))
        self.tooltip_details.setChecked(bool(cfg.get("tooltip_details", True)))
        self.tray_autostart.setChecked(autostart.is_enabled())
        self.start_service_with_tray.setChecked(
            bool(cfg.get("start_service_with_tray", False)))
        self.confirm_stop.setChecked(bool(cfg.get("confirm_stop", True)))
        self.confirm_leave.setChecked(bool(cfg.get("confirm_leave", True)))

        self.notifications_enabled.setChecked(bool(cfg.get("notifications_enabled", True)))
        self.notify_on_service.setChecked(bool(cfg.get("notify_on_service", True)))
        self.notify_on_network.setChecked(bool(cfg.get("notify_on_network", True)))
        self.notify_on_member.setChecked(bool(cfg.get("notify_on_member", False)))
        self.notify_on_denied.setChecked(bool(cfg.get("notify_on_denied", True)))
        self._sync_notif_enabled()

        self.status_poll.setValue(int(cfg.get("status_poll_ms", 2000)))
        self.peer_poll.setValue(int(cfg.get("peer_poll_ms", 5000)))
        self.service_poll.setValue(int(cfg.get("service_poll_ms", 4000)))

        self._load_zones()
        self._refresh_live()

    def _sync_zones(self) -> None:
        self._load_zones(self.fw_zone.currentData() or "")

    def _load_zones(self, want: str | None = None) -> None:
        """Fill the zone list from what firewalld said, without waiting for it.

        The chosen zone always goes in, known yet or not: otherwise pressing OK
        before firewalld has answered would quietly reset it to the default.
        """
        if want is None:
            want = str(self.cfg.get("firewall_zone", ""))
        zones = list(self.monitor.fw.zones)
        if want and want not in zones:
            zones.append(want)
        self.fw_zone.blockSignals(True)
        self.fw_zone.clear()
        self.fw_zone.addItem("(the default zone)", "")
        for zone in sorted(zones):
            self.fw_zone.addItem(zone, zone)
        _set_data(self.fw_zone, want)
        self.fw_zone.blockSignals(False)

    def _collect(self) -> dict:
        return {
            "show_roots": self.show_roots.isChecked(),
            "resolve_member_ips": self.resolve_ips.isChecked(),
            "auto_discover": self.auto_discover.isChecked(),
            "auto_discover_minutes": self.auto_discover_minutes.value(),
            "member_limit": self.member_limit.value(),

            "click_action": self.click_action.currentData(),
            "show_addresses_in_menu": self.show_addresses.isChecked(),
            "tooltip_details": self.tooltip_details.isChecked(),
            "start_service_with_tray": self.start_service_with_tray.isChecked(),
            "confirm_stop": self.confirm_stop.isChecked(),
            "confirm_leave": self.confirm_leave.isChecked(),

            "notifications_enabled": self.notifications_enabled.isChecked(),
            "notify_on_service": self.notify_on_service.isChecked(),
            "notify_on_network": self.notify_on_network.isChecked(),
            "notify_on_member": self.notify_on_member.isChecked(),
            "notify_on_denied": self.notify_on_denied.isChecked(),

            "status_poll_ms": self.status_poll.value(),
            "peer_poll_ms": self.peer_poll.value(),
            "service_poll_ms": self.service_poll.value(),

            "firewall_zone": self.fw_zone.currentData() or "",
        }

    def _apply(self) -> bool:
        self.cfg.update(self._collect())
        if not autostart.set_enabled(self.tray_autostart.isChecked()):
            self._warn("Autostart", "Could not write the autostart entry.")
        self.applied.emit()
        return True

    def _ok(self) -> None:
        if self._apply():
            self.accept()

    def _restore(self) -> None:
        if QMessageBox.question(self, APP_NAME,
                                "Put every setting back to its default?") \
                != QMessageBox.Yes:
            return
        self.cfg.reset()
        self.load_from_config()
        self.applied.emit()

    # -------------------------------------------------------------- live view
    def _refresh_live(self) -> None:
        if not self.isVisible():
            return
        snap = self.monitor.snapshot()

        addrs = self.monitor.my_addresses()
        self._set_value(self.lbl_node, snap["address"] or "unknown",
                        snap["address"])
        self._set_value(
            self.lbl_my_ip,
            ", ".join(f"{a} ({label})" for a, label in addrs["zerotier"])
            or "no network has assigned one",
            self.monitor.my_ip())
        self._set_value(self.lbl_public,
                        ", ".join(addrs["public_v4"]) or "not measured yet",
                        addrs["public_v4"][0] if addrs["public_v4"] else "")
        self._set_value(self.lbl_public6,
                        ", ".join(addrs["public_v6"]) or "none",
                        addrs["public_v6"][0] if addrs["public_v6"] else "")
        self._set_value(
            self.lbl_lan,
            ", ".join(f"{ip} ({dev})" for ip, dev in addrs["lan"]) or "unknown",
            addrs["lan"][0][0] if addrs["lan"] else "")
        self.lbl_version.setText(snap["version"] or "unknown")
        self.lbl_online.setText("yes" if snap["online"] else "no root has answered")
        self.lbl_ports.setText(
            "UDP " + ", ".join(str(p) for p in snap["ports"]) +
            ("  (UPnP/NAT-PMP on)" if snap["port_mapping"] else ""))
        self.lbl_unit.setText(
            f"{self.monitor.unit}: {snap['unit_state'] or 'not found'}"
            + ("  ·  TCP relay in use" if snap["tcp_relay"] else ""))

        self.btn_start.setEnabled(snap["installed"] and not snap["running"])
        self.btn_stop.setEnabled(snap["running"])
        self.btn_restart.setEnabled(snap["installed"])
        self.boot_box.blockSignals(True)
        self.boot_box.setChecked(snap["boot_enabled"])
        self.boot_box.setEnabled(snap["installed"])
        self.boot_box.blockSignals(False)

        if snap["token_rejected"]:
            self.lbl_token.setText(
                f"ZeroTier rejected the token in {snap['token_source']}: it no "
                "longer matches the service's (was zerotier-one reinstalled or "
                "reset?). Grant access again to replace it.")
        elif snap["has_token"]:
            self.lbl_token.setText(
                f"Reading the token from {snap['token_source']}. "
                + ("The API is answering." if snap["api_ok"]
                   else f"The API is not answering: {snap['api_error']}"))
        else:
            self.lbl_token.setText(
                "No readable token. Networks and members stay blank until this "
                "user is granted access.")
        self.btn_grant.setEnabled(not snap["has_token"] or snap["token_rejected"] or
                                  snap["token_source"] != "your config directory")
        self.btn_revoke.setEnabled(snap["token_source"] == "your config directory")

        self._refresh_firewall()
        self._fill_networks(snap)
        self._fill_members()
        self._sync_scan_button()
        self._sync_central()

    def _refresh_firewall(self) -> None:
        fw = self.monitor.fw
        zone = self.fw_zone.currentData() or fw.default_zone
        ports = self.monitor.firewall_ports()
        open_ports = fw.open_ports(zone, ports)
        self.btn_fw_check.setEnabled(not fw.busy and not self.priv.busy)
        self.fw_zone.setEnabled(not fw.busy)
        if open_ports is None:
            message = "Checking firewall status..." if fw.busy else fw.error or "Not checked."
            self.lbl_fw.setText(message)
            self.btn_fw_open.setEnabled(False)
            self.btn_fw_close.setEnabled(False)
            return
        self.lbl_fw.setText(
            f'Last check for zone "{zone}": '
            + (f"UDP {', '.join(str(p) for p in open_ports)} allowed"
               if open_ports else "none of the ZeroTier ports are allowed")
            + f"  (of {', '.join(str(p) for p in ports)})")
        self.btn_fw_open.setEnabled(len(open_ports) < len(ports))
        self.btn_fw_close.setEnabled(bool(open_ports))

    def _fill_table(self, table: QTableWidget, rows: list[list[str]]) -> bool:
        """Put rows in a table, unless they are what it already shows.

        This runs on every poll; rewriting identical cells made the tables
        flicker and threw away whatever the user had selected.
        """
        if self._table_rows.get(id(table)) == rows:
            return False
        self._table_rows[id(table)] = rows
        table.setRowCount(len(rows))
        for row, values in enumerate(rows):
            for col, value in enumerate(values):
                table.setItem(row, col, _cell(value))
        return True

    def _fill_networks(self, snap: dict) -> None:
        nets = snap["networks"]
        table = self.net_table
        keep = {i.row() for i in table.selectedIndexes()}
        changed = self._fill_table(table, [[
            net.get("name") or "(unnamed)",
            net.get("nwid", ""),
            net.get("status", ""),
            ", ".join(net.get("assignedAddresses") or []) or "-",
            net.get("portDeviceName", "-"),
            net.get("type", ""),
        ] for net in nets])
        if not changed:
            self._sync_net_buttons()
            return
        if keep and max(keep) < len(nets):
            table.selectRow(min(keep))
        elif nets and not keep:
            table.selectRow(0)
        self._sync_net_buttons()

    def _fill_members(self) -> None:
        rows: list[tuple[dict, str]] = []
        for net in self.monitor.networks:
            label = net.get("name") or net.get("nwid", "")
            for mem in self.monitor.members_of(net):
                rows.append((mem, label))
        values = []
        for mem, label in rows:
            path = ("controller" if mem["controller"]
                    else "root" if mem["role"] in ("PLANET", "MOON")
                    else "direct" if mem["direct"]
                    else "relayed" if mem["reachable"] else "no path")
            if mem["online"]:
                status = "online"
            else:
                ago = roster.fmt_ago(mem.get("last_seen", 0.0))
                status = f"offline, seen {ago}" if ago else "offline"
            values.append([
                mem.get("name") or "-",
                ", ".join(mem.get("ips") or []) or mem["ip"] or "-",
                mem["address"],
                status,
                "-" if mem["latency"] < 0 else f"{mem['latency']} ms",
                path,
                mem["version"] or "-",
                mem["endpoint"] or "-",
                label,
            ])
        self._fill_table(self.member_table, values)

    def _warn(self, title: str, text: str) -> None:
        box = QMessageBox(QMessageBox.Warning, title, text or "Unknown error.", parent=self)
        box.setWindowIcon(icons.app_icon())
        box.exec()


def _set_data(combo: QComboBox, value) -> None:
    index = combo.findData(value)
    combo.setCurrentIndex(index if index >= 0 else 0)


def _cell(text: str) -> QTableWidgetItem:
    item = QTableWidgetItem(text)
    item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
    return item


def _tidy_table(table: QTableWidget) -> None:
    table.verticalHeader().setVisible(False)
    table.setSelectionBehavior(QAbstractItemView.SelectRows)
    table.setSelectionMode(QAbstractItemView.SingleSelection)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setAlternatingRowColors(True)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
    table.horizontalHeader().setStretchLastSection(True)
