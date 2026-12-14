"""
Build the launcher for the system this runs on.

    python packaging/build.py            the program, checked: dist/LEAPP-Launcher.exe or dist/LEAPP Launcher.app
    python packaging/build.py check      check it again, as after signing it
    python packaging/build.py package    the download, in release/
"""

import platform
import plistlib
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from launcher import NAME, VERSION  # noqa: E402 pylint: disable=wrong-import-position

MAC = sys.platform == "darwin"
PROGRAM = NAME if MAC else NAME.replace(" ", "-")
NUMBERS = tuple(int(part) for part in VERSION.split("."))
WORK, DIST, RELEASE = ROOT / "build", ROOT / "dist", ROOT / "release"
ICON = WORK / ("icon.icns" if MAC else "icon.ico")
LICENCES = WORK / "LICENSES"
MADE = DIST / (f"{PROGRAM}.app" if MAC else f"{PROGRAM}.exe")


def icon():
    """ The launcher's logo, drawn in packaging/icon.svg, as the system's kind of icon. """
    if MAC:  # The tile is lightly shaded: macOS's dark icon style paints a flat one black.
        shutil.copyfile(ROOT / "packaging" / "icon.icns", ICON)
    else:
        Image.open(ROOT / "launcher" / "images" / "launcher.png").save(ICON)


def build():
    """ Make the program, then check it. """
    WORK.mkdir(exist_ok=True)
    if MADE.is_dir():
        shutil.rmtree(MADE)
    MADE.unlink(missing_ok=True)
    icon()
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--distpath", str(DIST),
                    "--workpath", str(WORK), str(ROOT / "packaging" / "launcher.spec")], check=True, cwd=ROOT)
    check()


def check():
    """ The program starts, has its pictures and licences, and states its version. """
    program = MADE / "Contents" / "MacOS" / PROGRAM if MAC else MADE
    subprocess.run([str(program), "--selfcheck"], check=True, timeout=120)
    if MAC:
        stated = plistlib.loads((MADE / "Contents" / "Info.plist").read_bytes())["CFBundleShortVersionString"]
    else:
        from PyInstaller.utils.win32 import versioninfo  # pylint: disable=import-outside-toplevel
        numbers = versioninfo.read_version_info_from_executable(str(MADE)).ffi
        stated = ".".join(map(str, (numbers.fileVersionMS >> 16, numbers.fileVersionMS & 0xFFFF,
                                    numbers.fileVersionLS >> 16)))
    if stated != VERSION:
        raise SystemExit(f"The program says it is {stated}, not {VERSION}.")
    print(f"Checked: {MADE} {VERSION}")


def package():
    """ The file people download. """
    RELEASE.mkdir(exist_ok=True)
    arch = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"
    stem = f"LEAPP-Launcher-{VERSION}-{'macos' if MAC else 'windows'}-{arch}"
    if MAC:
        made = RELEASE / f"{stem}.dmg"
        made.unlink(missing_ok=True)
        subprocess.run([sys.executable, "-m", "dmgbuild", "-s", str(ROOT / "packaging" / "dmg_settings.py"),
                        "-D", f"app={MADE}", "-D", f"icon={ICON}",
                        "-D", f"background={ROOT / 'packaging' / 'dmg_background.png'}", NAME, str(made)], check=True)
    else:
        made = RELEASE / f"{stem}-portable.zip"
        with zipfile.ZipFile(made, "w", zipfile.ZIP_DEFLATED) as bundle:
            bundle.write(MADE, MADE.name)
            for text in sorted(LICENCES.iterdir()):
                bundle.write(text, f"LICENSES/{text.name}")
    print(f"Packed: {made}")


if __name__ == "__main__":
    {"check": check, "package": package}.get("".join(sys.argv[1:]), build)()
