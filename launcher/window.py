""" The launcher's window. """

import ctypes
import queue
import sys
import threading
import time
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox

from PIL import ImageTk

from launcher import NAME, VERSION, fetch, programs, store
from launcher.tools import BY_ID, ITSELF, LAVA, NAMED, TOOLS
from launcher.widgets import INK, Button, ReportRow, Tile, picture, rounded, sans

DARK = {"bg": "#0E0F13", "card": "#191A1E", "line": "#6E6D70", "ink": "#F7F2EA",
        "soft": "#A7A29B", "accent": "#4DA6DB", "link": "#6DB8E6"}
LIGHT = {"bg": "#F3F4F6", "card": "#FFFFFF", "line": "#7F8CA0", "ink": "#101720",
         "soft": "#55637A", "accent": "#0B629A", "link": "#0B629A"}
SIZE, SMALLEST = (1000, 720), (960, 640)
EDGE, GAP, SIDE = 24, 12, 300  # the margin, the space between tiles, the width of the reports
TOP, BOTTOM = 82, 56  # the room for the header and for the status line
SETTLE = 2  # seconds in which a second click on a tool is the same click
OFF_TEXT = ("Finished reports can be listed here, ready to open in LAVA. This is off until you "
            "turn it on.\n\nTurning it on also makes the LEAPPs remember recent file and folder "
            "paths on this computer.")


def whole_mb(size):
    """ Bytes as whole MB, rounded up. """
    return -(-size // (1024 * 1024))


class Launcher(tk.Tk):
    """ The window. What reaches outside it is given by name, so a test can replace it. """

    def __init__(self, platform=sys.platform, find=programs.find, start=programs.start,
                 get=fetch.get, browse=webbrowser.open, latest=fetch.latest_version):
        super().__init__()
        self.platform = platform
        self.find, self.start, self.get, self.browse = find, start, get, browse
        self.latest, self.checking, self.updates, self.newer = latest, False, {}, ""
        self.found, self.reports, self.unreachable, self.history = {}, [], 0, False
        self.getting, self.failed, self.running, self.started = {}, {}, {}, {}
        self.settings_open, self.status, self.scanned = False, "", False
        self.light = store.get("appearance") == "light"
        self.inbox, self.scans, self.bars, self.kept = queue.Queue(), 0, {}, []
        self.drawn_size = None

        self.title(NAME)
        if sys.platform != "darwin":  # a Mac takes the icon from the app
            self.window_icons = [picture("launcher", size) for size in (256, 64, 48, 32, 16)]
            self.iconphoto(True, *self.window_icons)
        height = max(SMALLEST[1], min(SIZE[1], self.winfo_screenheight() - 110))
        x = max(0, (self.winfo_screenwidth() - SIZE[0]) // 2)
        y = max(0, (self.winfo_screenheight() - height) // 3)
        self.geometry(f"{SIZE[0]}x{height}+{x}+{y}")
        self.minsize(*SMALLEST)
        self.body = tk.Frame(self, borderwidth=0, highlightthickness=0)
        self.body.pack(fill="both", expand=True)
        self.status_label = None
        self.bind("<Configure>", self._resized)
        self.bind("<FocusIn>", self._came_back)
        self.bind("<Escape>", lambda _event: self.settings_open and self.toggle_settings())
        self.protocol("WM_DELETE_WINDOW", self.close)
        threading.Thread(target=fetch.clear_abandoned, args=(store.tools_folder(),),
                         daemon=True).start()
        self.draw()
        self.scan()
        self.after(100, self._listen)
        self.after(1000, self._watch)

    @property
    def colors(self):
        """ The palette in use. """
        return LIGHT if self.light else DARK

    # What is on the computer

    def scan(self):
        """ Look again for tools and reports, off the window's thread: a drive can be slow. """
        self.scans += 1
        threading.Thread(target=self._scan, args=(self.scans, store.tools_folder()),
                         daemon=True).start()

    def _scan(self, number, folder):
        try:
            found = self.find(folder, self.platform)
        except Exception as error:  # pylint: disable=broad-exception-caught
            found = {}  # an empty list and a reason, never a blank window
            self.inbox.put(("say", "", f"The search for tools stopped ({type(error).__name__})."))
        reports, missing = [], 0
        for tool_id, path, when in store.recent_runs():
            name = store.report_name(path, tool_id)
            if name is None:
                missing += 1
            else:
                reports.append((tool_id, name, store.describe_time(when), path))
        self.inbox.put(("scan", number, (found, reports, missing, store.history_on())))

    def _came_back(self, event):
        if event.widget is self and self.scanned:
            self.scan()

    def _listen(self):
        redraw = False
        while True:
            try:
                kind, key, value = self.inbox.get_nowait()
            except queue.Empty:
                break
            if kind == "scan":
                if key == self.scans:
                    now = (self.found, self.reports, self.unreachable, self.history)
                    redraw |= value != now or not self.scanned
                    self.found, self.reports, self.unreachable, self.history = value
                    self.scanned = True
            elif kind == "say":
                self.say(value)
            elif kind == "checked":
                self._checked(value)
                redraw = True
            elif kind == "progress":
                if key in self.getting:
                    self.getting[key].update(done=value[0], total=value[1])
                    self._show_progress(key)
            elif kind == "installing":
                if key in self.getting:
                    self.getting[key]["installing"] = True
                    redraw = True
            elif kind == "ended":
                self.getting.pop(key, None)
                version, problem = value
                if version is not None:
                    self.updates.pop(key, None)
                    self.say(f"{NAMED[key].name} {version} matched its published checksum and "
                             "is ready.")
                elif problem:
                    self.failed[key] = problem
                    self.say(f"{NAMED[key].name}: {problem}")
                else:
                    self.say(f"{NAMED[key].name} was cancelled. Nothing was kept.")
                self.scan()
                redraw = True
        if redraw:
            self.draw()
        self.after(100, self._listen)

    def _watch(self):
        """ Notice when a program that was opened from here has closed. """
        ended = False
        for key, processes in list(self.running.items()):
            for process in list(processes):
                code = process.poll()
                if code is None:
                    continue
                processes.remove(process)
                if code and time.monotonic() - self.started.get(key, 0) < 10:
                    self.say(f"{NAMED[key].name} closed right after it was opened (code {code}).")
            if not processes:
                del self.running[key]
                ended = True
        if ended:
            self.scan()
            self.draw()
        self.after(1000, self._watch)

    # What the person does

    def open(self, key, *files):
        """ Open a program in its own window. """
        name = NAMED[key].name
        if key in self.getting:
            self.say(f"{name} is being updated. Wait for it to finish, or cancel it.")
            return
        if not files and time.monotonic() - self.started.get(key, -SETTLE) < SETTLE:
            return
        try:
            process = self.start(self.found[key].path, *files, platform=self.platform)
        except (OSError, KeyError) as error:
            reason = getattr(error, "strerror", None) or "it is not there any more"
            self.say(f"{name} could not be opened: {reason}.")
            self.scan()
            return
        self.started[key] = time.monotonic()
        self.running.setdefault(key, []).append(process)
        self.say(f"{name} opened in its own window. Closing this one does not stop it.")
        self.draw()

    def open_report(self, name, path):
        """ Open a finished report in LAVA. """
        if "lava" not in self.found:
            self.say("LAVA opens reports. Get it first.")
            return
        if not path.is_file():
            self.say(f"{name} cannot be reached now.")
            self.scan()
            return
        self.open("lava", path)
        if "lava" in self.running:
            self.say(f"{name} was sent to LAVA.")

    def open_lava(self):
        """ Open LAVA, or get it. """
        if "lava" in self.found:
            self.open("lava")
        else:
            self.get_tool("lava")

    def get_tool(self, key):
        """ Download a tool. """
        tool = NAMED[key]
        if key in self.getting:
            return
        stop, here = threading.Event(), self.found.get(key)
        self.failed.pop(key, None)
        self.getting[key] = {"stop": stop, "done": 0, "total": 0}
        self.say(f"Updating {tool.name}." if key in self.found else "")

        def work():
            version = problem = None
            try:
                version = self.get(tool, store.tools_folder(), stop,
                                   lambda *amount: self.inbox.put(("progress", key, amount)),
                                   platform_name=self.platform, here=here and here.path,
                                   installing=lambda: self.inbox.put(("installing", key, None)))
            except fetch.Cancelled:
                pass
            except fetch.GetError as error:
                problem = str(error)
            except Exception as error:  # pylint: disable=broad-exception-caught
                problem = f"The download stopped ({type(error).__name__})."
            self.inbox.put(("ended", key, (version, problem)))

        self.getting[key]["thread"] = threading.Thread(target=work, daemon=True)
        self.getting[key]["thread"].start()
        self.draw()

    def check_updates(self):
        """ Ask GitHub for the latest version of each tool that is here, and of this launcher. Only
        on a click. """
        if self.checking:
            return
        self.checking = True
        tools = [tool for tool in (*TOOLS, LAVA) if tool.id in self.found]
        self.say("Checking for updates.")

        def work():
            latest, problems, launcher = {}, [], ""
            for tool in tools:
                try:
                    latest[tool.id] = self.latest(tool)
                except fetch.GetError as error:
                    problems.append((tool.name, str(error)))
            try:
                launcher = self.latest(ITSELF)
            except fetch.NoRelease:
                pass
            except fetch.GetError as error:
                problems.append((NAME, str(error)))
            self.inbox.put(("checked", "", (latest, problems, launcher)))

        threading.Thread(target=work, daemon=True).start()
        self.draw()

    def _checked(self, answer):
        latest, problems, launcher = answer
        self.checking = False
        if launcher:
            self.newer = launcher if programs.order(launcher) > programs.order(VERSION) else ""
        for key, version in latest.items():
            self.updates.pop(key, None)
            here = self.found.get(key)
            if here and programs.order(version) > programs.order(here.version):
                self.updates[key] = version
        if problems:
            names = ", ".join(name for name, _problem in problems)
            self.say(f"Not checked: {names}. {problems[0][1]}")
        elif self.updates:
            # A copy that states no version may be the latest one already: say so, not "newer".
            newer, unknown = ([f"{NAMED[key].name} {version}" for key, version in self.updates.items()
                               if bool(self.found[key].version) is stated] for stated in (True, False))
            self.say(" ".join(f"{words}: {', '.join(names)}." for words, names in (
                ("Newer", newer), ("Version here not known, latest is", unknown)) if names))
        else:
            self.say("Everything here is the latest release." if latest else
                     f"{NAME} {self.newer} is out." if self.newer else "The launcher is the latest release.")

    def open_own_page(self):
        """ The page to get a newer launcher from. It does not replace itself. """
        self.browse(ITSELF.release_page)
        self.say(f"The {NAME} release page opened in your browser.")

    def update_tool(self, key):
        """ Replace a tool with its latest release, unless it is in use. """
        if key in self.running:
            self.say(f"Close {NAMED[key].name} first, then click Update.")
            return
        self.get_tool(key)

    def cancel(self, key):
        """ Ask a download to stop. It says so itself once it has. """
        if key in self.getting:
            self.getting[key]["stop"].set()
            self.draw()

    def choose_folder(self):
        """ Choose where the tools are. """
        if self.getting:
            self.say("Wait for the download to finish, or cancel it, before changing the folder.")
            return
        start = store.tools_folder()
        chosen = filedialog.askdirectory(parent=self, title="Choose the LEAPPs folder",
                                         initialdir=start if start.is_dir() else Path.home())
        if not chosen:
            return
        if not self._keep(store.put, "folder", str(Path(chosen))):
            return
        there = [tool.name for tool in TOOLS if tool.id in self.find(Path(chosen), self.platform)]
        self.say(f"Ready: {', '.join(there)}." if there else "There are no LEAPPs in that folder.")
        self.failed.clear()
        self.updates.clear()
        self.scan()
        self.draw()

    def _keep(self, write, *values):
        try:
            write(*values)
            return True
        except (OSError, ValueError) as error:
            self.say(f"The setting could not be saved ({type(error).__name__}).")
            return False

    def set_history(self, on):
        """ Turn the history every LEAPP shares on or off. """
        if self._keep(store.set_history, on):
            self.history = on
            self.say("Recent reports are on." if on else
                     "Recent reports are off. What was already recorded is kept.")
            self.scan()
            self.draw()

    def toggle_light(self):
        """ The other appearance. """
        self.light = not self.light
        self._keep(store.put, "appearance", "light" if self.light else "dark")
        self.draw()

    def toggle_settings(self):
        """ Show the settings, or go back. """
        self.settings_open = not self.settings_open
        self.draw()

    def close(self):
        """ Leave. Programs that were opened go on. """
        if self.getting:
            if not messagebox.askokcancel(NAME, "Stop the download and close?", parent=self):
                return
            threads = [job["thread"] for job in self.getting.values()]
            for job in self.getting.values():
                job["stop"].set()
            for thread in threads:
                thread.join(3)
        self.destroy()

    # What is on show

    def say(self, text):
        """ Put a sentence in the status line. """
        self.status = text
        if self.status_label and self.status_label.winfo_exists():
            self.status_label.configure(text=text or self._at_rest())

    def _at_rest(self):
        missing = [tool for tool in TOOLS if tool.id not in self.found]
        if not self.scanned:
            return ""
        if not missing:
            return "All six LEAPPs are ready."
        return "This window goes online only when you click Get or Check for updates."

    def _resized(self, event):
        if event.widget is self and (event.width, event.height) != self.drawn_size:
            self.after_idle(self._redraw_at_size)

    def _redraw_at_size(self):
        if (self.winfo_width(), self.winfo_height()) != self.drawn_size:
            self.draw()

    def draw(self):
        """ Draw the window from nothing, keeping the keyboard where it was. """
        wide, high = self.winfo_width(), self.winfo_height()
        if wide < 100:  # not on the screen yet
            self.update_idletasks()
            wide, high = self.winfo_width(), self.winfo_height()
        self.drawn_size = (wide, high)
        focus = getattr(self.focus_get(), "key", None)
        c = self.colors
        self.configure(bg=c["bg"])
        for child in self.body.winfo_children():
            child.destroy()
        self.body.configure(bg=c["bg"])
        self.bars, self.kept = {}, []
        self._title_bar()

        self._image(self.body, "launcher", 48).place(x=EDGE, y=18)
        self._text(self.body, NAME, 22, c["ink"], "bold").place(x=EDGE + 48 + GAP, y=42, anchor="w")
        settings = Button(self.body, "settings", "Back" if self.settings_open else "Settings",
                          self.toggle_settings, c, c["bg"], width=90)
        settings.place(x=wide - EDGE - settings.w, y=20)
        if self.newer:
            newer = Button(self.body, "newer", f"Get {NAME} {self.newer}", self.open_own_page, c, c["bg"],
                           "strong")
            newer.place(x=wide - EDGE - settings.w - GAP - newer.w, y=20)
        if self.settings_open:
            self._draw_settings(wide)
        elif self.scanned:
            self._draw_tools(wide - SIDE - 3 * EDGE, high)
            self._draw_reports(wide - SIDE - EDGE, high)
        self.status_label = self._text(self.body, self.status or self._at_rest(), 14, c["soft"])
        link = None
        if self.scanned and not self.settings_open:
            link = Button(self.body, "updates", "Checking" if self.checking else "Check for updates",
                          None if self.checking else self.check_updates, c, c["bg"], "link",
                          height=32)
            link.place(x=wide - EDGE - link.w, y=high - 48)
        self.status_label.place(x=EDGE, y=high - 41,
                                width=wide - 2 * EDGE - (link.w + 16 if link else 0))
        if focus:
            for widget in self._controls(self.body):
                if widget.key == focus:
                    widget.focus_set()
                    break

    def _controls(self, parent):
        for child in parent.winfo_children():
            if hasattr(child, "key"):
                yield child
            yield from self._controls(child)

    def _title_bar(self):
        if sys.platform == "darwin":
            try:
                self.tk.call("::tk::unsupported::MacWindowStyle", "appearance", self,
                             "aqua" if self.light else "darkaqua")
            except tk.TclError:
                pass
        elif sys.platform == "win32":
            frame = ctypes.windll.user32.GetParent(self.winfo_id())
            dark = ctypes.c_int(0 if self.light else 1)
            # 20 is DWMWA_USE_IMMERSIVE_DARK_MODE. An older Windows refuses it and changes nothing.
            ctypes.windll.dwmapi.DwmSetWindowAttribute(frame, 20, ctypes.byref(dark), 4)

    def _text(self, parent, text, size, color, weight="normal", wrap=0):
        return tk.Label(parent, text=text, font=sans(size, weight), fg=color, bg=parent["bg"],
                        anchor="w", justify="left", wraplength=wrap, borderwidth=0, padx=0, pady=0)

    def _image(self, parent, name, height, tile=None):
        image = picture(name, height, tile)
        self.kept.append(image)
        return tk.Label(parent, image=image, bg=parent["bg"], borderwidth=0)

    def _draw_tools(self, wide, high):
        c = self.colors
        ready = [tool for tool in TOOLS if tool.id in self.found]
        more = [tool for tool in TOOLS if tool.id not in self.found]
        self._text(self.body, "What are you examining?" if ready else "Choose your first tool",
                   25, c["ink"], "bold").place(x=EDGE, y=TOP)
        y, floor = TOP + 45, high - BOTTOM
        each = (wide - GAP) // 2
        if ready:
            rows = (len(ready) + 1) // 2
            # One height for a size of the window, however many tools there are: what fits with six
            # of them, and with three or four and the two rows of the others below. With five, the
            # last one to add takes the empty place.
            spare = len(more) == 1
            tall = max(100, min(170, (floor - y - 2 * GAP) // 3,
                                (floor - y - 2 * GAP - 46 - 2 * 66) // 2))
            for index, tool in enumerate(ready):
                found = self.found[tool.id]
                tile = Tile(self.body, tool, f"{tool.name} {found.version}".strip(),
                            self._badge(tool.id), each, tall,
                            lambda key=tool.id: self.open(key), c["bg"])
                tile.place(x=EDGE + (index % 2) * (each + GAP), y=y + index // 2 * (tall + GAP))
                self._draw_update(tool.id, tile)
            if spare:
                self._draw_spare(more[0], EDGE + each + GAP, y + 2 * (tall + GAP), each, tall)
                return
            y += rows * (tall + GAP)
        folder = Button(self.body, "folder", "Already have them? Choose their folder",
                        self.choose_folder, c, c["bg"], "link")
        if ready and more:
            self._text(self.body, "Add a tool", 14, c["soft"], "bold").place(x=EDGE, y=y + 13)
            folder.place(x=EDGE + wide - folder.w, y=y)
            y += 46
        columns = 2 if ready else 1
        for index, tool in enumerate(more):
            self._draw_missing(tool, EDGE + (index % columns) * (each + GAP),
                               y + index // columns * 66, each if ready else wide)
        if not ready:
            folder.place(x=EDGE, y=y + 66 * len(more) + 4)
        elif not more:
            folder.destroy()

    def _badge(self, key):
        """ The word in a tile's corner, unless an update's button is there. """
        return "Running" if key in self.running and key not in (*self.getting, *self.updates) else ""

    def _draw_update(self, key, tile):
        """ The button on a tile with a newer release, or that stops its download. """
        job, color = self.getting.get(key), BY_ID[key].color
        if job:
            stopping = job["stop"].is_set()
            text, command = ("Stopping", None) if stopping else ("Cancel", lambda: self.cancel(key))
        elif key in self.updates:
            text, command = "Update", lambda: self.update_tool(key)
        else:
            return
        button = Button(tile, f"update-{key}", text, command, self.colors, color, "ink", height=34)
        button.place(x=tile.w - button.w - 12, y=12)
        if job:
            room = tile.w - button.w - 110
            detail = tk.Label(tile, font=sans(13, "bold"), fg=INK, bg=color, borderwidth=0, padx=0,
                              pady=0, anchor="w")
            bar = tk.Canvas(tile, width=room, height=5, bg="#FFFFFF", highlightthickness=0)
            detail.place(x=86, y=14, width=room)
            bar.place(x=86, y=36)
            self.bars[key] = (detail, bar, room)
            self._show_progress(key)

    def _draw_spare(self, tool, x, y, wide, tall):
        """ The one tool still to add, in the sixth tile's place and at its size. """
        c = self.colors
        place = tk.Canvas(self.body, width=wide, height=tall, bg=c["bg"], highlightthickness=0)
        place.place(x=x, y=y)
        self._card(place, wide, tall, c["bg"], c["line"])
        button = self._draw_missing(tool, 14, 8, wide - 28, place, tall - 22)
        folder = Button(place, "folder", "Choose its folder", self.choose_folder, c, c["bg"], "link")
        folder.place(x=14 + button.w + 14, y=tall - 14 - 44)

    def _draw_missing(self, tool, x, y, wide, parent=None, tall=0):
        """ A tool that is not here: what it is, and its button beside it, or below it when tall
        says how much room there is. """
        c, job = self.colors, self.getting.get(tool.id)
        row = tk.Frame(parent or self.body, bg=c["bg"], width=wide, height=tall or 62)
        row.place(x=x, y=y)
        self._image(row, tool.id, 44, tool.color).place(x=0, y=9)
        if job:
            stopping = job["stop"].is_set()
            button = Button(row, f"get-{tool.id}", "Stopping" if stopping else "Cancel",
                            None if stopping else lambda: self.cancel(tool.id), c, c["bg"])
        else:
            button = Button(row, f"get-{tool.id}", "Retry" if tool.id in self.failed else "Get",
                            lambda: self.get_tool(tool.id), c, c["bg"])
        button.place(x=0 if tall else wide - button.w, y=tall - 44 if tall else 9)
        room = wide - 58 - (0 if tall else button.w + 10)
        self._text(row, tool.subject, 16, c["ink"], "bold").place(x=58, y=8 if job else 11)
        detail = self._text(row, "", 14, c["soft"])
        detail.place(x=58, y=27 if job else 31, width=room)
        if job:
            bar = tk.Canvas(row, width=room, height=5, bg=c["line"], highlightthickness=0)
            bar.place(x=58, y=50)
            self.bars[tool.id] = (detail, bar, room)
            self._show_progress(tool.id)
        elif tool.id in self.failed:
            detail.configure(text="Download failed")
        elif self.platform == "win32":
            detail.configure(text=f"{tool.name}, ~{tool.megabytes} MB")
        else:
            detail.configure(text=tool.name)
        return button

    def _show_progress(self, key):
        if key not in self.bars or key not in self.getting:
            return
        detail, bar, room = self.bars[key]
        done, total = self.getting[key]["done"], self.getting[key]["total"]
        small = key in self.found and key != LAVA.id  # on a tile there is room for a word
        if self.getting[key].get("installing"):
            text = "Installing"
        elif not total:
            text = "Starting" if small else "Asking GitHub"
        elif done >= total:
            text = "Checking" if small else "Checking the file"
        elif small:
            text = f"{100 * done // total}%"
        else:
            text = f"{whole_mb(done)} of {whole_mb(total)} MB"
        detail.configure(text=text)
        bar.delete("all")
        if total:
            bar.create_rectangle(0, 0, room * min(1, done / total), 5, width=0,
                                 fill=INK if small else self.colors["accent"])

    def _draw_reports(self, x, high):
        c, tall = self.colors, high - TOP - BOTTOM
        card = tk.Canvas(self.body, width=SIDE, height=tall, bg=c["bg"], highlightthickness=0)
        card.place(x=x, y=TOP)
        self._card(card, SIDE, tall)
        inside = tk.Frame(card, bg=c["card"], width=SIDE - 24, height=tall - 24)
        inside.place(x=12, y=12)
        self._image(inside, "lava", 40).place(x=6, y=6)
        self._text(inside, "Recent reports", 18, c["ink"], "bold").place(x=58, y=15)
        room = (tall - 24 - 62 - 62 - (34 if LAVA.id in self.getting else 0)) // 60  # 34: its progress
        if self.history and self.reports:
            for index, (tool_id, name, when, path) in enumerate(self.reports[:room]):
                ReportRow(inside, f"report-{path}", BY_ID.get(tool_id), name, when, SIDE - 24,
                          lambda n=name, p=path: self.open_report(n, p), c,
                          c["card"]).place(x=0, y=62 + index * 60)
        else:
            text = OFF_TEXT
            if self.history:
                text = "Reports you finish will be listed here."
                if self.unreachable:
                    text = ("None of the recorded reports can be reached now. They may have been "
                            "moved, or their drive is not connected.")
            label = self._text(inside, text, 14, c["soft"], wrap=SIDE - 36)
            label.place(x=6, y=62)
            if not self.history:
                label.update_idletasks()
                Button(inside, "history", "Turn on recent reports",
                       lambda: self.set_history(True), c,
                       c["card"]).place(x=6, y=62 + label.winfo_reqheight() + 16)
        self._draw_lava(inside, tall - 24 - 52)

    def _draw_lava(self, inside, y):
        """ Open LAVA, with Update beside it when there is a newer release; or Get it. While it
        downloads, its progress above and the button that stops it. """
        c, job, key, wide = self.colors, self.getting.get(LAVA.id), LAVA.id, SIDE - 36
        side = None
        if job:
            stopping, installing = job["stop"].is_set(), job.get("installing")
            side = ("Installing", None) if installing else ("Stopping", None) if stopping else (
                "Cancel", lambda: self.cancel(key))
        elif key in self.found and key in self.updates:
            side = ("Update", lambda: self.update_tool(key))
        if key in self.found:
            text, command, kind = f"Open LAVA {self.found[key].version}".strip(), self.open_lava, "strong"
        elif side:
            (text, command), side, kind = side, None, "quiet"
        else:
            text = "Retry getting LAVA" if key in self.failed else "Get LAVA"
            command, kind = self.open_lava, "quiet"
        extra = Button(inside, "lava-side", side[0], side[1], c, c["card"], height=46) if side else None
        main = wide - (extra.w + 8 if extra else 0)
        Button(inside, "lava", text, command, c, c["card"], kind, width=main, height=46).place(x=6, y=y)
        if extra:
            extra.place(x=6 + main + 8, y=y)
        if job:
            self._draw_progress(inside, key, y, wide)

    def _draw_progress(self, inside, key, y, wide):
        """ LAVA's progress, above its buttons. """
        detail = self._text(inside, "", 14, self.colors["soft"])
        detail.place(x=6, y=y - 34, width=wide)
        line = tk.Canvas(inside, width=wide, height=5, bg=self.colors["line"], highlightthickness=0)
        line.place(x=6, y=y - 12)
        self.bars[key] = (detail, line, wide)
        self._show_progress(key)

    def _card(self, canvas, wide, tall, fill=None, line=None):
        image = ImageTk.PhotoImage(rounded(wide, tall, 14, fill or self.colors["card"], line))
        self.kept.append(image)
        canvas.create_image(0, 0, image=image, anchor="nw")

    def _draw_settings(self, wide):
        c = self.colors
        self._text(self.body, "Settings", 25, c["ink"], "bold").place(x=EDGE, y=TOP)
        saved = ("Get saves here. Copies here and in Applications are found." if self.platform == "darwin"
                 else "Get saves here, and copies you put here are found.")
        rows = (
            ("Appearance", "Light" if self.light else "Dark",
             "Use dark" if self.light else "Use light", self.toggle_light),
            ("Recent reports",
             "On. Every LEAPP also remembers recent file and folder paths on this computer."
             if self.history else "Off, for every LEAPP on this computer.",
             "Turn off" if self.history else "Turn on",
             lambda: self.set_history(not self.history)),
            ("LEAPPs folder", f"{store.tools_folder()}\n{saved}", "Change", self.choose_folder),
        )
        for index, (name, value, text, command) in enumerate(rows):
            y = TOP + 54 + index * 104
            card = tk.Canvas(self.body, width=wide - 2 * EDGE, height=92, bg=c["bg"],
                             highlightthickness=0)
            card.place(x=EDGE, y=y)
            self._card(card, wide - 2 * EDGE, 92)
            inside = tk.Frame(card, bg=c["card"], width=wide - 2 * EDGE - 36, height=76)
            inside.place(x=18, y=8)
            button = Button(inside, f"set-{index}", text, command, c, c["card"])
            button.place(x=wide - 2 * EDGE - 36 - button.w, y=16)
            lines = value.count("\n")
            self._text(inside, name, 16, c["ink"], "bold").place(x=0, y=8 if lines else 16)
            self._text(inside, value, 14, c["soft"]).place(
                x=0, y=30 if lines else 39, width=wide - 2 * EDGE - 52 - button.w)
