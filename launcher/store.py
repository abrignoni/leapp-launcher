"""
What is kept between two starts: this launcher's own settings, and the history the LEAPPs share.

The history belongs to the LEAPPs (leapp_functions/app/history.py in each of them). This module
only reads history.json. In settings.json it changes history_enabled and leaves every other value
as it is.
"""

import json
import os
import sys
from datetime import datetime
from pathlib import Path

SCHEMA_VERSION = 1


def shared_folder():
    """ The folder the LEAPPs share. LEAPP_LAUNCHER_HOME replaces it, for tests. """
    if os.environ.get("LEAPP_LAUNCHER_HOME"):
        return Path(os.environ["LEAPP_LAUNCHER_HOME"])
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "LEAPP"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "LEAPP"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "LEAPP"


def _read(path):
    """ The object in a JSON file, empty when there is no file. An unreadable file raises. """
    try:
        with open(path, encoding="utf-8") as file:
            data = json.load(file)
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict):
        raise ValueError(f"{path.name} does not hold an object")
    return data


def _read_or_empty(path):
    try:
        return _read(path)
    except (OSError, ValueError):
        return {}


def _write(path, data):
    """ Write beside the file, then move over it, so a reader never sees half a file. """
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f".tmp.{os.getpid()}")
    try:
        with open(temporary, "w", encoding="utf-8") as file:
            json.dump(data, file, indent=2)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _own():
    return shared_folder() / "launcher.json"


def get(key, default=None):
    """ One of this launcher's own settings. """
    return _read_or_empty(_own()).get(key, default)


def put(key, value):
    """ Keep one of this launcher's own settings. """
    _write(_own(), {**_read_or_empty(_own()), key: value})


def tools_folder():
    """ Where Get saves, and where copied tools are looked for. """
    chosen = get("folder")
    if isinstance(chosen, str) and chosen:
        return Path(chosen)
    if sys.platform == "darwin":  # a standard account cannot write to the shared one
        shared = Path("/Applications")
        return shared if os.access(shared, os.W_OK) else Path.home() / "Applications"
    return Path.home() / "LEAPPs"


def history_on():
    """ Whether the LEAPPs keep a history. """
    return _read_or_empty(shared_folder() / "settings.json").get("history_enabled") is True


def set_history(on):
    """ Turn the shared history on or off for every LEAPP. Raises rather than overwrite a
    settings file it cannot read: it holds the other tools' settings too. """
    path = shared_folder() / "settings.json"
    settings = _read(path)
    settings["schema_version"] = settings.get("schema_version", SCHEMA_VERSION)
    settings["history_enabled"] = on
    settings.setdefault("path_history_limit", 10)
    settings.setdefault("run_history_limit", 20)
    _write(path, settings)


def recent_runs():
    """ The finished runs the LEAPPs recorded, newest first: tool id, .lava path, local time. """
    if not history_on():
        return []
    runs = _read_or_empty(shared_folder() / "history.json").get("runs")
    found = []
    for run in runs if isinstance(runs, list) else []:
        if not isinstance(run, dict) or not isinstance(run.get("lava_file_path"), str):
            continue
        try:
            when = datetime.fromisoformat(str(run.get("recorded_at")).replace("Z", "+00:00"))
            when = when.astimezone() if when.tzinfo else None
        except (ValueError, OverflowError, OSError):
            when = None
        found.append((str(run.get("leapp_id", "")).lower(), Path(run["lava_file_path"]), when))
    return found


def describe_time(when, now=None):
    """ "Today, 10:42", "Yesterday, 16:05" or "10 December". """
    if when is None:
        return "Time not recorded"
    now = now or datetime.now().astimezone()
    days = (now.date() - when.date()).days
    if days in (0, 1):
        return f"{'Today' if days == 0 else 'Yesterday'}, {when:%H:%M}"
    return f"{when.day} {when:%B}" + ("" if when.year == now.year else f" {when.year}")


def report_name(lava_file, tool_id=""):
    """ The case number given to the run, or the name of the report's folder. For GLEAPP, whose
    report folders are all called lava, the name of the case. None when the
    report cannot be reached now, as on a drive that is not connected. """
    try:
        data = _read(lava_file)
        if not data:
            return None
    except OSError:
        return None
    except ValueError:
        data = {}
    case = data.get("case_data")
    number = case.get("Case Number") if isinstance(case, dict) else None
    if not number and tool_id == "gleapp":
        number = data.get("param_input")  # the case's name there; a path in the other five
    return str(number).strip() if number and str(number).strip() else lava_file.parent.name
