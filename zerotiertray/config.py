"""Persistent configuration for ZeroTier Tray."""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path

APP_NAME = "ZeroTier Tray"
APP_ID = "zerotier-tray"
PROJECT_URL = "https://github.com/Kxinha/ZeroTierGUI"

CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / APP_ID
CONFIG_FILE = CONFIG_DIR / "config.json"

# Where the helper drops a readable copy of the service auth token, so the
# tray can talk to the local API without asking for a password every poll.
TOKEN_FILE = CONFIG_DIR / "authtoken.secret"

# An optional ZeroTier Central API token, so the full member list of a network
# made at my.zerotier.com can be shown. Its own 0600 file, never config.json.
CENTRAL_TOKEN_FILE = CONFIG_DIR / "central-token"

# ZeroTier's own brand orange, straight from artwork/logo.html upstream.
ZT_ORANGE = "#ffb354"

# Detailed statuses shown in the menu and tooltip.
STATES = [
    ("stopped", "Stopped"),                 # zerotier-one is not running
    ("starting", "Starting"),               # running, no root replied yet
    ("online", "Online, no networks"),      # node is online, nothing joined
    ("joining", "Joining a network"),       # waiting for the controller
    ("connected", "Connected"),             # at least one network is OK
    ("denied", "Access denied"),            # controller has not authorised us
    ("notfound", "Network not found"),      # bad network ID
    ("noauth", "No access to the service"), # no usable auth token
    ("error", "Service failed"),
]

DEFAULTS: dict = {
    # ---------------- members ----------------
    "show_roots": False,             # list ZeroTier's own roots as members too
    "member_limit": 24,              # how many to put in the menu
    "resolve_member_ips": True,      # map peers to managed IPs via the ARP table
    "auto_discover": True,           # ping our own subnet now and then so peers show up
    "auto_discover_minutes": 5,
    "remember_members_minutes": 60,  # keep listing a member this long after it went quiet
    "roster_poll_ms": 60000,         # member list from Central / our own controller
    "central_url_v1": "",            # "" = https://api.zerotier.com/api/v1
    "central_url_v2": "",            # "" = https://central.zerotier.com/api/v2

    # ---------------- behaviour ----------------
    "show_addresses_in_menu": True,  # my IP at the top of the menu
    "click_action": "menu",          # menu | settings | toggle | nothing
    "confirm_leave": True,
    "confirm_stop": True,
    "tooltip_details": True,
    "start_service_with_tray": False,

    # ---------------- notifications ----------------
    "notifications_enabled": True,   # master switch; off silences every one below
    "notify_on_service": True,       # started / stopped / failed
    "notify_on_network": True,       # a network came up or went down
    "notify_on_member": False,       # someone joined or left a network
    "notify_on_denied": True,        # controller refused us

    # ---------------- polling ----------------
    "status_poll_ms": 2000,
    "peer_poll_ms": 5000,
    "service_poll_ms": 4000,

    # ---------------- service plumbing ----------------
    "service_name": "zerotier-one.service",
    "home_dir": "/var/lib/zerotier-one",
    "api_host": "127.0.0.1",
    "api_port": 0,                   # 0 = read zerotier-one.port, else 9993

    # ---------------- firewall ----------------
    "firewall_zone": "",             # "" = the zone of the default route
}


def _merge(base: dict, incoming: dict) -> dict:
    """Shallow merge, but recurse one level into the nested dicts."""
    out = copy.deepcopy(base)
    for key, value in incoming.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = {**out[key], **value}
        else:
            out[key] = value
    return out


class Config:
    def __init__(self) -> None:
        self._data = copy.deepcopy(DEFAULTS)
        self.load()

    # -- dict-ish access -------------------------------------------------
    def __getitem__(self, key: str):
        return self._data.get(key, DEFAULTS.get(key))

    def __setitem__(self, key: str, value) -> None:
        self._data[key] = value

    def get(self, key: str, default=None):
        return self._data.get(key, DEFAULTS.get(key, default))

    def update(self, values: dict) -> None:
        self._data = _merge(self._data, values)

    def as_dict(self) -> dict:
        return copy.deepcopy(self._data)

    def reset(self) -> None:
        self._data = copy.deepcopy(DEFAULTS)

    # -- paths ------------------------------------------------------------
    def home_dir(self) -> Path:
        return Path(str(self.get("home_dir", "/var/lib/zerotier-one")))

    # -- persistence -------------------------------------------------------
    def load(self) -> None:
        try:
            raw = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(raw, dict):
            self._data = _merge(DEFAULTS, {k: v for k, v in raw.items() if k in DEFAULTS})

    def save(self) -> None:
        try:
            CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            tmp = CONFIG_FILE.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(self._data, indent=2, ensure_ascii=False) + "\n",
                           encoding="utf-8")
            tmp.replace(CONFIG_FILE)
        except OSError:
            pass
