"""
Build the launcher with PyInstaller for the system this runs on, then check the result.

    python packaging/build.py      Windows: dist/LEAPP-Launcher.exe    macOS: dist/LEAPP Launcher.app
"""

import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from launcher import NAME  # noqa: E402 pylint: disable=wrong-import-position

IMAGES = ROOT / "launcher" / "images"
WORK, DIST = ROOT / "build", ROOT / "dist"


def icon():
    """ The LEAPPs logo on a square, as the system's kind of icon. """
    logo = Image.open(IMAGES / "leapps.png").convert("RGBA")
    logo.thumbnail((480, 480))
    square = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
    square.alpha_composite(logo, ((512 - logo.width) // 2, (512 - logo.height) // 2))
    target = WORK / ("icon.icns" if sys.platform == "darwin" else "icon.ico")
    square.save(target)
    return target


def main():
    """ Build and check. """
    WORK.mkdir(exist_ok=True)
    mac = sys.platform == "darwin"
    name = NAME if mac else NAME.replace(" ", "-")
    made = DIST / (f"{name}.app" if mac else f"{name}.exe")
    if made.is_dir():
        shutil.rmtree(made)
    made.unlink(missing_ok=True)
    command = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed",
               "--onedir" if mac else "--onefile", "--name", name, "--icon", str(icon()),
               "--add-data", f"{IMAGES}:launcher/images", "--distpath", str(DIST),
               "--workpath", str(WORK), "--specpath", str(WORK)]
    if mac:
        command += ["--osx-bundle-identifier", "org.leapps.launcher"]
    subprocess.run([*command, str(ROOT / "launch.py")], check=True, cwd=ROOT)
    program = made / "Contents" / "MacOS" / name if mac else made
    subprocess.run([str(program), "--selfcheck"], check=True, timeout=120)
    print(f"Built and checked: {made}")


if __name__ == "__main__":
    main()
