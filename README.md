# ZeroTier GUI Tray Icon KDE

Run **ZeroTier One** from the system tray. Join and leave networks, see the
address you were given, watch who else is on it and how far away they are, flip
the per-network switches, start the service and open its ports — without a
terminal. Built for KDE Plasma, works anywhere there is a tray.

The tray icon is static. Orange means the service is running. Grey means it is stopped.
The menu and tooltip show network and authorization details.

> **Not affiliated with ZeroTier, Inc.** — an independent front end, not made,
> endorsed or supported by them. ZeroTier is their trademark; the mark appears
> here only to name the daemon this controls. Bugs in **this tray** belong in
> this repository, never in theirs.

## Install

```sh
curl -fsSL https://raw.githubusercontent.com/Kxinha/ZeroTierGUI/main/install-online.sh | sh
```

Picks the right package, installs `zerotier-one` first if it is missing, and
starts it. The same line upgrades an existing install. Or take a package from
[Releases](https://github.com/Kxinha/ZeroTierGUI/releases/latest):

| Distro | Command |
|---|---|
| Fedora / RHEL | `sudo dnf install ./zerotier-tray-kde-1.2.1-1.noarch.rpm` |
| Arch / CachyOS / Manjaro | `sudo pacman -U zerotier-tray-kde-1.2.1-1-any.pkg.tar.zst` |
| Debian 13, Ubuntu 25.04+ | `sudo apt install ./zerotier-tray-kde_1.2.1-1_all.deb` |
| Ubuntu 22.04 / 24.04, Kubuntu, KDE neon, Mint, Pop!_OS, Debian 12 | `sudo apt install ./zerotier-tray-kde_1.2.1-1_all.deb ./zerotier-tray-kde-pyside6_6.10.3-1_amd64.deb` |
| anything else | `chmod +x ZeroTier-Tray-KDE-x86_64.AppImage && ./ZeroTier-Tray-KDE-x86_64.AppImage` |

Needs `python3`, `PySide6`, `polkit` and `zerotier-one`. That last one is a hard
dependency — a tray for a daemon that is not there is useless. Arch has it in
`extra`; Fedora in RPM Fusion nonfree; Debian and Ubuntu do not package it at
all, which is why the installer falls back to ZeroTier's own signed installer
and says so before it runs it.

PySide6 comes from the distribution where it has one: Fedora, Arch, Debian 13,
Ubuntu 25.04 and newer. Ubuntu 22.04 and 24.04 and everything built on them
(Kubuntu, KDE neon, Linux Mint, Pop!_OS), and Debian 12, have none; there the
tray brings its own, `zerotier-tray-kde-pyside6`: the official Qt for Python
wheel, unmodified, cut down to the five modules the tray uses and kept off
Python's path. The installer adds it only where it is needed, and the AppImage
carries it too.

Then launch **ZeroTier Tray**, and pick **Grant access to ZeroTier** once so it
stops asking for a password.

## What it does

Right-click the icon:

- **your address**, and your public address, each one click to copy
- **join** a network by ID, **leave** one you are on
- **members** — everyone on the network, online (●) or offline (○), with their
  name, address, node ID, latency, and whether the path is direct or relayed
- the four per-network switches (`allowManaged`, `allowGlobal`, `allowDefault`,
  `allowDNS`)
- start, stop, restart, **start with the system**, and a checkbox that allows
  ZeroTier's UDP ports in a firewalld zone

To check the firewall, open **Settings → Service → Check firewall status**. The tray reads the selected zone only when you ask. Your system may request a password for that check.

Everything on screen comes from `zerotier-one`'s own API on `127.0.0.1`. The
only requests that ever leave the machine are **Check for updates**, when you
press it, and the member lists from ZeroTier Central, only if you saved a
Central token. **Update now** then downloads the new package, checks it against
the release's `SHA256SUMS` and installs it.

## Who else is on the network

ZeroTier's local API lists peers globally and never says which network they
belong to — that lives on the controller, which a member cannot query. So the
tray works it out: every node gets a **deterministic MAC** on a network, derived
from the network ID and the node ID (`MAC::fromAddress` upstream). Compute it,
look it up in the kernel neighbour table for the `zt…` interface, and a hit both
proves the peer is on that network and hands over their address.

A peer only lands in that table, and in `zerotier-one`'s own peer list, once it
has exchanged a packet with you. So the tray **pings the range you were
assigned** when a network comes up and every few minutes after (Settings →
Members, on by default), and **Scan the subnet for members** does it right away.
When only one network is joined, every non-root peer must be on it, so they are
listed too. Someone who goes quiet stays listed as *offline, seen N min ago*
for an hour instead of vanishing.

### The complete list, names included

Only the network's controller knows every member, so for that the tray asks it:

| Your network | What to do |
|---|---|
| made at my.zerotier.com | create an API token on the Account page, paste it in **Settings → Members → ZeroTier Central** |
| made at central.zerotier.com (new Central) | paste an API key there, same field |
| hosted by this machine's own controller | nothing, it is read from the local API |

With that, every authorized member shows up with the name you gave it, and is
counted online when it checked in with the controller in the last 5 minutes
(members do every 60 s), even before it has a path to you. The tray tries the
legacy API (`api.zerotier.com/api/v1`) first and the new one
(`central.zerotier.com/api/v2`) next, only reads, and keeps the token in
`~/.config/zerotier-tray/central-token`, mode `0600`, never in `config.json`.

## What needs root

Four things, all through one small polkit helper:

| Action | Why |
|---|---|
| start / stop / restart | it is a system unit |
| start with the system | `systemctl enable` |
| allow the UDP ports | `firewall-cmd` |
| grant / revoke the API token | reading a root-only file |

Granting puts a copy of the service token in `~/.config/zerotier-tray/`, mode
`0600` — the same thing `man zerotier-cli` recommends, and the same real
permission: anyone who can read your home directory could then attach this
machine to any ZeroTier network. The Service tab takes it back.

The helper validates everything it is handed: the user must be a real
unprivileged account, the zone one firewalld already knows, a network ID
sixteen hex digits. The ports it opens are never taken from the caller: it is
the primary port (`9993` unless you changed it), plus the secondary and tertiary
only when `local.conf` pins them. Otherwise `zerotier-one` draws those two at
random on every start, and opening one just leaves a dead hole behind after the
next restart.

## Notes

- **No tray icon yet?** Panels publish theirs some time after login, so an app
  started first can beat them to it. This one waits and appears on its own; it
  will not quit on you.
- **Left click.** The panel draws the menu on right click. On X11 a left click
  shows it at the cursor too; on Wayland a client cannot place a menu of its
  own there, so a left click opens the settings window instead.
- **Launching it again** while it runs opens the running one's window, so it is
  reachable directly from the app launcher.
- **Stopping the service.** `zerotier-one` sometimes dies with `SIGSEGV` on its
  way down. The daemon does stop, so the helper clears the failed state — but
  only for a death by signal or timeout. A unit that failed to *start* stays
  visibly failed, and the tray says what happened either way.
- Settings live in `~/.config/zerotier-tray/config.json`.

## Licence

MIT. ZeroTier One itself is a separate project under its own licence — see
[zerotier.com](https://www.zerotier.com/).
