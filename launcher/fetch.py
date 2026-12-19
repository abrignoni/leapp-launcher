"""
Get: download one LEAPP's release from GitHub, check it, and put it in the tools folder. LAVA comes the
same way, except on Windows: there its installer is checked and run.

Nothing here runs until the person asks for a tool. The file is checked against the SHA-256 that
GitHub publishes for it in the release's own description. SHA256SUMS.txt is not downloaded: GitHub
would count it as another download of the tool.
"""

import hashlib
import http.client
import json
import os
import platform
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

from launcher.programs import NOTE, clean_environment, find_mac, release_dll_directory

API = "https://api.github.com"
HEADERS = {"User-Agent": "LEAPP-Launcher", "Accept": "application/vnd.github+json"}
TIMEOUT = 30
CHUNK = 256 * 1024
WORK = ".get-"  # the start of the name of a folder a download works in
ABANDONED = 24 * 3600
# The names of the downloads. LAVA names its own: LAVA-2026.1.3-macOS-Apple_Silicon.dmg,
# LAVA-2026.1.3-Windows_x64-Setup.exe.
FILES = {"win32": "-windows-{}-portable.zip", "darwin": "-macos-{}.dmg"}
LAVA_FILES = {"win32": "-windows_{}-setup.exe", "darwin": "-macos-{}.dmg"}
LAVA_KINDS = {"darwin": {"arm64": "apple_silicon", "x64": "mac_intel"}}
# Who signs LAVA's Windows installer, through Azure Artifact Signing, from the release after
# 2026.1.3. That release's two installers were not signed: they are known by their SHA-256, as GitHub
# publishes it, and every other unsigned installer is refused.
SIGNER = "Alexis Brignoni"
UNSIGNED = frozenset((
    "06f2f3f5c46b4f1ad78ed49f8b902f8833dfc656db0f0fdec4ae1a3670c36337",  # LAVA-2026.1.3-Windows_x64-Setup.exe
    "672d00980155a7f1ab886abab7159fba0b8269b7ecdee9e38f46e6910c4172da",  # LAVA-2026.1.3-Windows_arm64-Setup.exe
))
SYSTEM32 = Path(os.environ.get("SYSTEMROOT", r"C:\Windows"), "System32")


class Cancelled(Exception):
    """ The person stopped the download. """


class GetError(Exception):
    """ A download that did not end in an installed tool, in words for the person. """


class NoRelease(GetError):
    """ The repository has no release. """


def secure():
    """ How a server proves who it is. Windows has its own list of authorities; a packaged Mac app
    finds none, so it brings certifi's. """
    context = ssl.create_default_context()
    if sys.platform == "darwin":
        import certifi  # pylint: disable=import-outside-toplevel
        context.load_verify_locations(certifi.where())
    return context


def _open(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=TIMEOUT,
                                  context=secure())


def pick(release, arm, platform_name, tool_id=""):
    """ The portable zip of a release for Windows, the disk image for a Mac, and LAVA's installer for
    Windows. On ARM the x64 one when there is no other, which Windows 11 on ARM and Rosetta run. """
    lava = tool_id == "lava"
    end = (LAVA_FILES if lava else FILES).get(platform_name)
    assets = {str(asset.get("name", "")).lower(): asset for asset in release.get("assets", [])}
    for kind in (("arm64", "x64") if arm else ("x64",)):
        word = LAVA_KINDS.get(platform_name, {}).get(kind, kind) if lava else kind
        for name, asset in assets.items():
            if end and name.endswith(end.format(word)):
                return asset
    raise GetError("Its latest release has no download for this computer.")


def expected_hash(asset):
    """ The SHA-256 GitHub publishes for the file. """
    kind, _, value = str(asset.get("digest") or "").lower().partition(":")
    if kind != "sha256" or len(value) != 64 or set(value) - set("0123456789abcdef"):
        raise GetError("GitHub has no checksum for this file, so it was not downloaded.")
    return value


def _download(asset, target, stop, progress):
    """ Save the file, telling progress(done, total), and return its SHA-256. """
    total, done, sha = int(asset.get("size") or 0), 0, hashlib.sha256()
    with _open(asset["browser_download_url"]) as answer, open(target, "wb") as file:
        while chunk := answer.read(CHUNK):
            if stop.is_set():
                raise Cancelled
            file.write(chunk)
            sha.update(chunk)
            done += len(chunk)
            progress(done, total)
    if total and done < total:
        raise GetError("The connection ended before the download did. Try again.")
    return sha.hexdigest()


def _unpack(archive, target, tool):
    """ Unpack the zip, refusing a name that would leave the folder. """
    with zipfile.ZipFile(archive) as bundle:
        for name in bundle.namelist():
            inside = PurePosixPath(name.replace("\\", "/"))
            if inside.is_absolute() or ".." in inside.parts or ":" in name:
                raise GetError("The download holds a file name that is not safe. It was deleted.")
        bundle.extractall(target)
    if not any(entry.name.lower() == f"{tool.id}.exe" for entry in target.iterdir()):
        raise GetError(f"The download does not hold {tool.name}. It was deleted.")


def _run(*command):
    """ Run one of macOS's own programs and tell whether it worked. """
    return subprocess.run(command, env=clean_environment(), stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                          check=False).returncode == 0


def _accepted(app):
    """ Whether macOS would let this app run. It only asks by itself about a file that a browser
    marked as downloaded, and this one carries no such mark. """
    return _run("/usr/sbin/spctl", "--assess", "--type", "execute", str(app))


def _unpack_mac(image, target, tool):
    """ Copy the app out of the disk image to target. """
    disk = image.parent / "disk"
    disk.mkdir()
    if not _run("/usr/bin/hdiutil", "attach", "-readonly", "-nobrowse", "-noautoopen",
                "-mountpoint", str(disk), str(image)):
        raise GetError("The download is not a readable disk image. It was deleted.")
    try:
        app = find_mac([disk]).get(tool.id)
        if not app:
            raise GetError(f"The download does not hold {tool.name}. It was deleted.")
        if not _run("/usr/bin/ditto", str(app.path), str(target)):
            raise GetError("The app could not be copied out of the download. Is the disk full?")
    finally:
        if not _run("/usr/bin/hdiutil", "detach", str(disk)):  # something is still looking at it
            _run("/usr/bin/hdiutil", "detach", "-force", str(disk))
    if not _accepted(target):
        raise GetError("macOS does not accept the app in the download. It was deleted.")


def _windows(program, *arguments):
    """ Run one of Windows' own programs with no window, and return its exit code and output. """
    done = subprocess.run([str(SYSTEM32 / program), *arguments], env=clean_environment(),
                          stdin=subprocess.DEVNULL, capture_output=True, check=False,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return done.returncode, done.stdout.decode("utf-8", "replace")


def signature(file):
    """ Windows' verdict on a file's signature, and who signed it: ("Valid", "CN=..."), or
    ("NotSigned", ""). The path reaches PowerShell in the environment, never in the command. """
    script = ("$s = Get-AuthenticodeSignature -LiteralPath $env:LAUNCHER_CHECK; "
              "[string]$s.Status; [string]$s.SignerCertificate.Subject")
    environment = {**clean_environment(), "LAUNCHER_CHECK": str(file)}
    done = subprocess.run([str(SYSTEM32 / "WindowsPowerShell" / "v1.0" / "powershell.exe"),
                           "-NoProfile", "-NonInteractive", "-Command", script],
                          env=environment, stdin=subprocess.DEVNULL, capture_output=True,
                          check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    lines = done.stdout.decode("utf-8", "replace").splitlines() + ["", ""]
    if done.returncode:
        raise GetError("Windows could not check the installer's signature, so it was not run.")
    return lines[0].strip(), lines[1].strip()


def common_name(subject):
    """ The CN of a certificate's subject, such as "CN=Alexis Brignoni, O=Alexis Brignoni, C=US". """
    match = re.search(r'(?:^|,)\s*CN=("(?:[^"]|"")*"|[^,]*)', subject)
    if not match:
        return ""
    name = match[1].strip()
    return name[1:-1].replace('""', '"') if name.startswith('"') else name


def check_signer(status, subject, sha256):
    """ Refuse an installer signed by anyone else, or with a broken signature. An unsigned one is
    run only when it is one of the installers from before LAVA's were signed. """
    if status == "Valid" and common_name(subject) == SIGNER:
        return
    if status == "Valid":
        raise GetError(f"The installer is signed by someone other than {SIGNER}. It was deleted.")
    if status == "NotSigned" and sha256 in UNSIGNED:
        return
    if status == "NotSigned":
        raise GetError("The installer is not signed. It was deleted.")
    raise GetError(f"Windows does not accept the installer's signature ({status or 'no answer'}). "
                   "It was deleted.")


def _refuse_running_windows(tool):
    """ Stop while the program runs: its installer would close it, and anything not saved in it. """
    code, listed = _windows("tasklist.exe", "/FI", f"IMAGENAME eq {tool.name}.exe", "/FO", "CSV", "/NH")
    if code == 0 and f'"{tool.name.lower()}.exe"' in listed.lower():
        raise GetError(f"{tool.name} is open. Close it and try again.")


def _install(setup, tool):
    """ Run the installer for this account only, with no questions, and wait for it. It is what
    registers lava:// links and .lava files, which a copied folder would not do. """
    release_dll_directory()
    done = subprocess.run([str(setup), "/S", "/currentuser"], env=clean_environment(),
                          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, check=False)
    if done.returncode:
        raise GetError(f"{tool.name}'s installer stopped (code {done.returncode}). It was deleted.")


def _check_and_install(setup, tool, sha256, stop, installing):
    """ Run LAVA's installer once its signature is accepted and LAVA is not open. sha256 is the one
    the file was found to have. """
    check_signer(*signature(setup), sha256)
    if stop.is_set():
        raise Cancelled
    _refuse_running_windows(tool)  # it may have been opened during the download
    installing()
    _install(setup, tool)


def _refuse_open(app):
    """ Stop when a program inside this app is running: a Mac would let it be replaced. """
    listed = subprocess.run(["/bin/ps", "-axo", "comm="], stdin=subprocess.DEVNULL, check=False,
                            capture_output=True).stdout.decode("utf-8", "replace")
    inside = (f"{app}/", f"{app.resolve()}/")
    if any(line.startswith(inside) for line in listed.splitlines()):
        raise GetError("The app is open. Close it and try again.")


def _move(source, target):
    """ Move a file or a folder. On Windows a scanner can hold a new file for a moment. """
    for tries_left in (4, 3, 2, 1, 0):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if os.name != "nt" or not tries_left:
                raise
            time.sleep(0.5)


def _place(new, home, beside):
    """ Put the new copy's files in the tool's folder. Anything else there, such as a report saved
    in it, stays. The files replaced are kept in the folder beside until every new one is in place. """
    old = Path(tempfile.mkdtemp(prefix=WORK, dir=beside)) / "old"
    old.mkdir()
    home.mkdir(exist_ok=True)
    aside, placed = [], []
    try:
        for entry in sorted(new.iterdir()):
            target = home / entry.name
            if target.exists():
                _move(target, old / entry.name)
                aside.append(entry.name)
            _move(entry, target)
            placed.append(entry.name)
    except OSError as error:
        try:
            for name in placed:
                _move(home / name, new / name)
            for name in aside:
                _move(old / name, home / name)
        except OSError as worse:
            raise GetError(f"The older copy could not be put back. It is in {old}.") from worse
        shutil.rmtree(old.parent, ignore_errors=True)
        if not any(home.iterdir()):
            home.rmdir()
        raise GetError("The copy already there is in use, or this account may not replace it."
                       if isinstance(error, PermissionError) else
                       "The new copy could not be put in place.") from error
    try:
        _move(old, old.parent / "replaced")  # no longer the only copy
        shutil.rmtree(old.parent, ignore_errors=True)
    except OSError:
        pass  # the new copy is in place; only the replaced files stay behind


def _refusal(error):
    if error.code in (403, 429):
        return "GitHub is limiting requests from this network. Try again later."
    return f"GitHub answered with error {error.code}."


def latest_version(tool, api=API):
    """ The version of a tool's latest release. No file is downloaded, so it is not counted as a
    download of the tool. """
    try:
        with _open(f"{api}/repos/{tool.repo}/releases/latest") as answer:
            return str(json.load(answer)["tag_name"]).removeprefix("v")
    except urllib.error.HTTPError as error:
        raise (NoRelease if error.code == 404 else GetError)(_refusal(error)) from error
    except (OSError, http.client.HTTPException) as error:
        raise GetError("GitHub could not be reached. Check the connection.") from error
    except (ValueError, KeyError, TypeError) as error:
        raise GetError("GitHub's answer could not be read.") from error


def get(tool, folder, stop, progress, api=API, arm=None, platform_name=sys.platform, here=None,
        installing=lambda: None):
    """ Download, check and install one tool. Returns the version installed.
    stop is a threading.Event. here is the copy already on this computer: a Mac app is replaced where
    it is, not in the folder. installing() is told when LAVA's Windows installer starts, which cannot
    be stopped. Raises Cancelled or GetError, and then leaves nothing behind. """
    mac = platform_name == "darwin"
    setup = tool.id == "lava" and not mac
    app = (here or Path(folder) / f"{tool.name}.app") if mac else None
    folder = app.parent if mac else Path(folder)
    arm = platform.machine().lower() in ("arm64", "aarch64") if arm is None else arm
    work = None
    try:
        if mac:
            _refuse_open(app)
        elif setup:
            _refuse_running_windows(tool)
        with _open(f"{api}/repos/{tool.repo}/releases/latest") as answer:
            release = json.load(answer)
        asset = pick(release, arm, platform_name, tool.id)
        wanted = expected_hash(asset)
        if api == API and not asset["browser_download_url"].startswith("https://github.com/"):
            raise GetError("The release points to a site that is not GitHub. Nothing was downloaded.")
        if stop.is_set():
            raise Cancelled
        folder.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix=WORK, dir=folder))
        # Windows runs a file with no extension as a program only when it ends in .exe.
        archive, new = work / ("setup.exe" if setup else "download"), work / "new"
        if _download(asset, archive, stop, progress) != wanted:
            raise GetError("The download did not match its published checksum, so it was deleted.")
        version = str(release.get("tag_name", "")).removeprefix("v")
        if setup:
            _check_and_install(archive, tool, wanted, stop, installing)
            return version
        new.mkdir()
        if mac:
            _unpack_mac(archive, new / app.name, tool)  # the app itself states its version
        else:
            _unpack(archive, new, tool)
            (new / NOTE).write_text(json.dumps(
                {"tool": tool.name, "version": version, "file": asset["name"], "sha256": wanted},
                indent=2), encoding="utf-8")
        if stop.is_set():
            raise Cancelled
        if mac:  # it may have been opened during the download
            _refuse_open(app)
        _place(new, folder if mac else folder / tool.name, folder)
        return version
    except urllib.error.HTTPError as error:
        raise GetError(_refusal(error)) from error
    except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException) as error:
        raise GetError("GitHub could not be reached. Check the connection.") from error
    except PermissionError as error:
        raise GetError("This account may not replace the copy already there." if mac and here else
                       "This folder cannot be written to. Choose another in Settings.") from error
    except zipfile.BadZipFile as error:
        raise GetError("The download is not a readable zip. It was deleted.") from error
    except (OSError, ValueError, KeyError) as error:
        raise GetError(f"The download could not be saved ({type(error).__name__}).") from error
    finally:
        if work:
            _remove(work)


def _remove(work):
    """ Delete a working folder. On Windows a program that has just run, such as LAVA's installer,
    stays locked for a moment after it ends (seen with LAVA 2026.1.3 on Windows 11). """
    for tries_left in range(20, -1, -1):
        shutil.rmtree(work, ignore_errors=True)
        if os.name != "nt" or not tries_left or not work.exists():
            return
        time.sleep(0.5)


def clear_abandoned(folder):
    """ Delete working folders a download left more than a day ago, as after a power cut. One that
    still holds an older copy of a tool is left alone. """
    try:
        entries = [entry for entry in Path(folder).iterdir() if entry.name.startswith(WORK)]
    except OSError:
        return
    for entry in entries:
        try:
            if time.time() - entry.stat().st_mtime > ABANDONED and not (entry / "old").exists():
                shutil.rmtree(entry, ignore_errors=True)
        except OSError:
            continue
