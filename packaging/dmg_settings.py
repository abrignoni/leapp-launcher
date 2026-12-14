# pylint: disable=invalid-name,undefined-variable,redefined-builtin
""" The Mac disk image: the app, a link to Applications and the wave between them, as in the other
LEAPPs. dmgbuild runs this file with defines in scope and adds dmg_background@2x.png by itself. """

import os.path

format = "UDZO"
files = [defines["app"]]
symlinks = {"Applications": "/Applications"}
icon = defines["icon"]
background = defines["background"]  # 960x540. The window's height includes its title bar.
window_rect = ((200, 120), (960, 568))
default_view = "icon-view"
show_status_bar = show_tab_view = show_toolbar = show_pathbar = show_sidebar = False
icon_size = 144
text_size = 14
icon_locations = {os.path.basename(defines["app"]): (304, 290), "Applications": (654, 290)}
