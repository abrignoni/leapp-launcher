""" Finding the LEAPPs and LAVA on this computer, and opening them. """

import json
import os
import plistlib
import re
import shlex
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from xml.parsers.expat import ExpatError

from launcher.tools import LAVA_BUNDLE_ID, TOOLS

NOTE = "launcher-download.json"  # what Get leaves beside a tool it downloaded
IN_FOLDER_NAME = re.compile(r"-(\d+(?:\.\d+)+)")  # iLEAPP-2026.5.0-windows-x64-portable

# Set by the window's own bundle and by Python; a LEAPP must not inherit them.
OWN_ENVIRONMENT = ("TCL_LIBRARY", "TK_LIBRARY", "TCLLIBPATH", "PYTHONHOME", "PYTHONPATH")


@dataclass(frozen=True)
class Found:
    """ A program on this computer. version is empty when nothing states it. """
    path: Path
    version: str = ""


def order(version):
    """ A version as numbers to compare: 2026.10.0 comes after 2026.5.0. """
    return [int(part) for part in re.findall(r"\d+", version)]


def _version_beside(program):
    """ The version of a Windows copy: from Get's note, or from the name of the release's zip. """
    try:
        return str(json.loads((program.parent / NOTE).read_text(encoding="utf-8"))["version"])
    except (OSError, ValueError, KeyError, TypeError):
        match = IN_FOLDER_NAME.search(program.parent.name)
        return match[1] if match else ""


def _children(folder):
    try:
        return sorted(folder.iterdir())
    except OSError:
        return []


def _find_windows(folder):
    """ The tools' .exe files in the folder and in the folders directly in it. """
    wanted = {f"{tool.id}.exe": tool.id for tool in TOOLS}
    found = {}
    top = _children(folder)
    for place in [top, *(_children(entry) for entry in top
                         if not entry.name.startswith(".") and entry.is_dir())]:
        for entry in place:
            tool_id = wanted.get(entry.name.lower())
            if tool_id and entry.is_file():
                copy = Found(entry, _version_beside(entry))
                if tool_id not in found or order(copy.version) > order(found[tool_id].version):
                    found[tool_id] = copy
    return found


def _find_mac(folders):
    """ The apps, told apart by the identifier in each bundle, never by name. """
    wanted = {bundle: tool.id for tool in TOOLS for bundle in tool.bundle_ids}
    wanted[LAVA_BUNDLE_ID] = "lava"
    names = {**{tool.id: tool.name for tool in TOOLS}, "lava": "LAVA"}
    found, best = {}, {}
    for app in (entry for folder in folders for entry in _children(folder)
                if entry.suffix == ".app"):
        try:
            info = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
            tool_id = wanted.get(info.get("CFBundleIdentifier"))
        except (OSError, ValueError, AttributeError, TypeError, ExpatError):
            continue  # another program's damaged file must not hide the LEAPPs
        if tool_id:
            copy = Found(app, str(info.get("CFBundleShortVersionString", "")))
            # A renamed copy, such as a test build, comes after the one with the program's name.
            rank = (app.stem == names[tool_id], order(copy.version))
            if tool_id not in found or rank > best[tool_id]:
                found[tool_id], best[tool_id] = copy, rank
    return found


def _lava_windows():
    """ LAVA as its installer leaves it, or where it registered itself for lava:// links. """
    places = [Path(os.environ[name], *rest) for name, rest in (
        ("LOCALAPPDATA", ("Programs", "LAVA", "LAVA.exe")), ("PROGRAMFILES", ("LAVA", "LAVA.exe")))
              if os.environ.get(name)]
    try:
        import winreg  # pylint: disable=import-outside-toplevel
        command = winreg.QueryValue(winreg.HKEY_CURRENT_USER,
                                    r"Software\Classes\lava\shell\open\command")
        places += [Path(part.strip('"')) for part in shlex.split(command, posix=False)[:1]]
    except (ImportError, OSError, ValueError):
        pass
    return next((Found(place) for place in places
                 if place.name.lower() == "lava.exe" and place.is_file()), None)


def find(folder, platform=sys.platform):
    """ {tool id: Found} for what is on this computer, "lava" included. """
    if platform == "darwin":
        return _find_mac([Path("/Applications"), Path.home() / "Applications", folder])
    found = _find_windows(folder)
    lava = _lava_windows()
    return {**found, "lava": lava} if lava else found


def clean_environment():
    """ This program's environment without what its own packaging added. """
    environment = {key: value for key, value in os.environ.items()
                   if key not in OWN_ENVIRONMENT and not key.startswith("_PYI")}
    environment["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return environment


def start(program, *files, platform=sys.platform):
    """ Open a program in its own window and return the process that lasts as long as it does.
    With no argument a LEAPP opens its window; only LAVA is ever given a file. """
    if platform == "darwin":
        command = ["/usr/bin/open", "-W", "-a", str(program), *map(str, files)]
        return subprocess.Popen(command, env=clean_environment(), stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                start_new_session=True)
    if getattr(sys, "frozen", False) and sys.platform == "win32":
        import ctypes  # pylint: disable=import-outside-toplevel
        # A packaged program makes Windows look for libraries in its own unpacked folder, and
        # a program it starts would inherit that.
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    # The LEAPPs are console programs. Give each a console with no window: with a window, the
    # Windows 11 terminal stays open beside the tool (seen with VLEAPP 2026.5.0).
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.Popen([str(program), *map(str, files)], env=clean_environment(),
                            cwd=Path(program).parent, creationflags=flags)
