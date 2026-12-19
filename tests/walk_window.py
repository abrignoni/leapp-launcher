"""
Walk through the real window with a stand-in for GitHub and a private settings folder.

    python -m tests.walk_window [FOLDER]     FOLDER: save a picture of each step there

Not part of the unit tests: it needs a screen. No LEAPP and no web page is opened.
"""

import faulthandler
import json
import os
import subprocess
import sys
import tempfile
import time
import tkinter as tk
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

HOME = tempfile.TemporaryDirectory()
os.environ["LEAPP_LAUNCHER_HOME"] = HOME.name

from PIL import ImageGrab  # noqa: E402 pylint: disable=wrong-import-position

from launcher import VERSION, fetch, programs, store  # noqa: E402 pylint: disable=wrong-import-position
from launcher.programs import Found  # noqa: E402 pylint: disable=wrong-import-position
from launcher.tools import ITSELF, TOOLS  # noqa: E402 pylint: disable=wrong-import-position
from launcher.window import Launcher  # noqa: E402 pylint: disable=wrong-import-position
from tests.fake_github import FakeGitHub, make_zip  # noqa: E402 pylint: disable=wrong-import-position

ROOT = Path(HOME.name)
PICTURES = Path(sys.argv[1]) if len(sys.argv) > 1 else None
OPENED, PAGES, LAVA, OWN, SIZES = [], [], [], [], {}


class Process:
    """ A program that stays open until told otherwise. """
    code = None

    def poll(self):
        """ As subprocess.Popen. """
        return self.code


def start(program, *files, platform):
    """ Note what would be opened. """
    OPENED.append((Path(program).name, *(Path(f).parent.name for f in files), platform))
    start.last = Process()
    return start.last


def newest(tool):
    """ The latest release of each tool. The launcher has none at first. """
    if tool is ITSELF:
        if not OWN:
            raise fetch.NoRelease("GitHub answered with error 404.")
        return OWN[-1]
    if tool.id == "lava":
        return "2026.1.4"
    return "9999.1.0" if tool.id in ("ileapp", "aleapp", "gleapp") else "2026.5.0"


def find(folder, platform):
    """ The real search, with LAVA once the walk has installed it. """
    lava = {"lava": Found(Path("LAVA.exe"), LAVA[-1])} if LAVA else {}
    return {**programs.find(folder, platform), **lava}


def install(_setup, _tool):
    """ Stand in for LAVA's installer, which takes a moment. """
    time.sleep(0.6)
    LAVA.append(install.version)


def wait(app, true, what, seconds=15):
    """ Run the window until something is true. """
    end = time.time() + seconds
    while not true():
        assert time.time() < end, f"waited for: {what} ({app.status})"
        app.update()
        time.sleep(0.01)
    app.update()


def labels(parent):
    """ Every label under a widget. """
    for child in parent.winfo_children():
        if isinstance(child, tk.Label):
            yield child
        yield from labels(child)


def controls(app):
    """ Every control on show. """
    return list(app._controls(app.body))  # pylint: disable=protected-access


def control(app, key):
    """ The control with this key. """
    return next(w for w in app._controls(app.body) if w.key == key)  # pylint: disable=protected-access


def keys(app):
    """ The controls on show. """
    return [w.key for w in app._controls(app.body)]  # pylint: disable=protected-access


def picture(app, name):
    """ Check that everything fits, and save a picture. """
    app.update()
    floor = app.winfo_rooty() + app.winfo_height()
    for widget in app._controls(app.body):  # pylint: disable=protected-access
        assert widget.winfo_rooty() + widget.winfo_height() <= floor - (
            0 if widget.key == "updates" else 41), (name, widget.key)
    for label in labels(app.body):
        if label["text"] and not label["wraplength"]:
            assert label.winfo_reqwidth() <= label.winfo_width() + 1, (name, "cut off", label["text"])
    for widget in controls(app):
        for item in widget.find_all():
            if widget.type(item) == "text":
                left, top, right, bottom = widget.bbox(item)
                assert left >= -2 and right <= widget.winfo_width() + 2 and top >= 0 and \
                    bottom <= widget.winfo_height(), (name, "cut off", widget.itemcget(item, "text"))
    # Going from one screen to another moves and resizes nothing they share.
    size = (app.winfo_width(), app.winfo_height())
    button = control(app, "settings")
    shared = [("settings", button.winfo_x(), button.winfo_y(), button.winfo_width())]
    shared += [("tile", w.winfo_width(), w.winfo_height()) for w in controls(app)
               if w.key.startswith("open-")]
    for part in shared:
        assert SIZES.setdefault((size, part[0]), part) == part, (name, SIZES[size, part[0]], part)
    if PICTURES:
        app.lift()
        app.update()
        time.sleep(0.3)
        if sys.platform == "win32":
            ImageGrab.grab().save(PICTURES / f"{name}.png")
            return
        box = f"{app.winfo_rootx()},{app.winfo_rooty()},{app.winfo_width()},{app.winfo_height()}"
        subprocess.run(["screencapture", "-x", f"-R{box}", str(PICTURES / f"{name}.png")], check=True)


def walk():
    """ The whole round. """
    faulthandler.dump_traceback_later(180, exit=True)  # never leave a window waiting
    tools = ROOT / "tools"
    store.put("folder", str(tools))
    with FakeGitHub(make_zip(["ileapp.exe"], 9_000_000), slow=0.01, tag="v9999.1.0") as slow, \
            FakeGitHub(b"x", digest="wrong") as wrong, \
            FakeGitHub(b"setup" * 1_000_000, "LAVA-2026.1.3-Windows_x64-Setup.exe", slow=0.02,
                       tag="v2026.1.3") as lava, \
            mock.patch.object(fetch, "signature", return_value=("Valid", "CN=Alexis Brignoni, C=US")), \
            mock.patch.object(fetch, "_refuse_running_windows"), \
            mock.patch.object(fetch, "_install", install):
        server = {"url": slow.url}

        def get(tool, *args, **more):
            return fetch.get(tool, *args, api=lava.url if tool.id == "lava" else server["url"],
                             arm=False, **more)

        app = Launcher("win32", find, start, get, PAGES.append, newest)
        app.attributes("-topmost", True)
        wait(app, lambda: app.scanned, "the first look")
        assert "get-gleapp" in keys(app) and "history" in keys(app)
        picture(app, "1-first-start")

        control(app, "get-ileapp").command()
        wait(app, lambda: app.getting["ileapp"]["done"] > 3_000_000, "some progress")
        picture(app, "2-first-download")
        control(app, "get-ileapp").command()
        wait(app, lambda: not app.getting, "the cancel")
        assert "cancelled" in app.status and "open-ileapp" not in keys(app)
        control(app, "get-ileapp").command()
        wait(app, lambda: "open-ileapp" in keys(app), "iLEAPP")
        assert "9999.1.0 matched" in app.status, app.status

        server["url"] = wrong.url
        control(app, "get-rleapp").command()
        wait(app, lambda: "rleapp" in app.failed, "the failure")
        failed = app.status
        server["url"] = slow.url
        control(app, "get-aleapp").command()
        wait(app, lambda: app.getting["aleapp"]["done"] > 4_000_000, "some progress")
        app.say(failed)
        picture(app, "3-getting")
        control(app, "get-aleapp").command()
        wait(app, lambda: not app.getting, "the cancel")

        # Space on a tile, as from the keyboard
        tile = control(app, "open-ileapp")
        tile.focus_force()
        app.update()
        tile.event_generate("<space>")
        app.update()
        assert OPENED == [("ileapp.exe", "win32")], OPENED
        tile = control(app, "open-ileapp")
        assert tile.badge and app.focus_get() is tile
        tile.command()  # a second click at once is the same click
        assert len(OPENED) == 1
        start.last.code = 3
        wait(app, lambda: "closed right after" in app.status, "the early end")
        assert not control(app, "open-ileapp").badge

        runs = []
        for index, (tool, name, ago) in enumerate((
                ("ileapp", "Sample phone A", timedelta(minutes=3)), ("aleapp", "Sample phone B", timedelta(days=1)),
                ("rleapp", "Sample account return", timedelta(days=3)),
                ("dleapp", "Sample laptop with a name much too long for the panel", timedelta(days=5)))):
            report = ROOT / f"report{index}" / "_lava_data.lava"
            report.parent.mkdir()
            report.write_text(json.dumps({"case_data": {"Case Number": name}}))
            runs.append({"leapp_id": tool, "lava_file_path": str(report),
                         "recorded_at": (datetime.now(timezone.utc) - ago).isoformat()})
        (ROOT / "history.json").write_text(json.dumps({"runs": runs}))
        control(app, "history").command()
        wait(app, lambda: sum(k.startswith("report-") for k in keys(app)) == 4, "the reports")
        first = next(k for k in keys(app) if k.startswith("report-"))
        control(app, first).command()
        assert "Get it first" in app.status
        assert control(app, "lava").text == "Get LAVA"
        install.version = "2026.1.3"
        control(app, "lava").command()
        wait(app, lambda: app.getting["lava"]["done"] > 2_000_000, "LAVA's progress")
        picture(app, "3a-lava-download")
        wait(app, lambda: app.getting.get("lava", {}).get("installing"), "LAVA's installer")
        assert control(app, "lava").text == "Installing" and not control(app, "lava").command
        picture(app, "3b-lava-installing")
        wait(app, lambda: "lava" in app.found and not app.getting, "LAVA")
        assert "LAVA 2026.1.3 matched" in app.status, app.status
        assert control(app, "lava").text == "Open LAVA 2026.1.3" and "lava-side" not in keys(app)
        assert not PAGES
        for count in range(2, 7):  # every number of installed tools has to fit
            for tool in TOOLS[:count]:
                (tools / tool.name).mkdir(exist_ok=True)
                (tools / tool.name / f"{tool.id}.exe").write_bytes(b"")
                (tools / tool.name / programs.NOTE).write_text('{"version": "2026.5.0"}')
            app.failed.clear()
            app.say("")
            app.scan()
            wait(app, lambda n=count: len(app.found) == n + 1, f"{count} tools")
            picture(app, f"4-{count}-tools")
            if count > 3:  # and at the smallest size of the window
                app.geometry("960x640")
                wait(app, lambda: app.drawn_size == (960, 640), "the smaller size")
                picture(app, f"4-{count}-tools-small")
                app.geometry("1000x720")
                wait(app, lambda: app.drawn_size == (1000, 720), "the usual size")
        control(app, first).command()
        assert OPENED[-1] == ("LAVA.exe", "report0", "win32"), OPENED
        app.started.clear()
        wait(app, lambda: app.found["ileapp"].version == "2026.5.0", "the older copy")
        control(app, "open-ileapp").command()
        picture(app, "5-all")
        # iLEAPP is open, ALEAPP and GLEAPP are not; all three have a newer release
        control(app, "updates").command()
        assert "updates" in keys(app) and app.checking
        wait(app, lambda: not app.checking, "the check")
        assert "newer" not in keys(app)  # no release of the launcher is not a problem to report
        assert sorted(app.updates) == ["aleapp", "gleapp", "ileapp", "lava"], app.updates
        assert app.status == "Newer: iLEAPP 9999.1.0, ALEAPP 9999.1.0, GLEAPP 9999.1.0, LAVA 2026.1.4."
        assert control(app, "lava-side").text == "Update"
        picture(app, "5a-updates")
        (tools / "ALEAPP" / programs.NOTE).unlink()  # as a copy someone put there
        app.scan()
        wait(app, lambda: not app.found["aleapp"].version, "the copy without a version")
        control(app, "updates").command()
        wait(app, lambda: not app.checking, "the second check")
        assert app.status == ("Newer: iLEAPP 9999.1.0, GLEAPP 9999.1.0, LAVA 2026.1.4. "
                              "Version here not known, latest is: ALEAPP 9999.1.0."), app.status
        install.version = "2026.1.4"
        control(app, "lava-side").command()  # LAVA has the report open
        assert "Close LAVA first" in app.status and not app.getting
        for process in app.running["lava"]:
            process.code = 0
        wait(app, lambda: "lava" not in app.running, "LAVA closing")
        control(app, "lava-side").command()
        wait(app, lambda: app.getting.get("lava", {}).get("done"), "LAVA's update")
        assert control(app, "lava-side").text == "Cancel"
        wait(app, lambda: app.found["lava"].version == "2026.1.4" and not app.getting, "LAVA's update")
        assert "lava-side" not in keys(app) and "lava" not in app.updates
        OWN.append("9999.0.0")
        control(app, "updates").command()
        wait(app, lambda: not app.checking, "the third check")
        picture(app, "5c-newer-launcher")
        control(app, "newer").command()
        assert PAGES[-1] == ITSELF.release_page
        OWN.append(VERSION)
        control(app, "updates").command()
        wait(app, lambda: not app.checking, "the fourth check")
        assert "newer" not in keys(app)
        control(app, "update-ileapp").command()
        assert "Close iLEAPP first" in app.status and not app.getting
        start.last.code = 0
        wait(app, lambda: not app.running.get("ileapp"), "iLEAPP closing")
        (tools / "iLEAPP" / "my report").mkdir()
        control(app, "update-ileapp").command()
        wait(app, lambda: app.getting["ileapp"]["done"] > 4_000_000, "some progress")
        before = len(OPENED)
        control(app, "open-ileapp").command()
        assert len(OPENED) == before and "being updated" in app.status
        picture(app, "5b-updating")
        control(app, "update-ileapp").command()
        wait(app, lambda: not app.getting, "the cancel")
        assert "update-ileapp" in keys(app) and app.found["ileapp"].version == "2026.5.0"
        control(app, "update-ileapp").command()
        wait(app, lambda: app.found["ileapp"].version == "9999.1.0", "the update")
        assert "update-ileapp" not in keys(app) and (tools / "iLEAPP" / "my report").is_dir()
        app.geometry("960x640")
        wait(app, lambda: app.drawn_size == (960, 640), "the smaller size")
        picture(app, "6-smallest")
        app.geometry("1000x720")
        wait(app, lambda: app.drawn_size == (1000, 720), "the usual size")
        app.toggle_light()
        picture(app, "7-light")
        control(app, "settings").command()
        picture(app, "8-settings")
        app.toggle_light()
        picture(app, "9-settings-dark")
        app.toggle_settings()
        app.destroy()
    print("The walk went through.")


if __name__ == "__main__":
    try:
        walk()
    finally:
        HOME.cleanup()
