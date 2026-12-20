%global bin zerotier-tray

Name:           zerotier-tray-kde
Version:        1.2.1
Release:        1%{?dist}
Summary:        Unofficial tray icon to run and control ZeroTier One

License:        MIT
URL:            https://github.com/Kxinha/ZeroTierGUI
Source0:        %{name}-%{version}.tar.gz

BuildArch:      noarch

Requires:       python3
Requires:       python3-pyside6
Requires:       polkit
Requires:       systemd
Requires:       zerotier-one
Recommends:     firewalld
Recommends:     iproute
Recommends:     iputils

%description
An unofficial, non-affiliated tray GUI for ZeroTier One. Not made, endorsed or
supported by ZeroTier, Inc.; report bugs in the tray to its own project, never
to them.

ZeroTier Tray puts ZeroTier One in the system tray. Join and leave networks,
copy the address the controller gave you, watch who else on the network is
reachable and how far away they are, flip the per-network switches, start the
service, enable it at boot and open its UDP ports in firewalld - without ever
opening a terminal.

Everything on screen comes from zerotier-one's own local API on 127.0.0.1.
The four things that need root - the unit, the boot setting, the firewall and
the one-time copy of the service auth token - go through a small polkit helper.

Static tray icon: orange when the service is running and grey when stopped.

%prep
%autosetup -n %{name}-%{version}

%install
install -d %{buildroot}%{_datadir}/%{name}/zerotiertray
install -m 0644 zerotiertray/*.py %{buildroot}%{_datadir}/%{name}/zerotiertray/
install -Dm 0755 packaging/%{bin} %{buildroot}%{_bindir}/%{bin}
install -Dm 0755 helper/%{bin}-helper %{buildroot}%{_libexecdir}/%{bin}-helper
install -Dm 0644 polkit/io.github.gabrielmf1998.zerotiertray.policy \
    %{buildroot}%{_datadir}/polkit-1/actions/io.github.gabrielmf1998.zerotiertray.policy
install -Dm 0644 packaging/%{bin}.desktop \
    %{buildroot}%{_datadir}/applications/%{bin}.desktop
install -Dm 0644 systemd/%{bin}.service \
    %{buildroot}%{_prefix}/lib/systemd/user/%{bin}.service
for s in 48 64 128 256 512; do
    install -Dm 0644 assets/%{bin}-${s}.png \
        %{buildroot}%{_datadir}/icons/hicolor/${s}x${s}/apps/%{bin}.png
done
install -Dm 0644 assets/%{bin}.svg \
    %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/%{bin}.svg
install -Dm 0644 LICENSE %{buildroot}%{_datadir}/licenses/%{name}/LICENSE
install -Dm 0644 README.md %{buildroot}%{_datadir}/doc/%{name}/README.md

%files
%license %{_datadir}/licenses/%{name}/LICENSE
%doc %{_datadir}/doc/%{name}/README.md
%{_bindir}/%{bin}
%{_libexecdir}/%{bin}-helper
%{_datadir}/%{name}/
%{_datadir}/polkit-1/actions/io.github.gabrielmf1998.zerotiertray.policy
%{_datadir}/applications/%{bin}.desktop
%{_prefix}/lib/systemd/user/%{bin}.service
%{_datadir}/icons/hicolor/*/apps/%{bin}.*

%changelog
* Sat Dec 19 2026 Gabriel Marques Ferrarezi <110578985+gabrielmf1998@users.noreply.github.com> - 1.2.1-1
- Check for updates no longer fails with HTTP 403 when the GitHub API rate
  limit is used up: github.com redirect first, then GitLab, then the API.

* Sat Dec 19 2026 Gabriel Marques Ferrarezi <110578985+gabrielmf1998@users.noreply.github.com> - 1.2.0-1
- Show every member of a network, online and offline: automatic subnet pings,
  ZeroTier Central token (legacy and new API) and the local controller.

* Fri Dec 11 2026 Gabriel Marques Ferrarezi <110578985+gabrielmf1998@users.noreply.github.com> - 1.1.2-1
- Query firewall status only on request to avoid repeated password prompts.

* Wed Dec 02 2026 Gabriel Marques Ferrarezi <110578985+gabrielmf1998@users.noreply.github.com> - 1.1.1-1
- Static two-state tray icon and release completed polling jobs

* Wed Sep 23 2026 Gabriel Marques Ferrarezi <110578985+gabrielmf1998@users.noreply.github.com> - 1.0.5-1
- Runs where the distribution has no PySide6 (Ubuntu 22.04/24.04 and their
  derivatives, Debian 12): a zerotier-tray-kde-pyside6 .deb with the official
  wheel trimmed to what the tray uses, installed only where needed; the
  AppImage carries the same copy
- The distribution's own PySide6 always wins when there is one

* Wed Sep 23 2026 Gabriel Marques Ferrarezi <110578985+gabrielmf1998@users.noreply.github.com> - 1.0.4-1
- The menu no longer freezes: it opens without waiting on firewall-cmd, is not
  rebuilt under the pointer while open, keeps its item IDs when only a label
  or a tick changes, and no longer leaks every submenu on each rebuild
- The icon and tooltip are only re-sent to the panel when they change
- A token the service rejects (401) now says so and offers to grant again,
  instead of spinning in Starting for ever
- The firewall switch opens only the ports that survive a restart; the random
  secondary/tertiary ones used to pile up in firewalld
- The settings window no longer stalls on firewall-cmd; tables stop flickering
- Scanning for members runs in the background instead of freezing everything
- Left click: menu at the cursor on X11, the window on Wayland
- Launching it again opens the running one's window; "Wait in the
  background" no longer quits; Leave in settings honours confirm_leave

* Tue Sep 01 2026 Gabriel Marques Ferrarezi <110578985+gabrielmf1998@users.noreply.github.com> - 1.0.3-1
- Pick the icon and the animation by looking at them: live galleries of all 26
  shapes and all 21 animations, and every state drawn at once above the tabs

* Tue Sep 01 2026 Gabriel Marques Ferrarezi <110578985+gabrielmf1998@users.noreply.github.com> - 1.0.2-1
- Do not refuse to start when no system tray is up yet; wait for one
- Manual check for updates against the project's releases

* Tue Sep 01 2026 Gabriel Marques Ferrarezi <110578985+gabrielmf1998@users.noreply.github.com> - 1.0.1-1
- Stopping the service no longer leaves the unit in failed when the daemon
  crashes on the way down; restart always brings it back

* Tue Sep 01 2026 Gabriel Marques Ferrarezi <110578985+gabrielmf1998@users.noreply.github.com> - 1.0.0-1
- First release: join and leave networks, live member list, per-network flags,
  service and boot control, firewalld ports, 26 icon styles, 21 animations
