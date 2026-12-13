""" The window's drawn controls. Each is a real stop for the Tab key and answers to Space and
Return as well as to the pointer. """

import sys
import tkinter as tk
from functools import cache
from pathlib import Path
from tkinter import font as tkfont

from PIL import Image, ImageDraw, ImageTk

IMAGES = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1])) / "launcher" / "images"
SANS = {"darwin": ".AppleSystemUIFont", "win32": "Segoe UI"}.get(sys.platform, "DejaVu Sans")
SMOOTHING = 4
INK = "#0E0F13"


def sans(size, weight="normal"):
    """ The window's font, at a height in pixels. """
    return (SANS, -size, weight)


def blend(color, other, share):
    """ A #RRGGBB colour moved towards another. """
    one, two = (tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) for c in (color, other))
    return "#" + "".join(f"{round(a + (b - a) * share):02X}" for a, b in zip(one, two))


def text_width(text, font):
    """ The width of a text as drawn. tkinter's Font(font=...) turns a height in pixels into whole
    points, which on Windows is another size. """
    family, size, weight = font
    return tkfont.Font(family=family, size=size, weight=weight).measure(text)


def shorten(text, font, room):
    """ The text, cut with an ellipsis when it is wider than the room for it. """
    if text_width(text, font) <= room:
        return text
    while text and text_width(text + "…", font) > room:
        text = text[:-1]
    return text.rstrip() + "…"


@cache
def _picture(name):
    return Image.open(IMAGES / f"{name}.png").convert("RGBA")


def picture(name, height, tile=None):
    """ An image at a height, on a rounded square of a colour when tile is given. """
    image = _picture(name)
    image = image.resize((round(image.width * height / image.height), height),
                         Image.Resampling.LANCZOS)
    if tile:
        ground = rounded(height, height, height * 0.22, tile)
        ground.alpha_composite(image)
        image = ground
    return ImageTk.PhotoImage(image)


def rounded(width, height, radius, fill, line=None, thickness=1, inset=0):
    """ A rounded rectangle with smooth corners, as a Pillow image. """
    s = SMOOTHING
    image = Image.new("RGBA", (width * s, height * s), (0, 0, 0, 0))
    box = (inset * s, inset * s, (width - inset) * s - 1, (height - inset) * s - 1)
    ImageDraw.Draw(image).rounded_rectangle(box, radius * s, fill=fill, outline=line,
                                            width=thickness * s if line else 0)
    return image.resize((width, height), Image.Resampling.LANCZOS)


class Control(tk.Canvas):
    """ Something to press. key names it, so the keyboard focus survives a redraw. """

    def __init__(self, parent, key, width, height, command, behind):
        super().__init__(parent, width=width, height=height, bg=behind, highlightthickness=0,
                         borderwidth=0, takefocus=1 if command else 0,
                         cursor="hand2" if command else "")
        self.key, self.command = key, command
        self.w, self.h = width, height
        self.over = False
        self.kept = []
        if command:
            self.bind("<Enter>", lambda _event: self._hover(True))
            self.bind("<Leave>", lambda _event: self._hover(False))
            self.bind("<ButtonRelease-1>", self._released)
            self.bind("<FocusIn>", lambda _event: self.draw())
            self.bind("<FocusOut>", lambda _event: self.draw())
            for key_name in ("<space>", "<Return>", "<KP_Enter>"):
                self.bind(key_name, lambda _event: self.command())

    def _hover(self, over):
        self.over = over
        self.draw()

    def _released(self, event):
        if 0 <= event.x < self.w and 0 <= event.y < self.h:
            self.command()

    def focused(self):
        """ Whether the keyboard is on this control. """
        return self.focus_get() is self

    def show(self, image, x=0, y=0):
        """ Put a Pillow or Tk image on the control, and keep it alive. """
        image = ImageTk.PhotoImage(image) if isinstance(image, Image.Image) else image
        self.kept.append(image)
        self.create_image(x, y, image=image, anchor="nw")

    def draw(self):
        """ Draw again from nothing. """
        self.delete("all")
        self.kept.clear()


class Tile(Control):
    """ An installed LEAPP: its colour, its icon and what it examines. """

    def __init__(self, parent, tool, subtitle, badge, width, height, command, behind):
        super().__init__(parent, f"open-{tool.id}", width, height, command, behind)
        self.tool, self.subtitle, self.badge = tool, subtitle, badge
        self.draw()

    def draw(self):
        super().draw()
        # The icons carry the tile's colour behind them, so the pointer adds a line and leaves it.
        self.show(rounded(self.w, self.h, 14, self.tool.color, "#FFFFFF" if self.over else None, 3))
        if self.focused():
            self.show(rounded(self.w, self.h, 11, None, INK, 3, inset=3))
        icon = max(32, min(68, self.h - 72))
        self.show(picture(self.tool.id, icon), 12, 12)
        room = self.w - 36
        self.create_text(18, self.h - 25, anchor="sw", fill=INK, font=sans(21, "bold"),
                         text=shorten(self.tool.subject, sans(21, "bold"), room))
        self.create_text(18, self.h - 8, anchor="sw", fill=INK, font=sans(13, "bold"),
                         text=shorten(self.subtitle, sans(13, "bold"), room))
        if self.badge:
            wide = text_width(self.badge, sans(13, "bold")) + 24
            self.show(rounded(wide, 26, 13, INK), self.w - wide - 16, 16)
            self.create_text(self.w - wide / 2 - 16, 29, text=self.badge, fill="#FFFFFF",
                             font=sans(13, "bold"))


class Button(Control):
    """ A button: "quiet" (a thin line), "strong" (filled), "ink" (filled, on a tile)
    or "link" (words alone). """

    def __init__(self, parent, key, text, command, colors, behind, kind="quiet", width=None,
                 height=44):
        self.text, self.colors, self.kind, self.behind = text, colors, kind, behind
        self.font = sans(14, "bold")
        wide = width or text_width(text, self.font) + (0 if kind == "link" else 34)
        super().__init__(parent, key, wide, height, command, behind)
        self.draw()

    def draw(self):
        super().draw()
        c, ink = self.colors, self.colors["ink"]
        if self.kind == "strong":
            ink = "#FFFFFF"
            fill = blend("#0B629A", "#FFFFFF", 0.12) if self.over else "#0B629A"
            self.show(rounded(self.w, self.h, 8, fill))
        elif self.kind == "ink":
            ink = "#FFFFFF"
            self.show(rounded(self.w, self.h, 8, blend(INK, "#FFFFFF", 0.22) if self.over else INK))
        elif self.kind == "quiet":
            fill = blend(self.behind, c["ink"], 0.10) if self.over else self.behind
            self.show(rounded(self.w, self.h, 8, fill, c["line"]))
        else:
            ink = c["link"]
        if not self.command and self.kind != "ink":
            ink = c["soft"]
        if self.focused():
            self.show(rounded(self.w, self.h, 8, None, c["accent"], 2))
        self.create_text(self.w / 2, self.h / 2, text=self.text, fill=ink, font=self.font)


class ReportRow(Control):
    """ A finished report: its tool's icon, its name and when it was made. """

    def __init__(self, parent, key, tool, name, when, width, command, colors, behind):
        super().__init__(parent, key, width, 56, command, behind)
        self.tool, self.name, self.when, self.colors, self.behind = tool, name, when, colors, behind
        self.draw()

    def draw(self):
        super().draw()
        c = self.colors
        if self.over or self.focused():
            self.show(rounded(self.w, self.h, 8, blend(self.behind, c["ink"], 0.08),
                              c["accent"] if self.focused() else None, 2))
        if self.tool:
            self.show(picture(self.tool.id, 28, self.tool.color), 8, 14)
        room = self.w - 56
        self.create_text(48, 10, anchor="nw", fill=c["ink"], font=sans(14, "bold"),
                         text=shorten(self.name, sans(14, "bold"), room))
        self.create_text(48, 30, anchor="nw", fill=c["soft"], font=sans(13),
                         text=shorten(self.when, sans(13), room))
