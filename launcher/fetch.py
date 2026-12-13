"""
Get: download one LEAPP's Windows release from GitHub, check it, and put it in the tools folder.

Nothing here runs until the person asks for a tool. The file is checked against the SHA-256 that
GitHub publishes for it in the release's own description. SHA256SUMS.txt is not downloaded: GitHub
would count it as another download of the tool.
"""

import hashlib
import http.client
import json
import os
import platform
import shutil
import ssl
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

from launcher.programs import NOTE

API = "https://api.github.com"
HEADERS = {"User-Agent": "LEAPP-Launcher", "Accept": "application/vnd.github+json"}
TIMEOUT = 30
CHUNK = 256 * 1024
WORK = ".get-"  # the start of the name of a folder a download works in
ABANDONED = 24 * 3600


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


def pick(release, arm):
    """ The Windows portable zip of a release. On ARM the x64 one when there is no other, which
    Windows 11 on ARM runs. """
    assets = {str(asset.get("name", "")).lower(): asset for asset in release.get("assets", [])}
    for kind in (("arm64", "x64") if arm else ("x64",)):
        for name, asset in assets.items():
            if name.endswith(f"-windows-{kind}-portable.zip"):
                return asset
    raise GetError("Its latest release has no Windows download.")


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


def _place(new, home):
    """ Put the new copy's files in the tool's folder. Anything else there, such as a report saved
    in it, stays. The files replaced are kept until every new one is in place. """
    old = Path(tempfile.mkdtemp(prefix=WORK, dir=home.parent)) / "old"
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
        raise GetError("The copy already there is in use. Close it and try again."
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


def get(tool, folder, stop, progress, api=API, arm=None):
    """ Download, check and install one tool. Returns the version installed.
    stop is a threading.Event. Raises Cancelled or GetError, and then leaves nothing behind. """
    folder = Path(folder)
    arm = platform.machine().lower() in ("arm64", "aarch64") if arm is None else arm
    work = None
    try:
        with _open(f"{api}/repos/{tool.repo}/releases/latest") as answer:
            release = json.load(answer)
        asset = pick(release, arm)
        wanted = expected_hash(asset)
        if api == API and not asset["browser_download_url"].startswith("https://github.com/"):
            raise GetError("The release points to a site that is not GitHub. Nothing was downloaded.")
        if stop.is_set():
            raise Cancelled
        folder.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix=WORK, dir=folder))
        archive, new = work / "download.zip", work / "new"
        if _download(asset, archive, stop, progress) != wanted:
            raise GetError("The download did not match its published checksum, so it was deleted.")
        new.mkdir()
        _unpack(archive, new, tool)
        version = str(release.get("tag_name", "")).removeprefix("v")
        (new / NOTE).write_text(json.dumps(
            {"tool": tool.name, "version": version, "file": asset["name"], "sha256": wanted},
            indent=2), encoding="utf-8")
        if stop.is_set():
            raise Cancelled
        _place(new, folder / tool.name)
        return version
    except urllib.error.HTTPError as error:
        raise GetError(_refusal(error)) from error
    except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException) as error:
        raise GetError("GitHub could not be reached. Check the connection.") from error
    except PermissionError as error:
        raise GetError("This folder cannot be written to. Choose another in Settings.") from error
    except zipfile.BadZipFile as error:
        raise GetError("The download is not a readable zip. It was deleted.") from error
    except (OSError, ValueError, KeyError) as error:
        raise GetError(f"The download could not be saved ({type(error).__name__}).") from error
    finally:
        if work:
            shutil.rmtree(work, ignore_errors=True)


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
