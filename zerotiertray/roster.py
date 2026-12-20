"""The member list of a network, from whoever actually keeps it.

zerotier-one only knows the peers it has exchanged packets with, so a member
that is online but has never talked to this machine is invisible to the local
API. The full list lives on the network's controller:

* ZeroTier Central, for networks made at my.zerotier.com or central.zerotier.com.
  Needs an API token from the user. Two APIs exist and both are spoken here:
  the legacy one (https://api.zerotier.com/api/v1, "Authorization: token X")
  and the new one (https://central.zerotier.com/api/v2, "Authorization:
  Bearer X"). Field names follow ZeroTier's own OpenAPI files at
  docs.zerotier.com/openapi/central/v1.yaml and v2.yaml.
* This machine, when it is the network's controller: the local API answers
  /controller/network/<nwid>/member with the same token the tray already has.

Every source is reduced to the same small record by the normalise_* functions,
which are pure so the tests can feed them recorded JSON.
"""

from __future__ import annotations

import json
import time
from datetime import datetime

from PySide6.QtCore import QObject, QUrl
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from . import __version__
from .config import APP_NAME, CENTRAL_TOKEN_FILE

CENTRAL_V1 = "https://api.zerotier.com/api/v1"
CENTRAL_V2 = "https://central.zerotier.com/api/v2"

# Members check in with their controller about once a minute; anything seen
# within this window counts as online.
ONLINE_WINDOW_S = 5 * 60


def _ms_to_s(value) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return 0.0
    return v / 1000.0 if v > 0 else 0.0


def _iso_to_s(value) -> float:
    if not value or not isinstance(value, str):
        return 0.0
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return 0.0
    if stamp.year < 2000:                       # zero dates come back as 0001-01-01
        return 0.0
    return stamp.timestamp()


def _record(address: str, *, name="", description="", authorized=True, ips=(),
            last_seen=0.0, version="", physical="", hidden=False) -> dict:
    return {
        "address": (address or "").lower(),
        "name": name or "",
        "description": description or "",
        "authorized": bool(authorized),
        "ips": [str(i) for i in ips if i],
        "last_seen": float(last_seen or 0.0),
        "version": version or "",
        "physical": physical or "",
        "hidden": bool(hidden),
    }


def normalise_v1(items) -> dict[str, dict]:
    """Legacy Central: GET /network/{id}/member -> list of Member."""
    out: dict[str, dict] = {}
    for m in items if isinstance(items, list) else []:
        if not isinstance(m, dict):
            continue
        addr = m.get("nodeId") or (m.get("id") or "")[-10:]
        if len(addr) != 10:
            continue
        conf = m.get("config") or {}
        out[addr.lower()] = _record(
            addr,
            name=m.get("name"),
            description=m.get("description"),
            authorized=conf.get("authorized", True),
            ips=conf.get("ipAssignments") or [],
            last_seen=_ms_to_s(m.get("lastSeen")) or _ms_to_s(m.get("lastOnline")),
            version=m.get("clientVersion"),
            physical=m.get("physicalAddress"),
            hidden=m.get("hidden", False),
        )
    return out


def normalise_v2(items) -> dict[str, dict]:
    """New Central: GET /api/v2/network/{id}/member -> list of NetworkMember."""
    out: dict[str, dict] = {}
    if isinstance(items, dict):                  # tolerate a wrapped list
        items = items.get("members") or items.get("items") or []
    for m in items if isinstance(items, list) else []:
        if not isinstance(m, dict):
            continue
        addr = m.get("deviceId") or ""
        if len(addr) != 10:
            continue
        seen = _iso_to_s(m.get("lastSeenTime"))
        if not seen and isinstance(m.get("lastSeen"), dict):
            seen = max((_iso_to_s(v) for v in m["lastSeen"].values()), default=0.0)
        out[addr.lower()] = _record(
            addr,
            name=m.get("name"),
            description=m.get("description"),
            authorized=(m.get("status") or "authorized") == "authorized",
            ips=list(m.get("ipv4Assignments") or []) + list(m.get("ipv6Assignments") or []),
            last_seen=seen,
            version=m.get("agentVersion"),
            physical=m.get("lastSeenIp"),
        )
    return out


def normalise_controller(member: dict) -> dict | None:
    """One /controller/network/<nwid>/member/<id> object from zerotier-one."""
    if not isinstance(member, dict):
        return None
    addr = member.get("address") or member.get("id") or ""
    if len(addr) != 10:
        return None
    ver = ""
    if isinstance(member.get("vMajor"), int) and member["vMajor"] >= 0:
        ver = f"{member['vMajor']}.{member.get('vMinor', 0)}.{member.get('vRev', 0)}"
    return _record(
        addr,
        name=member.get("name"),
        authorized=member.get("authorized", False),
        ips=member.get("ipAssignments") or [],
        version=ver,
    )


def seen_recently(last_seen: float, now: float | None = None) -> bool:
    if not last_seen:
        return False
    return (now if now is not None else time.time()) - last_seen <= ONLINE_WINDOW_S


def fmt_ago(stamp: float, now: float | None = None) -> str:
    if not stamp:
        return ""
    secs = max(0, int((now if now is not None else time.time()) - stamp))
    if secs < 90:
        return "just now"
    if secs < 90 * 60:
        return f"{secs // 60} min ago"
    if secs < 48 * 3600:
        return f"{secs // 3600} h ago"
    return f"{secs // 86400} days ago"


def read_central_token() -> str:
    try:
        return CENTRAL_TOKEN_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def write_central_token(token: str) -> bool:
    """Keep the token in its own 0600 file, never in config.json."""
    token = token.strip()
    try:
        if not token:
            CENTRAL_TOKEN_FILE.unlink(missing_ok=True)
            return True
        CENTRAL_TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = CENTRAL_TOKEN_FILE.with_suffix(".tmp")
        tmp.touch(mode=0o600, exist_ok=True)
        tmp.chmod(0o600)
        tmp.write_text(token + "\n", encoding="utf-8")
        tmp.replace(CENTRAL_TOKEN_FILE)
        return True
    except OSError:
        return False


class CentralApi(QObject):
    """Asks ZeroTier Central for a network's members, legacy API or new.

    Which API a token belongs to is not knowable up front, so the first call
    tries the legacy one and falls over to the new one on 401/403/404; the one
    that answered is remembered until the token changes.
    """

    def __init__(self, cfg, parent=None) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self._nam = QNetworkAccessManager(self)
        self.token = ""
        self.flavour = ""              # "", "v1" or "v2": who answered last
        self._live: set = set()

    def configure(self, token: str) -> None:
        token = token.strip()
        if token != self.token:
            self.flavour = ""
        self.token = token

    @property
    def ready(self) -> bool:
        return bool(self.token)

    def _url(self, flavour: str, nwid: str) -> str:
        if flavour == "v2":
            base = str(self.cfg.get("central_url_v2") or CENTRAL_V2).rstrip("/")
        else:
            base = str(self.cfg.get("central_url_v1") or CENTRAL_V1).rstrip("/")
        return f"{base}/network/{nwid}/member"

    def members(self, nwid: str, callback) -> None:
        """callback(ok, {address: record}, error)."""
        if not self.ready:
            callback(False, {}, "No ZeroTier Central token.")
            return
        order = [self.flavour] if self.flavour else ["v1", "v2"]
        if self.flavour:
            order.append("v2" if self.flavour == "v1" else "v1")
        self._try(nwid, order, callback, [])

    def _try(self, nwid: str, order: list[str], callback, errors: list[str]) -> None:
        flavour, rest = order[0], order[1:]
        req = QNetworkRequest(QUrl(self._url(flavour, nwid)))
        auth = f"Bearer {self.token}" if flavour == "v2" else f"token {self.token}"
        req.setRawHeader(b"Authorization", auth.encode())
        req.setRawHeader(b"Accept", b"application/json")
        req.setRawHeader(b"User-Agent", f"{APP_NAME}/{__version__}".encode())
        req.setTransferTimeout(15000)
        reply = self._nam.get(req)
        self._live.add(reply)

        def finished() -> None:
            self._live.discard(reply)
            raw = bytes(reply.readAll())
            status = int(reply.attribute(QNetworkRequest.HttpStatusCodeAttribute) or 0)
            neterr = reply.errorString() if reply.error() != QNetworkReply.NoError else ""
            reply.deleteLater()
            if status in (401, 403, 404) and rest:
                self._try(nwid, rest, callback, errors + [f"{flavour}: HTTP {status}"])
                return
            if not status:
                callback(False, {}, f"Could not reach ZeroTier Central: {neterr}")
                return
            if status >= 400:
                errs = errors + [f"{flavour}: HTTP {status}"]
                callback(False, {}, _explain(status, errs))
                return
            try:
                data = json.loads(raw.decode("utf-8")) if raw else []
            except (ValueError, UnicodeDecodeError):
                callback(False, {}, "ZeroTier Central returned something that is not JSON.")
                return
            self.flavour = flavour
            members = normalise_v2(data) if flavour == "v2" else normalise_v1(data)
            callback(True, members, "")

        reply.finished.connect(finished)

    def quiesce(self) -> None:
        for reply in list(self._live):
            reply.abort()


def _explain(status: int, errors: list[str]) -> str:
    if status == 401:
        return "ZeroTier Central rejected the token."
    if status in (403, 404):
        return ("This network is not in the ZeroTier Central account of that "
                "token (or the token may not read it).")
    if status == 429:
        return "ZeroTier Central is rate limiting; trying again later."
    return "ZeroTier Central answered " + ", ".join(errors) + "."
