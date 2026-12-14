""" Start the launcher. --version and --selfcheck are for checking a build. """

import sys

from launcher import NAME, VERSION


def selfcheck():
    """ Open the window's parts without showing it, and fail if a picture or a licence is missing. """
    from pathlib import Path  # pylint: disable=import-outside-toplevel
    import tkinter  # pylint: disable=import-outside-toplevel

    from launcher.fetch import secure  # pylint: disable=import-outside-toplevel
    from launcher.tools import TOOLS  # pylint: disable=import-outside-toplevel
    from launcher.widgets import picture  # pylint: disable=import-outside-toplevel
    packed = getattr(sys, "_MEIPASS", None)
    if packed and not (Path(packed) / "LICENSES" / "INDEX.md").is_file():
        sys.exit("The licences are missing.")
    secure()
    root = tkinter.Tk()
    root.withdraw()
    for name in ("launcher", "lava", *(tool.id for tool in TOOLS)):
        picture(name, 32)
    root.destroy()


def main():
    """ The window, unless an argument asks for a check. """
    if "--version" in sys.argv:
        if sys.stdout:
            print(f"{NAME} {VERSION}")
        return
    if "--selfcheck" in sys.argv:
        selfcheck()
        return
    from launcher.window import Launcher  # pylint: disable=import-outside-toplevel
    Launcher().mainloop()


if __name__ == "__main__":
    main()
