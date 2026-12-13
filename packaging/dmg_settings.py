# pylint: disable=invalid-name,undefined-variable,redefined-builtin
""" The Mac disk image: the app, a link to Applications and an arrow between them. dmgbuild runs this
file with defines in scope. """

import os.path

format = "UDZO"
files = [defines["app"]]
symlinks = {"Applications": "/Applications"}
icon = defines["icon"]
background = "builtin-arrow"
window_rect = ((200, 120), (640, 280))
default_view = "icon-view"
icon_size = 128
icon_locations = {os.path.basename(defines["app"]): (140, 120), "Applications": (500, 120)}
