"""Downloads, checks and installs a new release of this app.

Only runs after the user presses Update. What it does depends on how this copy
got here:

  package   the .pkg.tar.zst, .deb or .rpm of the release, installed with the
            system's package manager through pkexec (one password dialog)
  AppImage  the new AppImage takes the place of the one that is running
  copy      files installed by the script in the user's home are replaced

Whatever is downloaded must match the SHA256SUMS published with the release,
otherwise nothing is touched. Standard library only, no Qt in here.
"""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

TIMEOUT = 30

wanted = None      # the command Restart now asked for, see restart()


class UpdateError(Exception):
    """The message is meant to be shown as it is."""


def _owner(path, package):
    """'arch', 'deb' or 'rpm' when the package `package` owns `path`."""
    for kind, cmd in (("arch", ["pacman", "-Qqo", path]),
                      ("deb", ["dpkg-query", "-S", path]),
                      ("rpm", ["rpm", "-qf", "--qf", "%{NAME}", path])):
        if not shutil.which(cmd[0]):
            continue
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=20,
                               env={**os.environ, "LC_ALL": "C"})
        except (OSError, subprocess.SubprocessError):
            continue
        if r.returncode == 0 and package in r.stdout.split(":")[0]:
            return kind
    return ""


def install_kind(me, package):
    """'appimage', 'arch', 'deb', 'rpm', 'git' or 'copy' for the file `me`."""
    if appimage():
        return "appimage"
    me = os.path.realpath(me)
    if me.startswith(("/usr/", "/opt/")):
        kind = _owner(me, package)
        if kind:
            return kind
    here = os.path.dirname(me)
    for folder in (here, os.path.dirname(here)):
        if os.path.exists(os.path.join(folder, ".git")):
            return "git"
    return "copy"


def appimage():
    """The .AppImage file this program runs from, or ''. The variable alone is
    not proof: another AppImage that started this one leaves it behind."""
    path, mount = os.environ.get("APPIMAGE", ""), os.environ.get("APPDIR", "")
    here = os.path.realpath(__file__)
    if path and os.path.isfile(path) and mount and here.startswith(
            os.path.realpath(mount) + os.sep):
        return path
    return ""


def _open(url, agent):
    return urllib.request.urlopen(
        urllib.request.Request(url, headers={"User-Agent": agent}),
        timeout=TIMEOUT)


def release_files(bases, agent, sums="SHA256SUMS"):
    """(base url, {file: sha256}) from the first release folder that answers."""
    last = ""
    for base in bases:
        try:
            with _open(f"{base}/{sums}", agent) as fh:
                text = fh.read(256 * 1024).decode("utf-8", "replace")
        except (OSError, ValueError) as e:
            last = str(e)
            continue
        files = {}
        for line in text.splitlines():
            part = line.split()
            name = part[1].lstrip("*").removeprefix("./") if len(part) == 2 else ""
            if len(part) == 2 and len(part[0]) == 64 and "/" not in name:
                files[name] = part[0].lower()
        if files:
            return base, files
    raise UpdateError(f"Could not read the list of files of the release. {last}".strip())


def download(url, dest, sha256, agent, progress=None):
    """Download to `dest` and refuse it when the sha256 is another one."""
    h = hashlib.sha256()
    try:
        with _open(url, agent) as fh, open(dest, "wb") as out:
            total, got = int(fh.headers.get("Content-Length") or 0), 0
            while True:
                block = fh.read(256 * 1024)
                if not block:
                    break
                out.write(block)
                h.update(block)
                got += len(block)
                if progress:
                    progress(got, total)
    except (OSError, ValueError) as e:
        raise UpdateError(f"The download failed: {e}") from e
    if h.hexdigest() != sha256:
        raise UpdateError("The downloaded file does not match its SHA256, "
                          "nothing was installed.")
    os.chmod(dest, 0o644)


def package_kind():
    """The kind of package this system installs, '' when there is none."""
    for kind, tool in (("arch", "pacman"), ("deb", "apt-get"), ("rpm", "dnf"),
                       ("rpm", "zypper"), ("rpm", "yum")):
        if shutil.which(tool):
            return kind
    return ""


def install_package(kind, *paths, overwrite=""):
    """Hand the package to the system's package manager, as root by pkexec.
    `overwrite`: files a script put there before, for pacman to take over."""
    if not shutil.which("pkexec"):
        raise UpdateError("pkexec (polkit) is not installed, so the update "
                          "cannot ask for the password.")
    if kind == "arch":
        cmd = ["pacman", "-U", "--noconfirm",
               *(["--overwrite", overwrite] if overwrite else []), *paths]
    elif kind == "deb":
        cmd = ["apt-get", "install", "-y", *paths]
    elif os.path.exists("/run/ostree-booted"):
        cmd = ["rpm-ostree", "install", "-y", *paths]
    elif shutil.which("dnf"):
        cmd = ["dnf", "install", "-y", *paths]
    elif shutil.which("zypper"):
        cmd = ["zypper", "--non-interactive", "install",
               "--allow-unsigned-rpm", *paths]
    else:
        cmd = ["yum", "install", "-y", *paths]
    cmd = ["pkexec", *cmd]
    if _no_new_privs():
        cmd = ["systemd-run", "--user", "--wait", "--pipe", "--collect",
               "--quiet", *cmd]
    r = subprocess.run(cmd, stdin=subprocess.DEVNULL,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                       errors="replace")
    if r.returncode in (126, 127):
        raise UpdateError("The password was not given, nothing was changed.")
    if r.returncode:
        tail = "\n".join(r.stdout.strip().splitlines()[-6:])
        raise UpdateError(f"The package manager gave an error:\n{tail}")


def replace_file(new, old, mode=None):
    """Swap `old` for `new` in one step; a running program keeps its old file."""
    old = os.path.realpath(old)
    tmp = old + ".new"
    try:
        shutil.copyfile(new, tmp)
        os.chmod(tmp, mode if mode is not None else os.stat(old).st_mode & 0o777)
        os.replace(tmp, old)
    except OSError as e:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise UpdateError(f"Could not write {old}: {e.strerror or e}") from e


def _no_new_privs():
    """A systemd service with NoNewPrivileges: pkexec cannot work from inside."""
    try:
        with open("/proc/self/status") as fh:
            return any(l.split() == ["NoNewPrivs:", "1"] for l in fh)
    except OSError:
        return False


def workdir():
    base = None
    if _no_new_privs():         # such a service may have a /tmp of its own too
        base = os.path.expanduser("~/.cache")
        os.makedirs(base, exist_ok=True)
    d = tempfile.mkdtemp(prefix="update-", dir=base)
    os.chmod(d, 0o755)          # apt reads the package as its own user
    return d


def clean_env():
    """The environment for the new program: what the AppImage set is taken out."""
    env = dict(os.environ)
    if appimage():
        for k in ("PYTHONHOME", "PYTHONPATH", "LD_LIBRARY_PATH", "APPDIR",
                  "APPIMAGE", "ARGV0", "OWD"):
            env.pop(k, None)
    return env


def restart(argv):
    """Become the new program, in this same process. Call it after Qt is done."""
    sys.stdout.flush()
    try:
        os.execve(argv[0], argv, clean_env())
    except OSError as e:
        print(f"could not start again: {e}", file=sys.stderr)
